"""Elevation for the hillshade under every map and for the valley-floor mask.

Copernicus GLO-30 over HTTPS (only the bbox window, cached), or a local GeoTIFF.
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
