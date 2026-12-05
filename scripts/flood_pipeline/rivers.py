"""Rivers from a local HydroRIVERS file (Lehner & Grill 2013), for the maps, the GeoPackage
and, optionally, to guide the flow routing ("stream burning").

HydroRIVERS is a large download (one file per continent), so it is read from your disk and
only the lines inside the area are loaded. Where you got it must be stated in the config
(rivers.origin.name and .url), like any local input: it goes to provenance.json.
"""

from pathlib import Path

import numpy as np

from .config import resolve

FIELDS = ("HYRIV_ID", "MAIN_RIV", "UPLAND_SKM", "ORD_FLOW", "ORD_STRA", "DIS_AV_CMS")
REQUIRED_ORIGIN = ("name", "url")


def check_rivers(cfg):
    """Fail early: file present and its origin stated. Returns the resolved path or None."""
    rc = cfg.get("rivers") or {}
    if rc.get("source", "none") == "none":
        return None
    if rc["source"] != "hydrorivers":
        raise ValueError(f"rivers.source {rc['source']!r}: use hydrorivers or none")
    path = resolve(cfg, rc.get("path") or "")
    if not rc.get("path") or not Path(path).exists():
        raise ValueError(f"rivers.path: file not found: {path}\n"
                         "Download HydroRIVERS (North and Central America) and point rivers.path "
                         "at the .shp or .gdb, or set rivers.source: none.")
    og = rc.get("origin") or {}
    missing = [k for k in REQUIRED_ORIGIN if not str(og.get(k) or "").strip()]
    if missing:
        raise ValueError("rivers: say where the HydroRIVERS file was obtained - add to the config:\n"
                         "  rivers:\n    origin:\n      name: HydroRIVERS v1.0, North and Central America\n"
                         "      url: <the HydroSHEDS page you downloaded it from>\n"
                         "      obtained: <date>   # recommended\n"
                         f"Missing: {', '.join('origin.' + k for k in missing)}")
    return str(path)


def load_rivers(cfg, area, crs):
    """River lines inside the area, in the map CRS. None if rivers are off."""
    path = check_rivers(cfg)
    if path is None:
        return None
    import pyogrio
    import shapely
    from rasterio.warp import transform as warp_transform
    rc = cfg["rivers"]
    kw = {"layer": rc["layer"]} if rc.get("layer") else {}
    info = pyogrio.read_info(path, **kw)
    have = list(info["fields"])
    missing = [f for f in ("UPLAND_SKM", "ORD_FLOW") if f not in have]
    if missing:
        raise ValueError(f"rivers: the file has no {missing} fields; is it HydroRIVERS? "
                         f"Fields: {have}")
    cols = [f for f in FIELDS if f in have]
    src_crs = info.get("crs") or "EPSG:4326"
    w, s, e, n = area["west"], area["south"], area["east"], area["north"]
    if str(src_crs).upper() not in ("EPSG:4326", "OGC:CRS84"):
        xs, ys = warp_transform("EPSG:4326", src_crs, [w, e, w, e], [s, s, n, n])
        w, s, e, n = min(xs), min(ys), max(xs), max(ys)
    meta, _, wkb, fields = pyogrio.raw.read(path, columns=cols, bbox=(w, s, e, n), **kw)
    geoms = shapely.from_wkb(wkb)
    data = {name: np.asarray(fields[i]) for i, name in enumerate(meta["fields"])}
    keep = data["UPLAND_SKM"].astype(float) >= float(rc.get("min_upland_km2", 50))
    geoms = geoms[keep]
    data = {k: v[keep] for k, v in data.items()}
    coords = shapely.get_coordinates(geoms)
    if len(coords):
        x, y = warp_transform(src_crs, crs, coords[:, 0].tolist(), coords[:, 1].tolist())
        geoms = shapely.set_coordinates(geoms.copy(), np.column_stack([x, y]))
    og = rc["origin"]
    return {"geoms": geoms, "fields": data, "crs": crs, "path": path,
            "origin": {k: str(v) for k, v in og.items() if v is not None}}


def draw_lines(rivers, rcfg):
    """[(xy array, width_pt)] for the poster, wider for rivers draining more land."""
    if not rivers or not len(rivers["geoms"]):
        return []
    import shapely
    up = rivers["fields"]["UPLAND_SKM"].astype(float)
    lo = max(up.min(), 1.0)
    w0, w1 = rcfg.get("river_width_pt", [0.35, 2.2])
    widths = np.clip(w0 + (w1 - w0) * np.log10(up / lo) / max(np.log10(up.max() / lo), 1e-6),
                     w0, w1)
    out = []
    for g, w in zip(rivers["geoms"], widths):
        for part in shapely.get_parts(g):
            out.append((np.asarray(part.coords), float(w)))
    return out


def burn_mask(rivers, grid, min_upland_km2):
    """True on grid cells crossed by rivers draining at least min_upland_km2."""
    from rasterio.features import rasterize
    if not rivers or not len(rivers["geoms"]):
        return np.zeros(grid.shape, bool)
    up = rivers["fields"]["UPLAND_SKM"].astype(float)
    shapes = [(g, 1) for g, u in zip(rivers["geoms"], up) if u >= min_upland_km2]
    if not shapes:
        return np.zeros(grid.shape, bool)
    return rasterize(shapes, out_shape=grid.shape, transform=grid.transform, fill=0,
                     all_touched=True, dtype="uint8").astype(bool)


def layer(rivers):
    """(geoms, fields, geometry type) for the GeoPackage."""
    f = rivers["fields"]
    fields = {k: f[k] for k in FIELDS if k in f}
    return rivers["geoms"], fields, "LineString"
