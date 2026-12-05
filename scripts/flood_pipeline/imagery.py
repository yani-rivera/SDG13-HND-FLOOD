"""Satellite images of the valley: a cloud-free composite of Sentinel-2 L2A.

Scene search, cloud filter and scene cap come from the `sentinel2:` settings (the same
code as the drought series). The window is `imagery.dates` (e.g. the weeks after a
storm) or, if not set, the period months of the target year.
Per scene, clouds and shadows are masked with the scene classification (SCL); per band,
the composite is the per-pixel median reflectance. It is cached as a 4-band GeoTIFF
(red, green, blue, near-infrared, reflectance 0-1) with a CSV of the scenes beside it.

Two views are drawn from it:
  true colour   red, green, blue: the valley as the eye would see it
  false colour  near-infrared, red, green: healthy vegetation shows bright red
"""

import csv
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling

from .cache import touch
from .config import resolve
from .grid import to_grid
from .sentinel2 import (REFLECTANCE_SCALE, boa_offset, clear_mask, gdal_env,
                        median_of_clear, read_on_grid, search, selection_tag, tile_of,
                        tile_summary)

BANDS = (("red", "B04"), ("green", "B03"), ("blue", "B02"), ("nir", "B08"))
BAND_NAMES = tuple(b for b, _ in BANDS)
SCENE_FIELDS = ["scene_id", "mgrs_tile", "date", "cloud_cover_pct", "processing_baseline"]


# ---------- composite ----------

def _scene_row(item):
    return {"scene_id": item.id, "mgrs_tile": tile_of(item),
            "date": item.datetime.date().isoformat(),
            "cloud_cover_pct": item.properties.get("eo:cloud_cover", ""),
            "processing_baseline": item.properties.get("s2:processing_baseline", "")}


def _write_composite(comp, grid, path):
    tmp = Path(path).with_suffix(".part.tif")
    try:
        with rasterio.open(tmp, "w", driver="GTiff", height=grid.height, width=grid.width,
                           count=len(BANDS), dtype="float32", crs=grid.crs,
                           transform=grid.transform, nodata=np.nan, compress="deflate") as d:
            for i, name in enumerate(BAND_NAMES, start=1):
                d.write(comp[i - 1].astype("float32"), i)
                d.set_band_description(i, f"{name}_reflectance")
        Path(tmp).replace(path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _write_scenes(rows, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=SCENE_FIELDS)
        w.writeheader()
        w.writerows(rows)


def _read_scenes(path):
    if not Path(path).exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _read_composite(path, grid, resampling):
    return np.stack([to_grid(path, grid, resampling, band=i)
                     for i in range(1, len(BANDS) + 1)])


def _download_composite(cfg, area, grid, year, months, dates=None):
    items = search(cfg["sentinel2"], area, year, months, dates)
    if not items:
        raise RuntimeError(f"no Sentinel-2 scenes for {year} under "
                           f"{cfg['sentinel2']['max_cloud_pct']} % cloud")
    print(f"      image {year}: {len(items)} scene(s), {len(BANDS)} bands; per tile: "
          + tile_summary(items))
    comp = np.full((len(BANDS),) + grid.shape, np.nan, dtype="float32")
    with gdal_env():
        clear = [clear_mask(it, grid, cfg["sentinel2"]) for it in items]
        for b, (_, asset) in enumerate(BANDS):          # one band at a time keeps memory low
            stack = np.full((len(items),) + grid.shape, np.nan, dtype="float32")
            for i, it in enumerate(items):
                dn = read_on_grid(it.assets[asset].href, grid, Resampling.bilinear)
                refl = np.clip(dn - boa_offset(it), 0, None) / REFLECTANCE_SCALE
                refl[(dn <= 0) | ~clear[i]] = np.nan
                stack[i] = refl
            comp[b] = median_of_clear(stack, axis=0)
    return comp, [_scene_row(it) for it in items]


def season_composite(cfg, area, grid, year, months, refresh=False, dates=None):
    """(composite [4, rows, cols] reflectance 0-1, scene rows, sources) on the grid."""
    icfg = cfg["imagery"]
    if icfg["source"] == "local":
        path = resolve(cfg, icfg["local_dir"]) / f"image_{year}.tif"
        if not path.exists():
            raise RuntimeError(f"no local image for {year}: {path}")
        comp = _read_composite(path, grid, "bilinear")
        if np.nanmax(comp) > 2:                         # stored as 0-10000
            comp = comp / REFLECTANCE_SCALE
        return comp, [{"scene_id": path.name}], [str(path)]
    if icfg["source"] != "planetary_computer":
        raise ValueError(f"unknown imagery.source {icfg['source']!r}")
    cache = resolve(cfg, icfg["cache_dir"])
    cache.mkdir(parents=True, exist_ok=True)
    when = (f"d{dates[0]}_{dates[1]}".replace("-", "") if dates
            else f"{year}_m{'-'.join(map(str, months))}")
    stem = (f"image_{area['area_id']}_{when}_"
            f"{int(grid.cell_m)}m_{selection_tag(cfg['sentinel2'])}")
    tif, scenes_csv = cache / f"{stem}.tif", cache / f"{stem}_scenes.csv"
    if tif.exists() and not refresh:
        touch(tif)
        touch(scenes_csv)
        rows = _read_scenes(scenes_csv)
        return (_read_composite(tif, grid, "nearest"), rows,
                [f"cache:{tif.name}"] + [r["scene_id"] for r in rows])
    comp, rows = _download_composite(cfg, area, grid, year, months, dates)
    _write_composite(comp, grid, tif)
    _write_scenes(rows, scenes_csv)
    touch(tif)
    touch(scenes_csv)
    return comp, rows, [r["scene_id"] for r in rows]


def tiles_of_rows(rows):
    """{tile: number of scenes} from the scene rows."""
    out = {}
    for r in rows:
        t = r.get("mgrs_tile") or "local"
        out[t] = out.get(t, 0) + 1
    return out


# ---------- colour ----------

def to_rgba(comp, bands, vcfg):
    """Stretch three bands of the composite to an RGBA image (0-1).
    vcfg: {stretch_percentiles: [lo, hi], gamma, per_band}. Gaps are transparent."""
    idx = [BAND_NAMES.index(b) for b in bands]
    rgb = np.stack([comp[i] for i in idx], axis=-1)
    valid = np.all(np.isfinite(rgb), axis=-1)
    lo_p, hi_p = vcfg.get("stretch_percentiles", [2, 98])
    out = np.zeros(rgb.shape[:2] + (4,), dtype="float32")
    if not valid.any():
        return out
    if vcfg.get("per_band", False):
        lo = np.array([np.percentile(rgb[..., k][valid], lo_p) for k in range(3)])
        hi = np.array([np.percentile(rgb[..., k][valid], hi_p) for k in range(3)])
    else:                                               # one range keeps the colour balance
        lo = np.full(3, np.percentile(rgb[valid], lo_p))
        hi = np.full(3, np.percentile(rgb[valid], hi_p))
    scaled = np.clip((rgb - lo) / np.maximum(hi - lo, 1e-6), 0, 1)
    scaled = scaled ** (1.0 / float(vcfg.get("gamma", 1.0)))
    out[..., :3] = np.where(valid[..., None], scaled, 0)
    out[..., 3] = valid
    return out


def clear_share(comp):
    """Share of the area with a cloud-free value in every band (0-1)."""
    return float(np.all(np.isfinite(comp), axis=0).mean())
