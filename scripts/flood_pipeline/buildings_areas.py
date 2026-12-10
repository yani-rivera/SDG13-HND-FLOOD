"""Buildings by municipality (or any polygons): San Pedro Sula, La Lima, Choloma...

For each area, only the part inside the map box is counted. Two percentages, because a share
needs a "share of what":
  pct_of_area   = buildings that need a higher floor / all the area's buildings in the box
                  ("of every 100 buildings in La Lima, how many"): compares big and small fairly
  pct_of_valley = the area's buildings that need a higher floor / all that need one in the box
                  ("where the problem is"): big towns weigh more
Plus how many were under water in any storm, the chance (storms under water / storms mapped,
as on the poster), and the reported places (OpenStreetMap) by area.

The boundary file is local with its origin, like the locator's (e.g. OCHA COD-AB Honduras
admin level 2, the municipalities: name field ADM2_ES). Names can be shown with accents from
the same catalog as the locator (catalogs/admin_names.csv).
"""

from pathlib import Path

import numpy as np

DEFAULTS = {
    "path": None, "layer": None, "name_field": None, "origin": None,
    "names_catalog": None,     # None = the locator's names_catalog, if any
    "top": 8,                  # areas in the poster graph (the CSV has them all)
    "min_buildings": 100,      # areas with fewer buildings in the box go to "Other areas"
}


def areas_config(cfg):
    b = (cfg.get("buildings") or {}).get("by_area")
    if not b:
        return None
    a = {**DEFAULTS, **b}
    if a["names_catalog"] is None:
        a["names_catalog"] = (cfg.get("locator") or {}).get("names_catalog")
    return a


def check_areas(cfg):
    a = areas_config(cfg)
    if not a:
        return
    from .config import resolve
    if not a["path"]:
        raise ValueError("buildings.by_area.path: the boundary file, e.g. "
                         "data/local/hnd_adm2.gpkg (OCHA COD-AB, municipalities)")
    p = Path(resolve(cfg, a["path"]))
    if not p.exists():
        raise ValueError(f"buildings.by_area: {p} not found")
    og = a.get("origin") or {}
    if not (og.get("name") and (og.get("url") or og.get("doi"))):
        raise ValueError(f"buildings.by_area: say where {p.name} was obtained "
                         "(origin: name, url, obtained)")
    import pyogrio
    fields = list(pyogrio.read_info(str(p), layer=a.get("layer"))["fields"])
    nf = a["name_field"] or _guess(fields)
    if nf not in fields:
        raise ValueError(f"buildings.by_area.name_field {nf!r}: fields are {fields}")


def _guess(fields):
    for c in ("ADM2_ES", "adm2_es", "ADM2_NAME", "NAME_2", "shapeName", "name", "NAME"):
        if c in fields:
            return c
    return None


def _shown(cfg, a):
    from .config import check_text, resolve
    if not a.get("names_catalog"):
        return {}
    p = Path(resolve(cfg, a["names_catalog"]))
    if not p.exists():
        return {}
    import csv
    out = {}
    with open(p, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            check_text(row, p.name)
            k, v = (row.get("name_in_file") or "").strip(), (row.get("name_shown") or "").strip()
            if k and v:
                out[k] = v
    return out


def area_grid(cfg, grid, area):
    """(int32 grid of area numbers, 0 = none; names shown; record for provenance)."""
    import pyogrio
    import shapely
    from rasterio.features import rasterize
    from rasterio.warp import transform_bounds
    from .config import resolve
    from .locator import _transform_geoms
    from .provenance import file_sha256
    a = areas_config(cfg)
    p = str(resolve(cfg, a["path"]))
    info = pyogrio.read_info(p, layer=a.get("layer"))
    crs = info.get("crs") or "EPSG:4326"
    box = (float(area["west"]), float(area["south"]), float(area["east"]), float(area["north"]))
    if str(crs).upper() not in ("EPSG:4326", "OGC:CRS84"):
        box = transform_bounds("EPSG:4326", crs, *box)
    kw = {"bbox": box}
    if a.get("layer"):
        kw["layer"] = a["layer"]
    meta, _, wkb, fields = pyogrio.raw.read(p, **kw)
    names_avail = list(meta["fields"])
    nf = a["name_field"] or _guess(names_avail)
    names = [str(v) for v in fields[names_avail.index(nf)]]
    geoms = _transform_geoms(shapely.make_valid(shapely.from_wkb(wkb)), crs, grid.crs)
    lab = rasterize(((g, i + 1) for i, g in enumerate(geoms)), out_shape=grid.shape,
                    transform=grid.transform, fill=0, dtype="int32")
    shown = _shown(cfg, a)
    rec = {"file": Path(p).name, "sha256": file_sha256(p), "name_field": nf,
           "areas_in_box": len(names),
           "origin": {k: str(v) for k, v in (a.get("origin") or {}).items() if v is not None}}
    return lab, [shown.get(n, n) for n in names], rec


def by_area(cfg, grid, area, est, rep=None):
    """Rows per area (sorted by pct_of_area, then size) from the estimate buildings (cell row
    and col, raise_m, wet, seen) and, if given, the reported places."""
    from . import chart
    a = areas_config(cfg)
    lab, names, rec = area_grid(cfg, grid, area)
    ids = np.where(est["inside"], lab[est["row"], est["col"]], 0)
    n_area = len(names) + 1
    total = np.bincount(ids, minlength=n_area)
    need = np.bincount(ids, (np.nan_to_num(est["raise_m"]) > 0).astype(float), minlength=n_area)
    wet_any = np.bincount(ids, (est["wet"] > 0).astype(float), minlength=n_area)
    wet = np.bincount(ids, est["wet"].astype(float), minlength=n_area)
    seen = np.bincount(ids, est["seen"].astype(float), minlength=n_area)
    rtot = rneed = rwet = np.zeros(n_area)
    if rep is not None:
        rid = np.where(rep["inside"], lab[rep["row"], rep["col"]], 0)
        rtot = np.bincount(rid, minlength=n_area)
        rneed = np.bincount(rid, (rep["cls"] > 0).astype(float), minlength=n_area)
        rwet = np.bincount(rid, (rep["wet"] > 0).astype(float), minlength=n_area)
    all_need = max(float(need[1:].sum() + need[0]), 1.0)
    rows, other = [], np.zeros(8)
    for i in range(1, n_area):
        vals = np.array([total[i], need[i], wet_any[i], wet[i], seen[i], rtot[i], rneed[i],
                         rwet[i]], float)
        if total[i] < int(a["min_buildings"]):
            other += vals
            continue
        rows.append((names[i - 1], vals))
    if other[0] or total[0]:
        other += np.array([total[0], need[0], wet_any[0], wet[0], seen[0], rtot[0], rneed[0],
                           rwet[0]], float)
        rows.append(("Other areas (small, or outside every area)", other))
    out = []
    for name, v in rows:
        t, nd, wa, w, s, rt, rn, rw = v
        out.append({"area": name, "buildings": int(t), "raise": int(nd),
                    "pct_of_area": 100 * nd / t if t else 0.0,
                    "pct_of_valley": 100 * nd / all_need,
                    "under_water_any_storm": int(wa),
                    "pct_under_water": 100 * wa / t if t else 0.0,
                    "chance_pct": 100 * w / s if s else None,
                    "reported_places": int(rt), "reported_raise": int(rn),
                    "reported_under_water": int(rw),
                    "label_pct": chart.pct(nd, t)})
    out.sort(key=lambda r: (r["area"].startswith("Other"), -r["pct_of_area"], -r["buildings"]))
    return out, rec


def write_rows(path, rows, storms):
    from .outputs import write_csv
    head = ["area", "buildings_in_box", "need_higher_floor", "pct_of_area_buildings",
            "pct_of_all_that_need_it", "under_water_in_any_storm", "pct_under_water",
            "chance_pct_storms_under_water_of_mapped", "reported_places",
            "reported_need_higher_floor", "reported_under_water"]
    body = [[r["area"], r["buildings"], r["raise"], f"{r['pct_of_area']:.1f}",
             f"{r['pct_of_valley']:.1f}", r["under_water_any_storm"],
             f"{r['pct_under_water']:.1f}",
             "" if r["chance_pct"] is None else f"{r['chance_pct']:.1f}",
             r["reported_places"], r["reported_raise"], r["reported_under_water"]]
            for r in rows]
    return write_csv(path, head, body)


def draw_bars(ax, rows, top, color, ink):
    """Horizontal bars: % of each area's buildings that need a higher floor."""
    from .chart import _style
    rows = [r for r in rows if not r["area"].startswith("Other")][:int(top)]
    if not rows:
        return
    y = np.arange(len(rows))[::-1]
    v = [r["pct_of_area"] for r in rows]
    ax.barh(y, v, height=0.62, color=color, edgecolor=ink, linewidth=0.3, zorder=2)
    for yi, r in zip(y, rows):
        ax.text(r["pct_of_area"], yi, f"  {r['label_pct']} · {r['raise']:,} of "
                f"{r['buildings']:,}", va="center", ha="left", color=ink, fontsize=6)
    ax.set_yticks(y, [r["area"] for r in rows])
    top = min(100.0, max(max(v), 1) * 1.05)
    ax.set_xlim(0, top * 1.35)                  # room for the labels after the bars
    ticks = [t for t in (0, 25, 50, 75, 100) if t <= top + 1e-9]
    ax.set_xticks(ticks, [f"{t}%" for t in ticks])
    _style(ax, ink)
    ax.tick_params(axis="y", labelsize=6.5)
