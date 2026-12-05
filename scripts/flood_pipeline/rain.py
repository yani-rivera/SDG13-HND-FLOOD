"""Monthly rain: CHIRPS v3 (UCSB Climate Hazards Center) or local GeoTIFFs, in mm.

CHIRPS monthly files are global GeoTIFFs; only the region window is read over HTTPS
and cached as a small file per month. A month that is not published yet is skipped.
"""

import numpy as np
import rasterio
import rasterio.errors
from rasterio.windows import from_bounds

from .cache import touch
from .config import resolve
from .monthly import bbox_tag, month_path, year_months

MARGIN_DEG = 0.1          # read a little more than the region, so edges interpolate well


def _gdal_env():
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                        GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2")


def _fetch_month(url, out, area):
    bounds = (area["west"] - MARGIN_DEG, area["south"] - MARGIN_DEG,
              area["east"] + MARGIN_DEG, area["north"] + MARGIN_DEG)
    with _gdal_env(), rasterio.open(url) as src:
        win = from_bounds(*bounds, transform=src.transform).round_offsets().round_lengths()
        data = src.read(1, window=win).astype("float32")
        nodata = src.nodata
        transform = src.window_transform(win)
        crs = src.crs
    if nodata is not None:
        data[data == nodata] = np.nan
    data[data < 0] = np.nan                       # CHIRPS uses -9999 for ocean/no data
    tmp = out.with_suffix(".part.tif")
    try:
        with rasterio.open(tmp, "w", driver="GTiff", height=data.shape[0], width=data.shape[1],
                           count=1, dtype="float32", crs=crs, transform=transform,
                           nodata=np.nan, compress="deflate") as dst:
            dst.write(data, 1)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)


def rain_paths(cfg, region, years, months, refresh=False):
    """{(year, month): path or None} plus the list of source URLs/files used."""
    rcfg = cfg["rain"]
    wanted = year_months(years, months)
    if rcfg["source"] == "local":
        folder = resolve(cfg, rcfg["local_dir"])
        paths = {ym: month_path(folder, "rain", *ym) for ym in wanted}
        paths = {ym: (p if p.exists() else None) for ym, p in paths.items()}
        return paths, [str(p) for p in paths.values() if p]
    if rcfg["source"] != "chirps":
        raise ValueError(f"unknown rain.source {rcfg['source']!r}")
    template = rcfg["url_template"]
    if not template.startswith("https://"):
        raise ValueError("rain.url_template must use https://")
    cache = resolve(cfg, rcfg["cache_dir"])
    cache.mkdir(parents=True, exist_ok=True)
    tag = bbox_tag(region, MARGIN_DEG)
    paths, sources, missing = {}, [], []
    todo = [ym for ym in wanted if refresh or not month_path(cache, "chirps", *ym, tag).exists()]
    if todo:
        print(f"      rain: reading {len(todo)} CHIRPS month(s) over HTTPS")
    for ym in wanted:
        out = month_path(cache, "chirps", *ym, tag)
        url = "/vsicurl/" + template.format(year=ym[0], month=ym[1])
        if ym in todo:
            try:
                _fetch_month(url, out, region)
            except rasterio.errors.RasterioIOError:
                missing.append(ym)
                paths[ym] = None
                continue
        paths[ym] = out
        touch(out)
        sources.append(url.replace("/vsicurl/", ""))
    if missing:
        print(f"      rain: not available (not published yet or no connection): "
              f"{', '.join(f'{y}-{m:02d}' for y, m in missing)}")
    return paths, sources

