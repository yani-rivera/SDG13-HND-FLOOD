"""The maps of the flood series. Each returns (outputs, provenance_record).

  elevation  height above sea level on the valley grid, with the valley floor's slope:
         low and flat is where water spreads and stays; share of the floor by slope class
  hand   height above the nearest river (HAND) on the valley grid, from the DEM:
         the land the river reaches first; rivers on top; share of the valley floor by class
  rain   rain of the period months as % of normal, region grid, monthly lollipops
         (same map, files and columns as in SDG13-HND-DROUGHT, so the two series join)
  storm  total rain of the storm event(s) from daily CHIRPS, region grid, as mm and as % of
         a normal month; daily bars for the valley floor with the storm days marked
  image  satellite view of the valley after the storms (imagery.dates): true colour plus
         a false-colour companion, where standing water and wet soil show dark
"""

import calendar

import numpy as np
from matplotlib.colors import BoundaryNorm, Normalize, TwoSlopeNorm

from . import chart, hydro, imagery, web
from . import rivers as rv
from .config import load_events
from .daily import daily_paths, days_between
from .grid import area_grid, area_mask, lonlat_to_grid, to_grid
from .monthly import load_on_grid, monthly_series, season
from .outputs import write_csv, write_geotiff, write_gpkg
from .rain import rain_paths
from .render import render_poster
from .sentinel2 import selection_settings


# ---------- shared helpers ----------

def months_label(months):
    ab = [calendar.month_abbr[m] for m in months]
    contiguous = list(months) == list(range(months[0], months[0] + len(months)))
    return f"{ab[0]}–{ab[-1]}" if contiguous and len(ab) > 2 else ", ".join(ab)


def days_label(start, end):
    """'2–7 Nov 2020', '28 Oct–1 Nov 1998', '30 Dec 2020–2 Jan 2021'."""
    if start.year != end.year:
        return f"{start.day} {start:%b} {start.year}–{end.day} {end:%b} {end.year}"
    if start.month != end.month:
        return f"{start.day} {start:%b}–{end.day} {end:%b} {end.year}"
    if start == end:
        return f"{start.day} {start:%b} {start.year}"
    return f"{start.day}–{end.day} {start:%b} {start.year}"


def events_when(events):
    """'3–7 and 16–19 Nov 2020' when all in one month, else each window in full."""
    same = len({(e["start"].year, e["start"].month, e["end"].year, e["end"].month)
                for e in events}) == 1 and all(e["start"].month == e["end"].month for e in events)
    if same and len(events) > 1:
        e0 = events[0]["start"]
        parts = [f"{e['start'].day}–{e['end'].day}" if e["start"] != e["end"] else f"{e['start'].day}"
                 for e in events]
        return f"{names_label(parts)} {e0:%b} {e0.year}"
    return " and ".join(days_label(e["start"], e["end"]) for e in events)


def names_label(names):
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _places_xy(grid, places):
    out = []
    for p in places:
        x, y = lonlat_to_grid(grid, p["lon"], p["lat"])
        l, r, b, t = grid.extent
        if l <= x <= r and b <= y <= t:
            out.append((x, y, p["name"]))
    return out


def _floor_mask(elev, area):
    """Valley floor: at or below the catalog's floor_max_m (whole area if not set)."""
    if area.get("floor_max_m") is None:
        return np.ones(elev.shape, bool)
    return elev <= area["floor_max_m"]


# used when a block's `credit:` line is missing from the config
DEFAULT_CREDITS = {
    "rivers": "Rivers: HydroRIVERS (Lehner & Grill 2013), HydroSHEDS.",
    "dem": "Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
           "2014-2018, provided under COPERNICUS by the European Union and ESA.",
    "elevation": "Height above sea level: Copernicus DEM GLO-30.",
    "hand": "Height above the nearest river: computed from Copernicus DEM GLO-30 (HAND method).",
    "rain": "Rain: CHIRPS v3, Climate Hazards Center, UC Santa Barbara.",
    "storm": "Storm rain: CHIRPS v3 daily (rnl), Climate Hazards Center, UC Santa Barbara.",
    "imagery": "Imagery: contains modified Copernicus Sentinel-2 data (ESA), L2A via "
               "Microsoft Planetary Computer.",
}


def _credit(cfg, key):
    return (cfg.get(key) or {}).get("credit") or DEFAULT_CREDITS.get(key, "")


def _credits(cfg, key, ctx):
    parts = [_credit(cfg, key)]
    if ctx.get("rivers"):
        parts.append(_credit(cfg, "rivers"))
    parts.append(f"Relief: {_credit(cfg, 'dem')}")
    return _with_locator_credit(" ".join(p.strip() for p in parts if p), ctx)


def _hand_note(area):
    """Optional per-valley note for the HAND map (areas.csv column hand_note), e.g. levees
    the 30 m DEM cannot see. Placed first in the credits so it is read."""
    note = (area.get("hand_note") or "").strip()
    return f"Note: {note.rstrip('.')}. " if note else ""


def _lines(ctx, cfg):
    return rv.draw_lines(ctx.get("rivers"), cfg["render"])


def _valley_view(ctx, cfg):
    return {"id": "valley", "label": "Valley", "grid": ctx["grid"], "hill": ctx["hill"],
            "places": _places_xy(ctx["grid"], ctx["places"]), "lines": _lines(ctx, cfg)}


def _region_view(ctx, cfg, box):
    return {"id": "region", "label": "Region", "grid": ctx["rgrid"], "hill": ctx["rhill"],
            "places": _places_xy(ctx["rgrid"], ctx["rplaces"]), "lines": _lines(ctx, cfg),
            "box": box}


def _loc(ctx):
    """Locator for the posters, or None."""
    return ctx.get("locator")


def _with_locator_credit(text, ctx):
    loc = ctx.get("locator")
    if not loc:
        return text
    from .locator import credit_line
    return f"{text} {credit_line(loc['lc'])}"


def _selection(cfg):
    n = cfg["sentinel2"]
    return {"max_items_per_year": int(n["max_items_per_year"]),
            "max_cloud_pct": n["max_cloud_pct"], **selection_settings(n)}


def _rain_box(values, valley, year, used, lo, hi, cmap, norm, exclude=()):
    """Box chart: per month, the valley rain of each normal year (box) and this year (dot)."""
    labels, boxes, points, pcols = [], [], [], []
    for m in used:
        yrs = [float(np.nanmean(values[(y, m)][valley])) for y in range(lo, hi + 1)
               if (y, m) in values and y not in exclude]
        t = float(np.nanmean(values[(year, m)][valley]))
        n = float(np.mean(yrs)) if yrs else float("nan")
        labels.append(calendar.month_abbr[m])
        boxes.append(web.box_stats(yrs, whiskers=(0, 100)))
        points.append(t)
        pcols.append(cmap(norm(100 * t / n)))
    without = f" without {', '.join(map(str, exclude))}" if exclude else ""
    return {"type": "box", "title": f"Monthly rain in the valley: {year} vs {lo}–{hi}{without}",
            "ylabel": "Rain (mm)", "labels": labels, "boxes": boxes, "points": points,
            "point_colors": pcols, "names": [str(year), f"{lo}–{hi}"],
            "note": "Box: the middle half of the normal years; whiskers: the driest and wettest "
                    f"year; dot: {year}."}


def sea_mask(elev, sea_level_m):
    """Sea: ground at or below sea_level_m that touches the edge of the grid
    (inland lowlands below that level are kept as land)."""
    from scipy import ndimage
    low = elev <= sea_level_m
    if not low.any():
        return low
    lab, _ = ndimage.label(low)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    return np.isin(lab, edge[edge > 0])


def flat_water(elev, cell_m, min_km2=0.25, tolerance_m=0.01):
    """Lakes and lagoons: Copernicus GLO-30 (and FABDEM, made from it) sets each water body
    to one flat height, so a connected patch whose 3x3 neighbourhood varies by no more than
    tolerance_m over at least min_km2 is water. Real ground is never that flat over that
    much land in a surface or terrain model (noise alone is decimetres)."""
    from scipy import ndimage
    rng = ndimage.maximum_filter(elev, 3) - ndimage.minimum_filter(elev, 3)
    flat = rng <= tolerance_m
    lab, n = ndimage.label(flat)
    if not n:
        return flat
    sizes = ndimage.sum(flat, lab, index=np.arange(1, n + 1)) * cell_m ** 2 / 1e6
    keep = np.flatnonzero(sizes >= min_km2) + 1
    return np.isin(lab, keep)


def water_masks(elev, cfg, cell_m):
    """(sea, lakes): sea from sea_level_m; lakes from flat_water unless hand.water is off."""
    h = cfg["hand"]
    sea = sea_mask(elev, float(h.get("sea_level_m", 0.0)))
    w = {"detect_flat": True, "min_km2": 0.25, "tolerance_m": 0.01, **(h.get("water") or {})}
    if not w["detect_flat"]:
        return sea, np.zeros_like(sea)
    lakes = flat_water(elev, cell_m, float(w["min_km2"]), float(w["tolerance_m"])) & ~sea
    return sea, lakes


# ---------- elevation ----------

def slope_pct(elev, cell_m, smooth_px=1.5):
    """Slope in % (rise over run x 100). A light smoothing first, since a surface model
    has small bumps (roofs, crowns, field edges) that are not the slope of the ground."""
    z = elev
    if smooth_px and smooth_px > 0:
        from scipy import ndimage
        z = ndimage.gaussian_filter(elev, smooth_px)
    dy, dx = np.gradient(z, cell_m)
    return 100 * np.hypot(dx, dy)


def make_elevation(cfg, ctx, run_dir, refresh):
    area, grid, elev, hill = ctx["area"], ctx["grid"], ctx["elev"], ctx["hill"]
    e, mcfg = cfg["elevation"], cfg["render"]["elevation"]
    sea, lakes = water_masks(elev, cfg, grid.cell_m)
    sea = sea | lakes                       # both painted as water and kept out of the floor
    slope = slope_pct(elev, grid.cell_m, float(e.get("slope_smooth_px", 1.5)))
    edges = [float(v) for v in e["class_edges_m"]]
    from .colors import cmap_from
    cmap = cmap_from(cfg, mcfg["colors"])          # list, colormap name or palette spec
    norm = BoundaryNorm(edges, cmap.N, extend="max")
    floor = _floor_mask(elev, area) & ~sea
    sedges = [float(v) for v in e["slope_edges_pct"]]
    sb = sedges + [np.inf]
    counts = [int(((slope >= lo) & (slope < hi) & floor).sum()) for lo, hi in zip(sb[:-1], sb[1:])]
    total = max(sum(counts), 1)
    shares = [100 * c / total for c in counts]
    scmap = cmap_from(cfg, mcfg.get("slope_colormap", "YlOrBr"))
    scols = [scmap(0.15 + 0.8 * i / max(len(shares) - 1, 1)) for i in range(len(shares))]
    flat_pct = float(e.get("report_below_pct", 1))
    flat_share = 100 * float(((slope < flat_pct) & floor).sum()) / total
    tc = cfg["render"]["title_color"]
    texts = {"title": area["title"],
             "subtitle": f"{area['subtitle']} · Height above sea level",
             "scale_label": "Height above sea level (m)", "fmt": "{:,.0f}",
             "extend": "max", "ticks": edges,
             "credits": _credits(cfg, "elevation", ctx)}
    aid = area["area_id"]
    outs = render_poster(grid, np.where(sea, np.nan, elev), cmap, norm, hill, texts,
                         cfg["render"], run_dir / f"elevation_{aid}",
                         places=_places_xy(grid, ctx["places"]), lines=_lines(ctx, cfg),
                         mask_color=(sea, cfg["render"]["sea_color"]), locator=_loc(ctx),
                         chart=lambda ax: chart.classes(ax, sedges, shares, scols, tc, unit="%",
                                                        title="Valley floor by slope")
                         + f" · {flat_share:.0f}% slopes less than {flat_pct:g}%")
    outs.append(write_geotiff(run_dir / f"elevation_{aid}.tif", grid,
                              [("elevation_m", np.where(sea, np.nan, elev)),
                               ("slope_pct", np.where(sea, np.nan, slope))]))
    cell_km2 = grid.cell_m ** 2 / 1e6
    rows = [[f"{lo:g}", "" if np.isinf(hi) else f"{hi:g}", f"{c * cell_km2:.3f}", f"{sh:.2f}"]
            for (lo, hi), c, sh in zip(zip(sb[:-1], sb[1:]), counts, shares)]
    outs.append(write_csv(run_dir / f"elevation_{aid}_slope.csv",
                          ["slope_min_pct", "slope_max_pct", "area_km2", "share_of_floor_pct"],
                          rows))
    web.add_layer(ctx, cfg, _valley_view(ctx, cfg), {
        "id": "elevation", "label": "Height above sea", "subtitle": texts["subtitle"],
        "data": np.where(sea, np.nan, elev), "cmap": cmap, "norm": norm,
        "mask_color": (sea, cfg["render"]["sea_color"]),
        "legend": {"label": texts["scale_label"], "fmt": "{:,.0f}", "extend": "max", "ticks": edges},
        "reads": [{"tpl": "Height above sea level: {v} m", "data": np.where(sea, np.nan, elev), "dec": 0},
                  {"tpl": "Slope: {v}%", "data": np.where(sea, np.nan, slope), "dec": 1}],
        "summary": f"{flat_share:.0f}% of the valley floor slopes less than {flat_pct:g}%.",
        "credits": texts["credits"],
        "chart": {"type": "bars", "title": "Valley floor by slope", "ylabel": "Share of valley floor (%)",
                  "labels": [f"{sedges[i]:g}–{sedges[i + 1]:g}%" for i in range(len(sedges) - 1)]
                  + [f">{sedges[-1]:g}%"], "values": shares, "colors": scols, "value_fmt": "{v}%"}})
    fl = floor & np.isfinite(elev)
    rec = {"resolution_m": grid.cell_m, "class_edges_m": edges, "slope_edges_pct": sedges,
           "slope_smooth_px": float(e.get("slope_smooth_px", 1.5)),
           f"share_of_floor_slope_below_{flat_pct:g}pct": round(flat_share, 2),
           "floor_elevation_median_m": round(float(np.median(elev[fl])), 1) if fl.any() else None,
           "floor_km2": round(total * cell_km2, 2),
           "note": "Copernicus GLO-30 is a surface model: heights include buildings and trees.",
           "sources": []}
    print(f"      valley floor: median {rec['floor_elevation_median_m']} m above sea; "
          f"{flat_share:.0f}% slopes less than {flat_pct:g}%")
    return outs, rec


# ---------- HAND ----------

def hand_fields(cfg, ctx):
    """HAND and its masks on the valley grid, computed once per run and shared by the
    hand and depth maps: {hand, sea, sea_only, lakes, off_map, streams, routing, burned}."""
    if ctx.get("_hand") is not None:
        return ctx["_hand"]
    h = cfg["hand"]
    if float(h.get("buffer_km", 0) or 0) > 0:
        ctx["_hand"] = _hand_buffered(cfg, ctx, float(h["buffer_km"]))
        return ctx["_hand"]
    grid, elev = ctx["grid"], ctx["elev"]
    sea_only, lakes = water_masks(elev, cfg, grid.cell_m)
    sea = sea_only | lakes                  # water: an outlet for routing, painted as water
    rivers = ctx.get("rivers")
    burned = np.zeros(grid.shape, bool)
    route_elev = elev
    if rivers and float(h.get("burn_m", 0)) > 0:
        burned = rv.burn_mask(rivers, grid, float(h.get("burn_min_upland_km2", 200)))
        route_elev = elev - float(h["burn_m"]) * burned
    print(f"      routing {grid.width} x {grid.height} cells"
          + (f"; rivers burned {h['burn_m']} m into {int(burned.sum()):,} cells" if burned.any() else ""))
    routing = hydro.route(route_elev, grid.cell_m, sea)
    streams = (routing["acc_km2"] >= float(h["stream_threshold_km2"])) & ~sea
    hand, off_map = hydro.hand(elev, routing, streams, sea)
    if lakes.any():
        print(f"      lakes and lagoons (flat water): {lakes.sum() * grid.cell_m ** 2 / 1e6:,.1f} km²")
    if off_map.any():
        print(f"      drains off the map before a river (left blank): "
              f"{off_map.sum() * grid.cell_m ** 2 / 1e6:,.1f} km²")
    ctx["_hand"] = {"hand": hand, "sea": sea, "sea_only": sea_only, "lakes": lakes,
                    "off_map": off_map, "streams": streams, "routing": routing, "burned": burned}
    return ctx["_hand"]


def _hand_buffered(cfg, ctx, buffer_km):
    """HAND routed on the area grown by buffer_km on every side, then cut back to the area.
    In a small box much of the land drains out of the box before it reaches a river; with the
    buffer, the rivers just outside count and that land gets a height above them."""
    import math
    from .dem import get_dem
    area, grid = ctx["area"], ctx["grid"]
    lat = (area["south"] + area["north"]) / 2
    dlat, dlon = buffer_km / 110.57, buffer_km / (111.32 * math.cos(math.radians(lat)))
    big = {**area, "area_id": f"{area['area_id']}_BUF{buffer_km:g}KM",
           "west": area["west"] - dlon, "east": area["east"] + dlon,
           "south": area["south"] - dlat, "north": area["north"] + dlat}
    bgrid = area_grid(big, cfg["hand"]["resolution_m"])
    belev, src, _ = get_dem(cfg, big, bgrid)
    ctx.setdefault("_extra_dem_sources", []).extend(src)
    print(f"      HAND routed on the area plus {buffer_km:g} km on every side")
    sub = {**ctx, "grid": bgrid, "elev": belev, "_hand": None}
    cfg_nobuf = {**cfg, "hand": {**cfg["hand"], "buffer_km": 0}}
    hf = hand_fields(cfg_nobuf, sub)

    def cut(a, as_bool=False):
        v = to_grid(np.asarray(a, "float32"), grid, "nearest", src_transform=bgrid.transform,
                    src_crs=bgrid.crs)
        return (np.nan_to_num(v) > 0.5) if as_bool else v
    out = {k: cut(hf[k], True) for k in ("sea", "sea_only", "lakes", "off_map", "streams",
                                          "burned")}
    out["hand"] = cut(hf["hand"])
    out["routing"] = {"acc_km2": cut(hf["routing"]["acc_km2"])}
    out["buffer_km"] = buffer_km
    print(f"      in the area itself: {out['off_map'].sum() * grid.cell_m ** 2 / 1e6:,.1f} km² "
          "drain off the buffered map (left blank); the lines above are for the buffered area")
    return out


def make_hand(cfg, ctx, run_dir, refresh):
    area, grid, elev, hill = ctx["area"], ctx["grid"], ctx["elev"], ctx["hill"]
    h, mcfg = cfg["hand"], cfg["render"]["hand"]
    hf = hand_fields(cfg, ctx)
    hand, sea, sea_only, lakes = hf["hand"], hf["sea"], hf["sea_only"], hf["lakes"]
    off_map, streams, routing, burned = hf["off_map"], hf["streams"], hf["routing"], hf["burned"]
    rivers = ctx.get("rivers")

    edges = [float(v) for v in h["class_edges_m"]]
    from .colors import cmap_from
    cmap = cmap_from(cfg, mcfg["colormap"])
    norm = BoundaryNorm(edges, cmap.N, extend="max")
    floor = _floor_mask(elev, area) & ~sea & np.isfinite(hand)
    cell_km2 = grid.cell_m ** 2 / 1e6
    bounds = edges + [np.inf]
    counts = [int(((hand >= lo) & (hand < hi) & floor).sum()) for lo, hi in zip(bounds[:-1], bounds[1:])]
    total = max(sum(counts), 1)
    shares = [100 * c / total for c in counts]
    mids = [(lo + hi) / 2 for lo, hi in zip(edges[:-1], edges[1:])] + [edges[-1] * 1.5]
    class_colors = [cmap(norm(m)) for m in mids]
    low_m = float(h.get("report_below_m", 2))
    low_share = 100 * float(((hand < low_m) & floor).sum()) / total
    tc = cfg["render"]["title_color"]
    texts = {"title": area["title"],
             "subtitle": f"{area['subtitle']} · Height above the nearest river",
             "scale_label": "Height above the nearest river (m)", "fmt": "{:g}",
             "extend": "max", "ticks": edges,
             "credits": _hand_note(area) + _credits(cfg, "hand", ctx)}
    aid = area["area_id"]
    shown = np.where(sea, np.nan, hand)
    outs = render_poster(grid, shown, cmap, norm, hill, texts, cfg["render"],
                         run_dir / f"hand_{aid}", places=_places_xy(grid, ctx["places"]),
                         lines=_lines(ctx, cfg), mask_color=(sea, cfg["render"]["sea_color"]),
                         locator=_loc(ctx),
                         chart=lambda ax: chart.classes(ax, edges, shares, class_colors, tc)
                         + f" · {low_share:.0f}% is less than {low_m:g} m above a river")
    outs.append(write_geotiff(run_dir / f"hand_{aid}.tif", grid,
                              [("elevation_m", np.where(sea, np.nan, elev)),
                               ("hand_m", hand),
                               ("upstream_area_km2", routing["acc_km2"]),
                               ("stream", streams.astype("float32")),
                               ("sea", sea_only.astype("float32")),
                               ("lake", lakes.astype("float32")),
                               ("off_map", off_map.astype("float32"))]))
    web.add_layer(ctx, cfg, _valley_view(ctx, cfg), {
        "id": "hand", "label": "Height above the river", "subtitle": texts["subtitle"],
        "data": shown, "cmap": cmap, "norm": norm, "mask_color": (sea, cfg["render"]["sea_color"]),
        "legend": {"label": texts["scale_label"], "fmt": "{:g}", "extend": "max", "ticks": edges},
        "reads": [{"tpl": "{v} m above the nearest river", "data": hand, "dec": 1},
                  {"tpl": "{v} m above sea", "data": np.where(sea, np.nan, elev), "dec": 0}],
        "summary": f"{low_share:.0f}% of the valley floor is less than {low_m:g} m above a river.",
        "credits": texts["credits"],
        "chart": {"type": "bars", "title": "Valley floor by height above the nearest river",
                  "ylabel": "Share of valley floor (%)",
                  "labels": [f"{edges[i]:g}–{edges[i + 1]:g}" for i in range(len(edges) - 1)]
                  + [f">{edges[-1]:g}"], "values": shares, "colors": class_colors,
                  "value_fmt": "{v}%"}})
    rows = []
    for (lo, hi), c, sh in zip(zip(bounds[:-1], bounds[1:]), counts, shares):
        rows.append([f"{lo:g}", "" if np.isinf(hi) else f"{hi:g}",
                     f"{c * cell_km2:.3f}", f"{sh:.2f}"])
    outs.append(write_csv(run_dir / f"hand_{aid}_classes.csv",
                          ["hand_min_m", "hand_max_m", "area_km2", "share_of_floor_pct"], rows))
    if rivers and len(rivers["geoms"]):
        outs.append(write_gpkg(run_dir / f"flood_{aid}.gpkg", {"rivers": rv.layer(rivers)},
                               grid.crs))
    rec = {"resolution_m": grid.cell_m, "stream_threshold_km2": float(h["stream_threshold_km2"]),
           "burn_m": float(h.get("burn_m", 0)) if burned.any() else 0.0,
           "burned_cells": int(burned.sum()), "sea_level_m": float(h.get("sea_level_m", 0.0)),
           "sea_cells": int(sea_only.sum()), "lake_cells": int(lakes.sum()),
           "lake_km2": round(float(lakes.sum()) * cell_km2, 2),
           "off_map_cells": int(off_map.sum()), "buffer_km": float(h.get("buffer_km", 0) or 0),
           "water_detection": {"detect_flat": True, "min_km2": 0.25, "tolerance_m": 0.01,
                               **(h.get("water") or {})},
           "stream_cells": int(streams.sum()),
           "class_edges_m": edges,
           f"share_of_floor_below_{low_m:g}m_pct": round(low_share, 2),
           "floor_km2": round(total * cell_km2, 2),
           "method": "priority-flood fill (Barnes et al. 2014), D8 with flats drained along "
                     "the flood path, HAND (Renno et al. 2008; Nobre et al. 2011)",
           "note": "Copernicus GLO-30 is a surface model: buildings and trees raise the "
                   "ground, so HAND reads high in towns and forests.",
           "sources": []}
    print(f"      {low_share:.0f}% of the valley floor is less than {low_m:g} m above a river")
    return outs, rec


# ---------- rain (same as SDG13-HND-DROUGHT) ----------

def make_rain(cfg, ctx, run_dir, refresh):
    region, grid, elev, hill = ctx["region"], ctx["rgrid"], ctx["relev"], ctx["rhill"]
    p, mcfg = cfg["period"], cfg["render"]["rain"]
    year, months = int(p["target_year"]), [int(m) for m in p["months"]]
    lo, hi = cfg["rain"]["normal_years"]
    years = list(range(lo, hi + 1)) + [year]
    paths, sources = rain_paths(cfg, region, years, months, refresh)
    values = load_on_grid(paths, grid, cfg["rain"].get("resampling", "bilinear"))
    excl = (year,) if lo <= year <= hi else ()
    if excl:
        print(f"      {year} is inside the {lo}–{hi} normal, so it is left out of the normal")
    target, normal, used, n_years = season(values, year, months, (lo, hi), "sum", exclude=excl)
    vmask, vbox = area_mask(grid, ctx["area"])
    valley = vmask & _floor_mask(elev, ctx["area"])
    if not valley.any():
        valley = vmask
    rows = monthly_series(values, valley, year, used, (lo, hi), exclude=excl)
    with np.errstate(invalid="ignore", divide="ignore"):
        pct = 100 * target / normal
    span = float(mcfg["limit_pct"])
    norm = TwoSlopeNorm(100.0, max(0.0, 100 - span), 100 + span)
    from .colors import cmap_from
    cmap = cmap_from(cfg, mcfg["colormap"])
    without = f" without {year}" if excl else ""
    texts = {"title": region["title"],
             "subtitle": f"{region['subtitle']} · Rain, {months_label(used)} {year} vs "
                         f"{lo}–{hi}{without}",
             "scale_label": f"Rain, % of {lo}–{hi} normal{without}", "fmt": "{:,.0f}%",
             "credits": _credits(cfg, "rain", ctx)}
    rid = region["area_id"]
    tc, bg = cfg["render"]["title_color"], cfg["render"]["background"]
    outs = render_poster(grid, pct, cmap, norm, hill, texts, cfg["render"],
                         run_dir / f"rain_{rid}", places=_places_xy(grid, ctx["rplaces"]),
                         box=vbox, lines=_lines(ctx, cfg),
                         mask_color=(~np.isfinite(pct), cfg["render"]["sea_color"]),
                         locator=_loc(ctx),
                         chart=lambda ax: chart.monthly(ax, rows, "rain", cmap, norm, tc, bg, year,
                                                        f"{lo}–{hi} normal{without}"))
    web.add_layer(ctx, cfg, _region_view(ctx, cfg, vbox), {
        "id": "rain", "label": f"Rain {months_label(used)} {year}", "subtitle": texts["subtitle"],
        "data": pct, "cmap": cmap, "norm": norm,
        "mask_color": (~np.isfinite(pct), cfg["render"]["sea_color"]),
        "legend": {"label": texts["scale_label"], "fmt": "{:,.0f}%"},
        "reads": [{"tpl": "Rain: {v}% of normal", "data": pct, "dec": 0},
                  {"tpl": "{v} mm", "data": target, "dec": 0}],
        "summary": f"Valley floor: {float(np.nanmean(pct[valley])):,.0f}% of the normal rain.",
        "credits": texts["credits"],
        "chart": _rain_box(values, valley, year, used, lo, hi, cmap, norm, exclude=excl)})
    outs.append(write_geotiff(run_dir / f"rain_{rid}.tif", grid,
                              [("rain_target_mm", target), ("rain_normal_mm", normal),
                               ("rain_pct_of_normal", pct), ("rain_diff_mm", target - normal)]))
    outs.append(write_csv(run_dir / f"rain_{ctx['area']['area_id']}_monthly.csv",
                          ["month", "target_mm", "normal_mm", "pct_of_normal"],
                          [[r["month"], f"{r['target']:.1f}", f"{r['normal']:.1f}",
                            f"{100 * r['target'] / r['normal']:.1f}"] for r in rows]))
    rec = {"target_year": year, "months_requested": months, "months_used": used,
           "months_missing": [m for m in months if m not in used], "normal_years": [lo, hi],
           "normal_years_complete": n_years, "normal_years_excluded": list(excl),
           "resampling": cfg["rain"].get("resampling", "bilinear"),
           "valley_pct_of_normal": round(float(np.nanmean(pct[valley])), 1),
           "sources": sources if len(sources) <= 12 else sources[:3] + [
               f"... {len(sources)} files in total, pattern {cfg['rain'].get('url_template', '')}"]}
    return outs, rec


# ---------- storm ----------

def make_storm(cfg, ctx, run_dir, refresh):
    region, grid, elev, hill = ctx["region"], ctx["rgrid"], ctx["relev"], ctx["rhill"]
    s, mcfg = cfg["storm"], cfg["render"]["storm"]
    events = load_events(cfg, s["event_ids"])
    event_of = {}
    for ev in events:
        for d in days_between(ev["start"], ev["end"]):
            event_of.setdefault(d, ev)
    first, last = min(event_of), max(event_of)
    from datetime import timedelta
    window = days_between(first - timedelta(days=int(s.get("chart_days_before", 3))),
                          last + timedelta(days=int(s.get("chart_days_after", 5))))
    paths, sources = daily_paths(cfg, region, window, refresh)
    resampling = cfg["rain"].get("resampling", "bilinear")
    vals = {d: to_grid(p, grid, resampling) for d, p in paths.items() if p is not None}
    ev_days = sorted(event_of)
    used = [d for d in ev_days if d in vals]
    if not used:
        raise RuntimeError("no daily rain for any storm day")
    total = np.sum(np.stack([vals[d] for d in used]), axis=0)

    # a normal month (or months) for scale: the monthly CHIRPS normal
    lo, hi = cfg["rain"]["normal_years"]
    months = sorted({d.month for d in ev_days})
    mpaths, msources = rain_paths(cfg, region, list(range(lo, hi + 1)), months, refresh)
    mvals = load_on_grid(mpaths, grid, resampling)
    excl = sorted({d.year for d in ev_days} & set(range(lo, hi + 1)))
    per_month = []
    for m in months:
        yrs = [mvals[(y, m)] for y in range(lo, hi + 1) if (y, m) in mvals and y not in excl]
        if not yrs:
            raise RuntimeError(f"no monthly rain for the {lo}–{hi} normal of month {m}")
        per_month.append(np.mean(np.stack(yrs), axis=0))
    normal = np.sum(np.stack(per_month), axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        pct = 100 * total / normal

    vmask, vbox = area_mask(grid, ctx["area"])
    valley = vmask & _floor_mask(elev, ctx["area"])
    if not valley.any():
        valley = vmask
    v_total = float(np.nanmean(total[valley]))
    v_pct = float(np.nanmean(pct[valley]))
    rows = []
    for d in window:
        ev = event_of.get(d)
        rows.append({"date": d, "rain_mm": float(np.nanmean(vals[d][valley])) if d in vals else np.nan,
                     "event_id": ev["event_id"] if ev else "",
                     "event_name": ev["name"] if ev else ""})

    vmax = mcfg.get("limit_mm") or float(np.nanpercentile(total, 99))
    from .colors import cmap_from
    cmap, norm = cmap_from(cfg, mcfg["colormap"]), Normalize(0, vmax)
    names = names_label(ev["name"] for ev in events)
    when = events_when(events)
    month_word = names_label(calendar.month_name[m] for m in months)
    tc = cfg["render"]["title_color"]
    texts = {"title": region["title"],
             "subtitle": f"{region['subtitle']} · Rain of {names}, {when}",
             "scale_label": f"Storm rain ({len(used)} day{'s' if len(used) != 1 else ''}, mm)",
             "fmt": "{:,.0f}", "extend": "max",
             "credits": _credits(cfg, "storm", ctx)}
    rid, aid = region["area_id"], ctx["area"]["area_id"]
    without = f" without {', '.join(map(str, excl))}" if excl else ""
    heading_extra = (f" · storms: {v_total:,.0f} mm, {v_pct:,.0f}% of a normal {month_word} "
                     f"({lo}–{hi}{without})")
    outs = render_poster(grid, total, cmap, norm, hill, texts, cfg["render"],
                         run_dir / f"storm_{rid}", places=_places_xy(grid, ctx["rplaces"]),
                         box=vbox, lines=_lines(ctx, cfg),
                         mask_color=(~np.isfinite(total), cfg["render"]["sea_color"]),
                         locator=_loc(ctx),
                         chart=lambda ax: chart.daily(ax, rows, tc, cmap(0.8)) + heading_extra)
    web.add_layer(ctx, cfg, _region_view(ctx, cfg, vbox), {
        "id": "storm", "label": f"Rain of {names}", "subtitle": texts["subtitle"],
        "data": total, "cmap": cmap, "norm": norm,
        "mask_color": (~np.isfinite(total), cfg["render"]["sea_color"]),
        "legend": {"label": texts["scale_label"], "fmt": "{:,.0f}", "extend": "max"},
        "reads": [{"tpl": "Storm rain: {v} mm", "data": total, "dec": 0},
                  {"tpl": f"{{v}}% of a normal {month_word}", "data": pct, "dec": 0}],
        "summary": f"Valley floor: {v_total:,.0f} mm in {len(used)} storm days, "
                   f"{v_pct:,.0f}% of a normal {month_word}.",
        "credits": texts["credits"],
        "chart": {"type": "bars", "title": "Daily rain on the valley floor (storm days coloured)",
                  "ylabel": "Rain (mm per day)", "labels": [f"{r['date']:%d %b}" for r in rows],
                  "values": [r["rain_mm"] for r in rows],
                  "colors": [cmap(0.8) if r["event_id"] else "#9aa7ad" for r in rows],
                  "label_every": max(1, int(np.ceil(len(rows) / 6)))}})
    outs.append(write_geotiff(run_dir / f"storm_{rid}.tif", grid,
                              [("storm_total_mm", total), ("normal_month_mm", normal),
                               ("storm_pct_of_normal_month", pct)]))
    outs.append(write_csv(run_dir / f"storm_{aid}_daily.csv", ["date", "rain_mm", "event_id"],
                          [[r["date"].isoformat(),
                            "" if not np.isfinite(r["rain_mm"]) else f"{r['rain_mm']:.1f}",
                            r["event_id"]] for r in rows]))
    missing = [d.isoformat() for d in ev_days if d not in vals]
    rec = {"events": [{"event_id": ev["event_id"], "name": ev["name"],
                       "start": ev["start"].isoformat(), "end": ev["end"].isoformat()}
                      for ev in events],
           "storm_days_used": len(used), "storm_days_missing": missing,
           "normal_months": months, "normal_years": [lo, hi], "normal_years_excluded": excl,
           "valley_storm_total_mm": round(v_total, 1),
           "valley_pct_of_normal_month": round(v_pct, 1),
           "sources": (sources + msources) if len(sources) + len(msources) <= 12 else
           sources[:3] + [f"... {len(sources)} daily files, pattern {s.get('url_template', '')}",
                          f"... {len(msources)} monthly files for the normal"]}
    print(f"      valley floor: {v_total:,.0f} mm in {len(used)} storm days, "
          f"{v_pct:,.0f}% of a normal {month_word}")
    if missing:
        print(f"      storm days missing: {', '.join(missing)}")
    return outs, rec


# ---------- satellite images ----------

def make_image(cfg, ctx, run_dir, refresh):
    area, icfg = ctx["area"], cfg["imagery"]
    p = cfg["period"]
    year, months = int(p["target_year"]), [int(m) for m in p["months"]]
    dates = icfg.get("dates")
    grid = area_grid(area, icfg["resolution_m"])
    comp, scenes, sources = imagery.season_composite(cfg, area, grid, year, months, refresh,
                                                     dates=dates)
    clear = imagery.clear_share(comp)
    n = len(scenes)
    if dates:
        from datetime import date
        d0, d1 = (date.fromisoformat(str(d)) for d in dates)
        when = days_label(d0, d1)
    else:
        when = f"{months_label(months)} {year}"
    places = _places_xy(grid, ctx["places"])
    lines = _lines(ctx, cfg) if icfg.get("show_rivers", False) else ()
    aid = area["area_id"]
    how = (f"Cloud-free median of {n} Sentinel-2 scene{'s' if n != 1 else ''}, {when}, "
           f"{icfg['resolution_m']:g} m.")
    outs = []
    tcfg = icfg["true_color"]
    texts = {"title": area["title"],
             "subtitle": f"{area['subtitle']} · {tcfg['label']}, {when}",
             "credits": _with_locator_credit(_credit(cfg, "imagery"), ctx), "note": how}
    rcfg = {**cfg["render"], "figure_width_in": tcfg.get("figure_width_in",
                                                         cfg["render"]["figure_width_in"])}
    outs += render_poster(grid, imagery.to_rgba(comp, ("red", "green", "blue"), tcfg),
                          None, None, None, texts, rcfg, run_dir / f"image_{aid}",
                          places=places, lines=lines, locator=_loc(ctx))
    vw = ({"id": "valley", "label": "Valley", "grid": grid, "hill": None, "places": places,
           "lines": _lines(ctx, cfg)} if "grid" not in ctx else _valley_view(ctx, cfg))
    web.add_layer(ctx, cfg, vw, {
        "id": "image", "label": tcfg["label"], "subtitle": texts["subtitle"],
        "rgba": imagery.to_rgba(comp, ("red", "green", "blue"), tcfg), "summary": how,
        "credits": texts["credits"]})
    fcfg = icfg["false_color"]
    web.add_layer(ctx, cfg, vw, {
        "id": "falsecolor", "label": fcfg["label"], "subtitle": f"{area['subtitle']} · {fcfg['label']}, {when}",
        "rgba": imagery.to_rgba(comp, ("nir", "red", "green"), fcfg),
        "key": [[k["color"], k["label"]] for k in fcfg["key"]], "summary": how,
        "credits": texts["credits"]})
    texts = {"title": area["title"],
             "subtitle": f"{area['subtitle']} · {fcfg['label']}, {when}",
             "scale_label": fcfg.get("key_heading", ""), "credits": _credit(cfg, "imagery")}
    rcfg = {**cfg["render"], "figure_width_in": fcfg.get("figure_width_in", 6)}
    outs += render_poster(grid, imagery.to_rgba(comp, ("nir", "red", "green"), fcfg),
                          None, None, None, texts, rcfg, run_dir / f"falsecolor_{aid}",
                          places=places, key=[(k["color"], k["label"]) for k in fcfg["key"]],
                          lines=lines)
    outs.append(write_geotiff(run_dir / f"image_{aid}.tif", grid,
                              [(f"{b}_reflectance", comp[i])
                               for i, b in enumerate(imagery.BAND_NAMES)]))
    outs.append(write_csv(run_dir / f"image_{aid}_scenes.csv", imagery.SCENE_FIELDS,
                          [[r.get(f, "") for f in imagery.SCENE_FIELDS] for r in scenes]))
    rec = {"target_year": year, "months": months, "dates": dates,
           "resolution_m": icfg["resolution_m"], "scene_selection": _selection(cfg),
           "scenes_per_tile_used": imagery.tiles_of_rows(scenes),
           "n_scenes": n, "clear_share": round(clear, 4),
           "true_color": {k: v for k, v in tcfg.items() if k != "label"},
           "false_color": {k: v for k, v in fcfg.items() if k not in ("label", "key")},
           "sources": sources}
    print(f"      clear (cloud-free) share of the valley: {clear:.1%}; the rest stays a grey gap")
    if clear < 0.9:
        print("      to fill the gaps, widen imagery.dates or raise sentinel2.max_items_per_year "
              "or sentinel2.max_cloud_pct")
    return outs, rec


MAKERS = {"elevation": make_elevation, "hand": make_hand, "rain": make_rain, "storm": make_storm, "image": make_image}

from . import depth  # noqa: E402  (depth uses the helpers above)
from . import floor  # noqa: E402
MAKERS["depth"] = depth.make_depth
MAKERS["floor"] = floor.make_floor
