"""Elevation for the hillshade under every map and for the valley-floor mask.

Copernicus GLO-30 over HTTPS (only the bbox window, cached), FABDEM tiles you downloaded
(a folder of .tif tiles or the .zip files as they come), or a local GeoTIFF.

FABDEM V1-2 (Hawker et al. 2022) is Copernicus GLO-30 with forests and buildings removed,
a bare-earth model: better for HAND on built-up or forested floors. Licence CC BY-NC-SA 4.0,
so the pipeline asks for report.map_license to match (config.check_dem).
"""

import math
from pathlib import Path

import numpy as np
import rasterio
import rasterio.errors
from rasterio.merge import merge

from .config import resolve
from .cache import touch
from .grid import to_grid


def _tile_urls(area, template):
    urls = []
    for lat in range(math.floor(area["south"]), math.ceil(area["north"])):
        for lon in range(math.floor(area["west"]), math.ceil(area["east"])):
            lat_s = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}"
            lon_s = f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
            urls.append(template.format(lat=lat_s, lon=lon_s))
    return urls


def _fabdem_zip_name(tile, version):
    """The 10x10 degree zip a FABDEM tile comes in, e.g. N10W090-N20W080_FABDEM_V1-2.zip."""
    lat = int(tile[1:3]) * (1 if tile[0] == "N" else -1)
    lon = int(tile[4:7]) * (1 if tile[3] == "E" else -1)
    la0, lo0 = math.floor(lat / 10) * 10, math.floor(lon / 10) * 10

    def fmt(la, lo):
        return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"
    return f"{fmt(la0, lo0)}-{fmt(la0 + 10, lo0 + 10)}_FABDEM_{version}.zip"


def _find_fabdem(folder, names):
    """Path (or /vsizip/ path) of each tile: a .tif anywhere under folder, or inside a .zip."""
    found = {}
    for tif in folder.rglob("*.tif"):
        if tif.name in names:
            found.setdefault(tif.name, str(tif))
    missing = [n for n in names if n not in found]
    if missing:
        import zipfile
        for z in sorted(folder.rglob("*.zip")):
            try:
                members = zipfile.ZipFile(z).namelist()
            except zipfile.BadZipFile:
                continue
            for m in members:
                base = m.rsplit("/", 1)[-1]
                if base in missing and base not in found:
                    found[base] = f"/vsizip/{z.as_posix()}/{m}"
    return found


def _fetch_fabdem(dcfg, area, cache_dir, refresh):
    folder = Path(dcfg["_fabdem_dir"])
    version = str(dcfg.get("fabdem_version", "V1-2"))
    names = _tile_urls(area, "{lat}{lon}_FABDEM_" + version + ".tif")
    bbox = f"{area['west']:.4f}_{area['south']:.4f}_{area['east']:.4f}_{area['north']:.4f}"
    out = cache_dir / f"fabdem_{version}_{area['area_id']}_{bbox}.tif"
    if not folder.exists():
        raise RuntimeError(f"dem.fabdem_dir: folder not found: {folder}")
    found = _find_fabdem(folder, names)
    missing = [n for n in names if n not in found]
    if missing:
        zips = sorted({_fabdem_zip_name(n, version) for n in missing})
        raise RuntimeError(
            f"FABDEM tile(s) not found in {folder}: {', '.join(missing)}\n"
            f"They come in: {', '.join(zips)}\n"
            "Download from https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn and "
            "put the .zip (or the unzipped .tif tiles) in that folder.")
    sources = [found[n] for n in names]
    if out.exists() and not refresh:
        return out, sources
    print(f"      DEM: FABDEM, {len(sources)} tile(s)")
    return _mosaic(sources, area, out), sources


def _mosaic(paths, area, out):
    """Merge the bbox window of the tiles into one cached GeoTIFF (written atomically)."""
    srcs = [rasterio.open(p) for p in paths]
    try:
        mosaic, transform = merge(srcs, bounds=(area["west"], area["south"],
                                                area["east"], area["north"]))
        profile = srcs[0].profile.copy()
    finally:
        for s in srcs:
            s.close()
    profile.update(driver="GTiff", height=mosaic.shape[1], width=mosaic.shape[2],
                   transform=transform, compress="deflate", tiled=False,
                   blockxsize=None, blockysize=None)
    tmp = out.with_suffix(".part.tif")
    try:
        with rasterio.open(tmp, "w", **{k: v for k, v in profile.items() if v is not None}) as d:
            d.write(mosaic)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return out


def _fetch_copernicus(dcfg, area, cache_dir, refresh):
    bbox = f"{area['west']:.4f}_{area['south']:.4f}_{area['east']:.4f}_{area['north']:.4f}"
    out = cache_dir / f"copernicus_glo30_{area['area_id']}_{bbox}.tif"
    urls = _tile_urls(area, dcfg["copernicus_url_template"])
    if not all(u.startswith("https://") for u in urls):
        raise ValueError("dem.copernicus_url_template must use https://")
    if out.exists() and not refresh:
        return out, urls
    print(f"      DEM: reading {len(urls)} tile window(s)")
    try:
        sources = [rasterio.open(u) for u in urls]
    except rasterio.errors.RasterioIOError as e:
        raise RuntimeError("Could not read Copernicus DEM tiles over HTTPS. Check the "
                           "connection, or set dem.source: local.\n" + "\n".join(urls)) from e
    try:
        mosaic, transform = merge(sources, bounds=(area["west"], area["south"],
                                                   area["east"], area["north"]))
        profile = sources[0].profile.copy()
    finally:
        for s in sources:
            s.close()
    profile.update(driver="GTiff", height=mosaic.shape[1], width=mosaic.shape[2],
                   transform=transform, compress="deflate", tiled=False,
                   blockxsize=None, blockysize=None)
    tmp = out.with_suffix(".part.tif")
    try:
        with rasterio.open(tmp, "w", **{k: v for k, v in profile.items() if v is not None}) as d:
            d.write(mosaic)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return out, urls


def get_dem(cfg, area, grid, refresh=False):
    """Elevation on the grid (gaps filled) and the list of sources."""
    dcfg = cfg["dem"]
    if dcfg["source"] == "copernicus":
        cache_dir = resolve(cfg, dcfg["cache_dir"])
        cache_dir.mkdir(parents=True, exist_ok=True)
        path, sources = _fetch_copernicus(dcfg, area, cache_dir, refresh)
        touch(path)
    elif dcfg["source"] == "fabdem":
        cache_dir = resolve(cfg, dcfg["cache_dir"])
        cache_dir.mkdir(parents=True, exist_ok=True)
        dcfg = {**dcfg, "_fabdem_dir": resolve(cfg, dcfg.get("fabdem_dir", "data/local/fabdem"))}
        path, sources = _fetch_fabdem(dcfg, area, cache_dir, refresh)
        touch(path)
    elif dcfg["source"] == "local":
        path = resolve(cfg, dcfg["local_path"])
        if not Path(path).exists():
            raise FileNotFoundError(path)
        sources = [str(path)]
    else:
        raise ValueError(f"unknown dem.source {dcfg['source']!r}")
    elev = to_grid(path, grid, "bilinear")
    if np.isnan(elev).all():
        raise ValueError(f"DEM has no data over area {area['area_id']}")
    if np.isnan(elev).any():
        from scipy import ndimage
        idx = ndimage.distance_transform_edt(np.isnan(elev), return_distances=False,
                                             return_indices=True)
        elev = elev[tuple(idx)]
    return elev, sources, path


def hillshade(elev, cell_m, azimuth_deg=315, altitude_deg=45, z_factor=1.0):
    """Classic hillshade, 0 (shadow) to 1 (lit)."""
    d_row, d_col = np.gradient(elev * z_factor, cell_m)
    dzdx, dzdy = d_col, -d_row              # x east; rows run south, so flip for y north
    norm = np.sqrt(dzdx ** 2 + dzdy ** 2 + 1)
    az, alt = np.deg2rad(azimuth_deg), np.deg2rad(altitude_deg)   # az clockwise from north
    lx, ly, lz = np.sin(az) * np.cos(alt), np.cos(az) * np.cos(alt), np.sin(alt)
    shade = (-dzdx * lx - dzdy * ly + lz) / norm      # surface normal . light direction
    return np.clip(shade, 0, 1)
