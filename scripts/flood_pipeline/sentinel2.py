"""Sentinel-2 L2A from Microsoft Planetary Computer: scene search and reading bands onto
the map grid. Same code as SDG13-HND-DROUGHT (where it serves both the NDVI map and the
satellite images); here it serves the satellite images, with an optional date window.

Scenes are picked per Sentinel-2 tile (MGRS), so an area that straddles two tiles gets
the same number of scenes on both sides instead of most of them from the clearer tile.
The cloud mask (scene classification, SCL) can be widened by a buffer, which removes the
bright cloud edges and dark shadow rims the classification misses.

Sentinel-2 processing baseline 04.00 (from 25 Jan 2022) adds an offset of -1000 to the
reflectance values; `boa_offset(item)` gives the amount to remove so all years compare.
"""

import calendar

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT

SCL_BAD = {0, 1, 3, 8, 9, 10, 11}     # no data, saturated, shadow, clouds, cirrus, snow
SCL_NODATA = {0, 1}                   # never buffered: not clouds
SCL_UNCLASSIFIED = 7                  # often thin cloud or haze in the rainy season
BOA_OFFSET_BASELINE = "04.00"
BOA_OFFSET = 1000
REFLECTANCE_SCALE = 10000


def gdal_env():
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                        CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif,.TIF,.tiff",
                        GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2")


def read_on_grid(href, grid, resampling):
    """One band, only the grid window, at the grid resolution. 0 = no data."""
    with rasterio.open(href) as src, WarpedVRT(
            src, crs=grid.crs, transform=grid.transform, width=grid.width,
            height=grid.height, resampling=resampling, src_nodata=0, nodata=0) as vrt:
        return vrt.read(1).astype("float32")


def boa_offset(item):
    """Value to subtract from the digital numbers of this scene (0 or 1000)."""
    baseline = str(item.properties.get("s2:processing_baseline", "00.00"))
    return BOA_OFFSET if baseline >= BOA_OFFSET_BASELINE else 0


def selection_settings(ncfg):
    """The scene-selection and masking settings, with their defaults."""
    return {"scenes_per_tile": bool(ncfg.get("scenes_per_tile", True)),
            "cloud_buffer_m": float(ncfg.get("cloud_buffer_m", 60)),
            "mask_unclassified": bool(ncfg.get("mask_unclassified", True))}


def selection_tag(ncfg):
    """Short tag for cache file names, so caches made with other settings are never reused."""
    s = selection_settings(ncfg)
    return (f"{'pt' if s['scenes_per_tile'] else 'all'}{int(ncfg['max_items_per_year'])}"
            f"-c{int(ncfg['max_cloud_pct'])}-b{int(s['cloud_buffer_m'])}"
            f"-u{int(s['mask_unclassified'])}")


def clear_mask(item, grid, ncfg=None):
    """True where the scene classification says the ground is visible (no cloud/shadow).
    With ncfg: also masks 'unclassified' if asked, and widens clouds and shadows by
    cloud_buffer_m."""
    scl = read_on_grid(item.assets["SCL"].href, grid, Resampling.nearest)
    if ncfg is None:
        return ~np.isin(scl, list(SCL_BAD))
    s = selection_settings(ncfg)
    cloudy = set(SCL_BAD - SCL_NODATA) | ({SCL_UNCLASSIFIED} if s["mask_unclassified"] else set())
    bad = np.isin(scl, list(cloudy))
    # +1 pixel: the bands are resampled bilinearly, which spreads a cloud edge by up to
    # one pixel beyond what the (nearest-neighbour) classification shows
    radius = int(np.ceil(s["cloud_buffer_m"] / grid.cell_m)) + 1 if s["cloud_buffer_m"] > 0 else 0
    if radius > 0 and bad.any():
        from scipy import ndimage
        yy, xx = np.ogrid[-radius:radius + 1, -radius:radius + 1]
        bad = ndimage.binary_dilation(bad, structure=(xx ** 2 + yy ** 2) <= radius ** 2)
    return ~bad & ~np.isin(scl, list(SCL_NODATA))


def search(ncfg, area, year, months, dates=None):
    """Scenes of the chosen months (or of dates = [first, last], YYYY-MM-DD) over the
    area, least cloudy first, capped."""
    import planetary_computer
    import pystac_client
    if dates:
        window = f"{dates[0]}/{dates[1]}"
    else:
        m0, m1 = min(months), max(months)
        last = calendar.monthrange(year, m1)[1]
        window = f"{year}-{m0:02d}-01/{year}-{m1:02d}-{last}"
    catalog = pystac_client.Client.open(ncfg["stac_url"],
                                        modifier=planetary_computer.sign_inplace)
    items = catalog.search(collections=[ncfg["collection"]],
                           bbox=[area["west"], area["south"], area["east"], area["north"]],
                           datetime=window,
                           query={"eo:cloud_cover": {"lt": ncfg["max_cloud_pct"]}}).item_collection()
    if not dates:
        items = [it for it in items if it.datetime.month in months]
    return pick(items, ncfg)


def tile_of(item):
    """MGRS tile of a scene, e.g. 16PEB (from the metadata, else from the scene ID)."""
    tile = item.properties.get("s2:mgrs_tile")
    if tile:
        return str(tile)
    parts = [p for p in item.id.split("_") if len(p) == 6 and p.startswith("T")]
    return parts[0][1:] if parts else "unknown"


def pick(items, ncfg):
    """Least cloudy first, capped at max_items_per_year: per tile, or over the whole area."""
    cap = int(ncfg["max_items_per_year"])
    items = sorted(items, key=lambda it: (it.properties.get("eo:cloud_cover", 100), it.id))
    if not selection_settings(ncfg)["scenes_per_tile"]:
        return items[:cap]
    per_tile = {}
    for it in items:
        per_tile.setdefault(tile_of(it), []).append(it)
    return [it for tile in sorted(per_tile) for it in per_tile[tile][:cap]]


def median_of_clear(stack, axis=0):
    """Per-pixel median ignoring NaN. Pixels with no clear value in any layer stay NaN
    (gaps) without numpy's 'All-NaN slice' warning; the gaps are reported by the caller."""
    import warnings
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        return np.nanmedian(stack, axis=axis)


def tile_summary(items):
    """'16PEB 12, 16PFB 12': scenes per tile, for the run messages."""
    counts = {}
    for it in items:
        counts[tile_of(it)] = counts.get(tile_of(it), 0) + 1
    return ", ".join(f"{t} {n}" for t, n in sorted(counts.items()))
