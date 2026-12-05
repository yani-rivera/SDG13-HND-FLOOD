"""Load the YAML config and the catalogs (areas, places and events).

Place names, boxes, points and event dates live only in catalogs/, never in code or config.
"""

import csv
import re
from pathlib import Path

import yaml

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MAPS = ("elevation", "hand", "rain", "storm", "image")


def load_config(path):
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg["_config_path"] = str(path.resolve())
    cfg["_project_root"] = str(path.resolve().parent.parent)
    check_config(cfg)
    return cfg


def check_config(cfg):
    """Fail early, before any download, on settings that would break later."""
    for key in ("area_id", "region_id"):
        if not ID_RE.match(str(cfg.get(key, ""))):
            raise ValueError(f"{key} {cfg.get(key)!r}: use only letters, digits, - and _")
    maps = cfg.get("maps", MAPS)
    bad = [m for m in maps if m not in MAPS]
    if bad:
        raise ValueError(f"maps: unknown {bad}; choose from {list(MAPS)}")
    if {"rain", "storm"} & set(maps):
        p = cfg["period"]
        months = p["months"]
        if not months or any(not (1 <= int(m) <= 12) for m in months):
            raise ValueError("period.months must be month numbers 1-12")
        lo, hi = cfg["rain"]["normal_years"]
        if not lo <= hi:
            raise ValueError("rain.normal_years must be [first, last]")
        # a target year (or storm year) inside the normal is left out of it, so the
        # standard 1991-2020 normal can be used for 2020 too, as in the drought series
    if "storm" in maps:
        load_events(cfg, cfg["storm"].get("event_ids") or [])
    if "hand" in maps:
        h = cfg["hand"]
        if float(h["stream_threshold_km2"]) <= 0:
            raise ValueError("hand.stream_threshold_km2 must be above 0")
        if float(h.get("burn_m", 0)) < 0:
            raise ValueError("hand.burn_m must be 0 or more")
        edges = [float(v) for v in h["class_edges_m"]]
        if edges != sorted(edges) or len(edges) < 2 or edges[0] != 0:
            raise ValueError("hand.class_edges_m must start at 0 and increase, e.g. [0, 1, 2, 5, 10, 20]")
    if "elevation" in maps:
        el = cfg["elevation"]
        for key in ("class_edges_m", "slope_edges_pct"):
            v = [float(x) for x in el[key]]
            if v != sorted(v) or len(v) < 2:
                raise ValueError(f"elevation.{key} must increase, e.g. [0, 0.5, 1, 2, 5]")
    from .rivers import check_rivers
    check_rivers(cfg)
    from .locator import locator_config
    locator_config(cfg)
    if "image" in maps:
        check_imagery(cfg.get("imagery"))


def check_imagery(icfg):
    if not icfg:
        raise ValueError("maps lists image, but the config has no imagery: section")
    dates = icfg.get("dates")
    if dates:
        from datetime import date
        try:
            d0, d1 = (date.fromisoformat(str(d)) for d in dates)
        except ValueError:
            raise ValueError("imagery.dates must be [first, last] as YYYY-MM-DD") from None
        if d1 < d0:
            raise ValueError("imagery.dates: the last date is before the first")
    if float(icfg["resolution_m"]) < 10:
        raise ValueError("imagery.resolution_m: Sentinel-2 is 10 m at best")
    for view in ("true_color", "false_color"):
        v = icfg[view]
        lo, hi = v.get("stretch_percentiles", [2, 98])
        if not 0 <= lo < hi <= 100:
            raise ValueError(f"imagery.{view}.stretch_percentiles must be [low, high] in 0-100")
        if float(v.get("gamma", 1.0)) <= 0:
            raise ValueError(f"imagery.{view}.gamma must be above 0")


def resolve(cfg, relative):
    """Resolve a config path relative to the project root."""
    p = Path(relative)
    return p if p.is_absolute() else Path(cfg["_project_root"]) / p


def _float_or_none(v):
    v = (v or "").strip()
    return float(v) if v else None


def load_area(cfg, area_id):
    """Catalog row for an area, numeric fields cast and checked."""
    if not ID_RE.match(str(area_id)):
        raise ValueError(f"area_id {area_id!r}: use only letters, digits, - and _")
    catalog = resolve(cfg, cfg["areas_catalog"])
    with catalog.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["area_id"] != area_id:
                continue
            for k in ("west", "south", "east", "north"):
                row[k] = float(row[k])
            row["utm_epsg"] = int(row["utm_epsg"])
            row["floor_max_m"] = _float_or_none(row.get("floor_max_m"))
            if not (-180 <= row["west"] < row["east"] <= 180
                    and -90 <= row["south"] < row["north"] <= 90):
                raise ValueError(f"area {area_id}: bounding box is not valid WGS84")
            if not (32601 <= row["utm_epsg"] <= 32660 or 32701 <= row["utm_epsg"] <= 32760):
                raise ValueError(f"area {area_id}: utm_epsg is not a WGS84 UTM zone")
            return row
    raise KeyError(f"area_id {area_id!r} not found in {catalog}")


def load_places(cfg, area_id):
    """Places to label on a map: rows whose area_ids list includes this area."""
    path = cfg.get("places_catalog")
    if not path:
        return []
    out = []
    with resolve(cfg, path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if area_id in [a.strip() for a in row.get("area_ids", "").split(";")]:
                out.append({"name": row["name"], "lon": float(row["lon"]),
                            "lat": float(row["lat"])})
    return out


def load_events(cfg, event_ids):
    """Events (storms) by id from catalogs/events.csv, with start/end as dates."""
    from datetime import date
    path = cfg.get("events_catalog")
    if not path:
        raise ValueError("storm map needs events_catalog: catalogs/events.csv")
    rows = {}
    with resolve(cfg, path).open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            rows[row["event_id"]] = row
    out = []
    for eid in event_ids:
        if eid not in rows:
            raise KeyError(f"event_id {eid!r} not found in {path}")
        row = dict(rows[eid])
        try:
            row["start"], row["end"] = (date.fromisoformat(row[k].strip()) for k in ("start", "end"))
        except ValueError:
            raise ValueError(f"event {eid}: start and end must be YYYY-MM-DD") from None
        if row["end"] < row["start"]:
            raise ValueError(f"event {eid}: end is before start")
        out.append(row)
    if not out:
        raise ValueError("storm.event_ids: list at least one event from the events catalog")
    return out


def cache_folders(cfg):
    """Cache folders of this pipeline, for the cache record (cache.py). `tag` = the settings
    tag that current satellite composites carry; None for data that has no such settings."""
    from .sentinel2 import selection_tag
    out = [{"dataset": "relief", "dir": resolve(cfg, cfg["dem"]["cache_dir"]), "tag": None},
           {"dataset": "rain", "dir": resolve(cfg, cfg["rain"]["cache_dir"]), "tag": None}]
    if cfg.get("storm"):
        out.append({"dataset": "storm", "dir": resolve(cfg, cfg["storm"]["cache_dir"]), "tag": None})
    if cfg.get("imagery"):
        out.append({"dataset": "image", "dir": resolve(cfg, cfg["imagery"]["cache_dir"]),
                    "tag": selection_tag(cfg["sentinel2"])})
    return out


def manifest_path(cfg):
    return resolve(cfg, (cfg.get("cache") or {}).get("manifest", "data/raw/cache_manifest.csv"))
