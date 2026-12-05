"""Daily rain for the storm map: CHIRPS v3 daily (UCSB Climate Hazards Center) or local
GeoTIFFs, in mm per day.

Like the monthly files, only the region window of each global daily GeoTIFF is read over
HTTPS and cached as one small file per day. A day that is missing (not published, or no
connection) is reported and left out; the storm total then says how many days it used.
"""

from datetime import date, timedelta
from pathlib import Path

import rasterio.errors

from .cache import touch
from .config import resolve
from .monthly import bbox_tag
from .rain import MARGIN_DEG, _fetch_month


def days_between(start, end):
    d0, d1 = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    return [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]


def day_path(folder, prefix, day, tag=None):
    name = f"{prefix}_{day:%Y_%m_%d}" + (f"_{tag}" if tag else "") + ".tif"
    return Path(folder) / name


def daily_paths(cfg, region, days, refresh=False):
    """{date: path or None} and the list of sources."""
    scfg = cfg["storm"]
    if scfg["source"] == "local":
        folder = resolve(cfg, scfg["local_dir"])
        paths = {d: day_path(folder, "rain_daily", d) for d in days}
        paths = {d: (p if p.exists() else None) for d, p in paths.items()}
        return paths, [str(p) for p in paths.values() if p]
    if scfg["source"] != "chirps_daily":
        raise ValueError(f"unknown storm.source {scfg['source']!r}")
    template = scfg["url_template"]
    if not template.startswith("https://"):
        raise ValueError("storm.url_template must use https://")
    cache = resolve(cfg, scfg["cache_dir"])
    cache.mkdir(parents=True, exist_ok=True)
    tag = bbox_tag(region, MARGIN_DEG)
    todo = [d for d in days if refresh or not day_path(cache, "chirps_daily", d, tag).exists()]
    if todo:
        print(f"      storm: reading {len(todo)} CHIRPS day(s) over HTTPS")
    paths, sources, missing = {}, [], []
    for d in days:
        out = day_path(cache, "chirps_daily", d, tag)
        url = template.format(year=d.year, month=d.month, day=d.day)
        if d in todo:
            try:
                _fetch_month("/vsicurl/" + url, out, region)
            except rasterio.errors.RasterioIOError:
                missing.append(d)
                paths[d] = None
                continue
        paths[d] = out
        touch(out)
        sources.append(url)
    if missing:
        print(f"      storm: not available: {', '.join(f'{d:%Y-%m-%d}' for d in missing)}")
    return paths, sources
