"""Load the YAML config and the catalogs (areas, places and events).

Place names, boxes, points and event dates live only in catalogs/, never in code or config.
"""

import csv
import re
from pathlib import Path

import yaml

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MAPS = ("elevation", "hand", "rain", "storm", "image", "depth", "floor")
DEM_SOURCES = ("copernicus", "fabdem", "local")
DEM_REQUIRED_ORIGIN = ("name", "url")
# Text that was UTF-8 but got read as Mac Roman or Latin-1 and saved again (e.g. a CSV
# opened in Excel without a BOM): "Cortés" becomes "Cortv©s" / "CortÃ©s". These marks
# never occur in real place names, so a match stops the run before it reaches a poster.
GARBLED_RE = re.compile(r"√|Ã[\u0080-\u00bf©®°±²³´µ¶·¸¹º»¼½¾¿¡¢£¤¥¦§¨ª«¬\u00ad¯\u2018-\u201e\u2020\u2021\u2026\u2030\u2039\u203a\u20ac\u2122]|‚Ä|Â[\u00a0-\u00bf]|\ufffd")


def check_text(value, where):
    """Stop on garbled accents (wrong encoding somewhere upstream), naming the place."""
    if isinstance(value, str):
        m = GARBLED_RE.search(value)
        if m:
            raise ValueError(
                f"{where}: {value!r} has garbled accents ({m.group(0)!r}). The file was "
                "saved with the wrong encoding, often by Excel on a Mac. Fix the text "
                "(e.g. 'Cortés', 'Ulúa') in a UTF-8 editor such as VS Code and save as UTF-8.")
    elif isinstance(value, dict):
        for k, v in value.items():
            check_text(v, f"{where}.{k}")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            check_text(v, f"{where}[{i}]")


class _UniqueKeyLoader(yaml.SafeLoader):
    """safe_load that refuses a key repeated in the same block. Plain YAML keeps only the
    last copy, so a second `report:` pasted at the top would silently replace the first."""


def _construct_unique(loader, node, deep=False):
    seen = {}
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise ValueError(
                f"the key {key!r} appears twice in the config (lines {seen[key] + 1} and "
                f"{key_node.start_mark.line + 1}); YAML would keep only the last one. Merge the "
                "two blocks into one.")
        seen[key] = key_node.start_mark.line
    return loader.construct_mapping(node, deep=deep)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique)


def load_config(path):
    path = Path(path)
    with path.open(encoding="utf-8") as f:
        cfg = yaml.load(f, Loader=_UniqueKeyLoader)
    check_text(cfg, path.name)
    cfg["_config_path"] = str(path.resolve())
    cfg["_project_root"] = str(path.resolve().parent.parent)
    from .theme import apply_theme
    apply_theme(cfg)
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
    check_dem(cfg)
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
        if float(h.get("buffer_km", 0) or 0) < 0:
            raise ValueError("hand.buffer_km must be 0 (off) or more")
        w = h.get("water") or {}
        if float(w.get("min_km2", 0.25)) <= 0 or float(w.get("tolerance_m", 0.01)) < 0:
            raise ValueError("hand.water: min_km2 must be above 0 and tolerance_m 0 or more")
    if "elevation" in maps:
        el = cfg["elevation"]
        for key in ("class_edges_m", "slope_edges_pct"):
            v = [float(x) for x in el[key]]
            if v != sorted(v) or len(v) < 2:
                raise ValueError(f"elevation.{key} must increase, e.g. [0, 0.5, 1, 2, 5]")
    ns = ((cfg.get("render") or {}).get("north_star") or {}).get("placement", "header")
    if ns not in ("header", "map"):
        raise ValueError(f"render.north_star.placement {ns!r}: choose header or map")
    if {"depth", "floor"} & set(maps):
        from .depth import check_depth
        check_depth(cfg)
    if "floor" in maps:
        from .floor import check_floor
        check_floor(cfg)
        from .buildings import check_buildings
        check_buildings(cfg)
    from .colors import check_spec
    rc = cfg.get("render") or {}
    for key, sub in (("elevation", "colors"), ("elevation", "slope_colormap"),
                     ("hand", "colormap"), ("rain", "colormap"), ("storm", "colormap")):
        check_spec(cfg, (rc.get(key) or {}).get(sub), f"render.{key}.{sub}")
    check_spec(cfg, (cfg.get("depth") or {}).get("colormap"), "depth.colormap")
    check_spec(cfg, (cfg.get("floor") or {}).get("colors"), "floor.colors")
    from .rivers import check_rivers
    check_rivers(cfg)
    from .locator import locator_config
    locator_config(cfg)
    if "image" in maps:
        check_imagery(cfg.get("imagery"))


def check_dem(cfg):
    """DEM source, where a downloaded DEM came from, and its licence against the maps' licence."""
    d = cfg["dem"]
    if d["source"] not in DEM_SOURCES:
        raise ValueError(f"dem.source {d['source']!r}: choose from {list(DEM_SOURCES)}")
    if d["source"] == "copernicus":
        return
    og = d.get("origin") or {}
    missing = [k for k in DEM_REQUIRED_ORIGIN if not str(og.get(k) or "").strip()]
    if missing:
        raise ValueError(
            f"dem.source is {d['source']}, so say where the files were obtained:\n"
            "  dem:\n    origin:\n      name: <e.g. FABDEM V1-2>\n      url: <where you "
            "downloaded it>\n      obtained: <date>     # recommended\n      license: <licence>"
            f"   # recommended\nMissing: {', '.join('origin.' + k for k in missing)}")
    lic = str(og.get("license") or "").upper().replace(" ", "")
    if d["source"] == "fabdem" and not lic:
        raise ValueError("dem.origin.license: FABDEM is CC BY-NC-SA 4.0; write it in the config")
    if d["source"] == "fabdem":
        stale = [k for k in ("dem", "elevation", "hand")
                 if "FABDEM" not in str((cfg.get(k) or {}).get("credit") or "").upper()]
        if stale:
            raise ValueError(
                "dem.source is fabdem, but the credit line of " + ", ".join(stale) + " does not "
                "name FABDEM, so the posters would credit the wrong DEM. Update those credit: "
                "lines (see new_blocks.yaml in the update).")
    maps_lic = str((cfg.get("report") or {}).get("map_license") or "CC BY 4.0").upper().replace(" ", "")
    for tag in ("NC", "SA"):
        if f"-{tag}" in lic and f"-{tag}" not in maps_lic:
            raise ValueError(
                f"dem.origin.license is {og.get('license')}, but report.map_license is "
                f"{(cfg.get('report') or {}).get('map_license') or 'CC BY 4.0'}. Maps and data made "
                f"from this DEM must keep its terms: set report.map_license to the DEM's licence "
                f"(e.g. CC BY-NC-SA 4.0), or use dem.source: copernicus.")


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
            check_text(row, f"{catalog.name} row {area_id}")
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
                check_text(row, f"{Path(path).name} row {row.get('place_id', row['name'])}")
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
        check_text(row, f"{Path(path).name} row {eid}")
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
