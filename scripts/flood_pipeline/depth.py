"""Water depth after a storm, from an observed flood outline and the DEM.

The outline (where the water was) comes from a mapping service: Copernicus EMS delineation
products, UNOSAT satellite-detected water, or any polygon or raster you trust, read from your
disk with its origin stated. The depth is estimated as in FwDET, the Floodwater Depth
Estimation Tool (Cohen et al. 2018, 2019):

  1. the edge of the flood is where the water surface meets the ground, so the ground height
     at the edge is the water level there; it is taken halfway between the last wet cell and
     the dry cells next to it, since the waterline lies between them (the wet edge alone reads
     the level too low). Edges against the sea, lakes, the map edge or land outside the mapped
     area are not real shores and are left out;
  2. dry specks inside the flood are filled, shores near the end of the mapped area are left
     out, and the levels are smoothed along the shore, since a 30 m DEM is noisy at the edge;
  3. every flooded cell takes the level of its nearest shore cell;
  4. depth = water level - ground, 0 or more.

It is an estimate: only as good as the DEM (1 m of DEM error is 1 m of depth) and the outline
(radar misses water under trees and between buildings), and for the moment the image was taken.

References
  Cohen, S. et al. (2018). Estimating floodwater depths from flood inundation maps and
  topography. JAWRA 54(4), 847-858. doi:10.1111/1752-1688.12609
  Cohen, S. et al. (2019). The Floodwater Depth Estimation Tool (FwDET v2.0) for improved
  remote sensing analysis of coastal flooding. NHESS 19, 2053-2065. doi:10.5194/nhess-19-2053-2019
"""

from fnmatch import fnmatch
from pathlib import Path

import numpy as np
from scipy import ndimage

from .config import resolve

DEFAULTS = {"class_edges_m": [0, 0.5, 1, 2, 3, 5], "smooth_px": 7, "min_patch_km2": 0.05,
            "fill_islands_km2": 0.05, "edge_buffer_px": 3,
            "colormap": "water", "dry_color": "#f1ecdd", "unmapped_color": "#cfcac0",
            "compare": None,
            "compare_colors": {"first_only": "#b9c7dd", "both": "#123a6b", "second_only": "#4fb0c6"},
            "credit": "Water depth: estimated from the flood outline and the "
            "DEM (FwDET method, Cohen et al. 2018, 2019)."}
REQUIRED_ORIGIN = ("name", "url")


# ---------- config ----------

def depth_config(cfg):
    return {**DEFAULTS, **(cfg.get("depth") or {})}


def check_depth(cfg):
    """Fail early: every event has at least one outline file that exists, with its origin."""
    d = depth_config(cfg)
    events = d.get("events") or []
    if not events:
        raise ValueError("maps lists depth, but depth.events is empty: add the flood outline "
                         "file(s) for at least one event (see new_blocks.yaml)")
    edges = [float(v) for v in d["class_edges_m"]]
    if edges != sorted(edges) or len(edges) < 2 or edges[0] != 0:
        raise ValueError("depth.class_edges_m must start at 0 and increase, e.g. [0, 0.5, 1, 2, 3, 5]")
    if int(d["smooth_px"]) < 1 or int(d["edge_buffer_px"]) < 1:
        raise ValueError("depth.smooth_px and depth.edge_buffer_px must be 1 or more")
    if float(d["min_patch_km2"]) < 0 or float(d["fill_islands_km2"]) < 0:
        raise ValueError("depth.min_patch_km2 and depth.fill_islands_km2 must be 0 or more")
    cmp_ids = d.get("compare")
    if cmp_ids:
        ids = [str(e.get("id")) for e in events]
        if len(cmp_ids) != 2 or any(str(c) not in ids for c in cmp_ids):
            raise ValueError(f"depth.compare: give two event ids from depth.events {ids}, "
                             "e.g. [ETA, IOTA] (first, then second)")
    for ev in events:
        eid = str(ev.get("id") or "")
        if not eid:
            raise ValueError("depth.events: every event needs an id (e.g. IOTA)")
        if not ev.get("files"):
            raise ValueError(f"depth.events {eid}: list the outline file(s) under files:")
        for f in (list(ev["files"]) + list(ev.get("aoi") or []) + list(ev.get("footprint") or [])
                  + list(ev.get("exclude") or [])):
            p = resolve(cfg, f.get("path") or "")
            if not f.get("path") or not Path(p).exists():
                raise ValueError(f"depth.events {eid}: file not found: {p}")
            og = f.get("origin") or ev.get("origin") or {}
            missing = [k for k in REQUIRED_ORIGIN if not str(og.get(k) or "").strip()]
            if missing:
                raise ValueError(
                    f"depth.events {eid}: say where {Path(p).name} was obtained (origin: name, "
                    f"url; obtained and license recommended). Missing: {', '.join(missing)}")


# ---------- reading the outline ----------

def _vector_paths(path, match):
    """The vector file(s) to read: the file itself, or members of a .zip / folder whose names
    match the pattern (e.g. '*observedEventA*.shp' in an EMS vector package)."""
    p = Path(path)
    if p.suffix.lower() == ".zip":
        import zipfile
        names = [n for n in zipfile.ZipFile(p).namelist()
                 if n.lower().endswith((".shp", ".gpkg", ".geojson", ".json"))
                 and fnmatch(n.rsplit("/", 1)[-1], match or "*")]
        return [f"/vsizip/{p.as_posix()}/{n}" for n in names]
    if p.is_dir():
        return [str(q) for q in sorted(p.rglob(match or "*"))
                if q.suffix.lower() in (".shp", ".gpkg", ".geojson", ".json")]
    return [str(p)]


def _rasterize_vector(src, grid, layer=None, where=None):
    import pyogrio
    import shapely
    from rasterio.features import rasterize
    from rasterio.warp import transform as warp_transform
    kw = {}
    if layer:
        kw["layer"] = layer
    if where:
        kw["where"] = where
    meta, _, wkb, _ = pyogrio.raw.read(src, **kw)
    geoms = shapely.make_valid(shapely.from_wkb(wkb))
    geoms = geoms[~shapely.is_empty(geoms)]
    if not len(geoms):
        return np.zeros(grid.shape, bool), 0
    src_crs = meta.get("crs") or "EPSG:4326"
    if str(src_crs).upper() != str(grid.crs).upper():
        coords = shapely.get_coordinates(geoms)
        x, y = warp_transform(src_crs, grid.crs, coords[:, 0].tolist(), coords[:, 1].tolist())
        geoms = shapely.set_coordinates(geoms.copy(), np.column_stack([x, y]))
    out = rasterize(((g, 1) for g in geoms), out_shape=grid.shape, transform=grid.transform,
                    fill=0, dtype="uint8")
    return out.astype(bool), int(len(geoms))


def read_mask(cfg, grid, entries):
    """Union of the entries on the grid: vector polygons (also inside a .zip) or rasters
    (any value above 0 is water). Returns (mask, records for provenance)."""
    from .provenance import file_sha256
    from .grid import to_grid
    mask = np.zeros(grid.shape, bool)
    recs = []
    for f in entries:
        path = resolve(cfg, f["path"])
        if Path(path).suffix.lower() in (".tif", ".tiff"):
            v = to_grid(str(path), grid, "nearest", band=int(f.get("band", 1)))
            part, n = np.nan_to_num(v) > 0, None
            srcs = [str(path)]
        else:
            srcs = _vector_paths(path, f.get("match"))
            if not srcs:
                raise RuntimeError(f"{Path(path).name}: nothing matches {f.get('match')!r}")
            part, n = np.zeros(grid.shape, bool), 0
            for s in srcs:
                m, k = _rasterize_vector(s, grid, f.get("layer"), f.get("where"))
                part |= m
                n += k
        mask |= part
        if Path(path).is_dir():             # a folder: one fingerprint per file actually read
            sha = {Path(x).name: file_sha256(x) for x in srcs}
        else:                               # a file or a .zip package
            sha = file_sha256(path)
        recs.append({"file": Path(path).name, "sha256": sha,
                     "read": [s.rsplit("/", 1)[-1] for s in srcs], "features": n,
                     "where": f.get("where"), "cells": int(part.sum()),
                     "origin": {k: str(v) for k, v in (f.get("origin") or {}).items()
                                if v is not None}})
    return mask, recs


# ---------- depth ----------

def remove_small(mask, cell_m, min_km2):
    if not min_km2 or not mask.any():
        return mask
    lab, n = ndimage.label(mask)
    sizes = ndimage.sum(mask, lab, index=np.arange(1, n + 1)) * cell_m ** 2 / 1e6
    return np.isin(lab, np.flatnonzero(sizes >= min_km2) + 1)


def fill_islands(mask, cell_m, max_km2):
    """Treat dry islands smaller than max_km2 inside the flood as flooded: single cells and
    specks left dry by the outline would otherwise act as shores in the middle of the water."""
    if not max_km2 or not mask.any():
        return mask
    holes = ndimage.binary_fill_holes(mask) & ~mask
    lab, n = ndimage.label(holes)
    if not n:
        return mask
    sizes = ndimage.sum(holes, lab, index=np.arange(1, n + 1)) * cell_m ** 2 / 1e6
    return mask | np.isin(lab, np.flatnonzero(sizes < max_km2) + 1)


def flood_depth(elev, flood, water, mapped, smooth_px=7, edge_buffer_px=3):
    """FwDET-style depth. flood: observed flood cells; water: permanent water (sea, lakes);
    mapped: cells the outline covers (outside = unknown, not dry).
    edge_buffer_px: shore cells this close to the end of the mapped area, the water or the map
    edge are not used (the outline and its area of interest never line up to the cell, so a
    flood cut at the AOI edge would leave a thin false shore there).
    Returns dict with depth (NaN off the flood), level (water surface), shore (cells used)."""
    flood = flood & ~water
    dry = mapped & ~flood & ~water
    near_dry = ndimage.binary_dilation(dry, np.ones((3, 3), bool))
    outside = water | ~mapped
    outside[0, :] = outside[-1, :] = outside[:, 0] = outside[:, -1] = True
    near_other = ndimage.binary_dilation(outside, np.ones((3, 3), bool),
                                         iterations=max(1, int(edge_buffer_px)))
    shore = flood & near_dry & ~near_other
    out = {"depth": np.full(flood.shape, np.nan, "float32"),
           "level": np.full(flood.shape, np.nan, "float32"), "shore": shore,
           "flood": flood, "no_shore": flood.copy()}
    if not shore.any():                     # water but no real shore in the box: no depth
        return out
    # the waterline lies between the last wet cell (a little below the water) and the dry
    # land next to it (a little above): take the level halfway, so the shore is not read
    # systematically too low, as with the wet edge alone
    k3 = np.ones((3, 3))
    dry_sum = ndimage.convolve(np.where(dry, elev, 0.0), k3, mode="nearest")
    dry_n = ndimage.convolve(dry.astype("float64"), k3, mode="nearest")
    z_line = np.where(shore, (elev + dry_sum / np.maximum(dry_n, 1)) / 2, 0.0)
    # smooth the shore levels along the shore: mean of the shore cells in the window
    z = np.where(shore, z_line, 0.0)
    size = max(1, int(smooth_px))
    num = ndimage.uniform_filter(z, size, mode="nearest")
    den = ndimage.uniform_filter(shore.astype("float64"), size, mode="nearest")
    level_at_shore = np.where(shore, num / np.maximum(den, 1e-12), np.nan)
    # every flooded cell takes the level of its nearest shore cell
    idx = ndimage.distance_transform_edt(~shore, return_distances=False, return_indices=True)
    level = level_at_shore[tuple(idx)]
    # only flood patches that touch a real shore get a depth
    lab, n = ndimage.label(flood, np.ones((3, 3), bool))
    has_shore = np.zeros(n + 1, bool)
    has_shore[np.unique(lab[shore])] = True
    has_shore[0] = False
    ok = has_shore[lab]
    out["level"] = np.where(ok, level, np.nan).astype("float32")
    out["depth"] = np.where(ok, np.clip(level - elev, 0, None), np.nan).astype("float32")
    out["no_shore"] = flood & ~ok
    return out


# ---------- the map ----------

def event_result(cfg, ctx, ev, d, water):
    """Outline, mapped area and depth of one event, computed once per run and shared by the
    depth, compare and floor maps (cached in ctx['_events'])."""
    cache = ctx.setdefault("_events", {})
    eid = str(ev["id"])
    if eid in cache:
        return cache[eid]
    grid, elev = ctx["grid"], ctx["elev"]

    def own(fs):
        return [{**f, "origin": f.get("origin") or ev.get("origin") or {}} for f in fs]
    flood, frecs = read_mask(cfg, grid, own(ev["files"]))
    if ev.get("aoi"):
        mapped, arecs = read_mask(cfg, grid, own(ev["aoi"]))
    else:
        mapped, arecs = np.ones(grid.shape, bool), []
        print(f"      {eid}: no aoi given, so land outside the outline counts as dry")
    if ev.get("footprint"):                 # only land the satellite image covered
        fp, frec = read_mask(cfg, grid, own(ev["footprint"]))
        mapped &= fp
        arecs += [{**x, "role": "footprint"} for x in frec]
    if ev.get("exclude"):                   # e.g. areas marked "not analysed"
        ex, xrec = read_mask(cfg, grid, own(ev["exclude"]))
        mapped &= ~ex
        arecs += [{**x, "role": "exclude"} for x in xrec]
    flood = remove_small(flood & mapped, grid.cell_m, float(d["min_patch_km2"]))
    flood = fill_islands(flood, grid.cell_m, float(d["fill_islands_km2"])) & mapped
    r = flood_depth(elev, flood, water, mapped, int(d["smooth_px"]), int(d["edge_buffer_px"]))
    cache[eid] = {"id": eid, "label": ev.get("label") or eid, "flood": flood, "mapped": mapped,
                  "files": frecs, "aoi_files": arecs, "r": r}
    return cache[eid]


def make_depth(cfg, ctx, run_dir, refresh):
    from matplotlib.colors import BoundaryNorm
    from . import chart, web
    from . import series as S
    from .outputs import write_csv, write_geotiff
    from .render import render_poster

    area, grid, hill = ctx["area"], ctx["grid"], ctx["hill"]
    d = depth_config(cfg)
    hf = S.hand_fields(cfg, ctx)
    hand, water = hf["hand"], hf["sea"]
    cell_km2 = grid.cell_m ** 2 / 1e6
    edges = [float(v) for v in d["class_edges_m"]]
    from .colors import cmap_from             # "water" (light blue to deep navy), a colormap
    cmap = cmap_from(cfg, d["colormap"])      # name or a palette spec (crameri:oslo...)
    norm = BoundaryNorm(edges, cmap.N, extend="max")
    bounds = edges + [np.inf]
    mids = [(lo + hi) / 2 for lo, hi in zip(edges[:-1], edges[1:])] + [edges[-1] * 1.5]
    class_colors = [cmap(norm(m)) for m in mids]
    hedges = [float(v) for v in cfg["hand"]["class_edges_m"]] + [np.inf]
    tc = cfg["render"]["title_color"]
    aid = area["area_id"]
    outs, rec = [], {"events": [], "method": "FwDET (Cohen et al. 2018, 2019): shore levels "
                                              "from the DEM, smoothed, nearest-shore allocation",
                     "smooth_px": int(d["smooth_px"]), "min_patch_km2": float(d["min_patch_km2"]),
                     "fill_islands_km2": float(d["fill_islands_km2"]),
                     "edge_buffer_px": int(d["edge_buffer_px"]),
                     "class_edges_m": edges}

    kept = {}                                   # per event: flood and mapped, for compare
    for ev in d["events"]:
        eid = str(ev["id"])
        label = ev.get("label") or eid
        e = event_result(cfg, ctx, ev, d, water)
        mapped, frecs, arecs, r = e["mapped"], e["files"], e["aoi_files"], e["r"]
        dep = r["depth"]
        fl = np.isfinite(dep)
        km2 = float(fl.sum()) * cell_km2
        print(f"      {eid}: {km2:,.1f} km² with a depth; {int(r['shore'].sum()):,} shore cells"
              + (f"; {r['no_shore'].sum() * cell_km2:,.1f} km² with no shore (no depth)"
                 if r["no_shore"].any() else ""))
        counts = [int(((dep >= lo) & (dep < hi)).sum()) for lo, hi in zip(bounds[:-1], bounds[1:])]
        total = max(sum(counts), 1)
        shares = [100 * c / total for c in counts]
        p = np.nanpercentile(dep[fl], [50, 90, 99]) if fl.any() else [np.nan] * 3
        # observed water against HAND: of the land at each height above a river, how much flooded
        land = mapped & ~water & np.isfinite(hand)
        hrows, low_share = [], np.nan
        for lo, hi in zip(hedges[:-1], hedges[1:]):
            cls = land & (hand >= lo) & (hand < hi)
            wet = cls & r["flood"]
            hrows.append([f"{lo:g}", "" if np.isinf(hi) else f"{hi:g}",
                          f"{cls.sum() * cell_km2:.3f}", f"{wet.sum() * cell_km2:.3f}",
                          f"{100 * wet.sum() / max(cls.sum(), 1):.2f}"])
        wet_all = r["flood"] & land
        if wet_all.any():
            low_share = 100 * float((wet_all & (hand < 2)).sum()) / float(wet_all.sum())

        title = area["title"]
        subtitle = f"{area['subtitle']} · Water depth, {label}"
        parts = [S._hand_note(area).strip(), d["credit"].strip(), _outline_credit(frecs)]
        if ctx.get("rivers"):
            parts.append(S._credit(cfg, "rivers"))
        parts.append(f"Relief: {S._credit(cfg, 'dem')}")
        credits = S._with_locator_credit(" ".join(x.strip() for x in parts if x), ctx)
        heading = (f"{km2:,.0f} km² under water"
                   + (f" · {low_share:.0f}% of it less than 2 m above a river"
                      if np.isfinite(low_share) else ""))
        texts = {"title": title, "subtitle": subtitle, "scale_label": "Water depth (m)",
                 "fmt": "{:g}", "extend": "max", "ticks": edges, "credits": credits}
        shown = np.where(water, np.nan, dep)
        unknown = ~mapped & ~water
        dry_land = mapped & ~water & ~np.isfinite(dep)
        masks = [(dry_land, d["dry_color"]), (unknown, d["unmapped_color"]),
                 (water, cfg["render"]["sea_color"])]
        if unknown.any():
            credits = "Grey: outside the area the outline covers. " + credits
            texts["credits"] = credits          # the poster text was set before this line
        base = f"depth_{aid}_{eid}"
        outs += render_poster(grid, shown, cmap, norm, hill, texts, cfg["render"],
                              run_dir / base, places=S._places_xy(grid, ctx["places"]),
                              lines=S._lines(ctx, cfg), mask_color=masks,
                              locator=S._loc(ctx),
                              chart=lambda ax: chart.classes(
                                  ax, edges, shares, class_colors, tc,
                                  title="Flooded land by water depth",
                                  ylabel="Share of flooded land (%)") + f" · {heading}")
        outs.append(write_geotiff(run_dir / f"{base}.tif", grid, [
            ("depth_m", dep), ("water_level_m", r["level"]),
            ("flood_observed", r["flood"].astype("float32")),
            ("shore", r["shore"].astype("float32")), ("mapped", mapped.astype("float32")),
            ("hand_m", hand)]))
        rows = [[f"{lo:g}", "" if np.isinf(hi) else f"{hi:g}", f"{c * cell_km2:.3f}", f"{sh:.2f}"]
                for (lo, hi), c, sh in zip(zip(bounds[:-1], bounds[1:]), counts, shares)]
        outs.append(write_csv(run_dir / f"{base}_classes.csv",
                              ["depth_min_m", "depth_max_m", "area_km2", "share_of_flooded_pct"],
                              rows))
        outs.append(write_csv(run_dir / f"{base}_by_hand.csv",
                              ["hand_min_m", "hand_max_m", "land_km2", "flooded_km2",
                               "flooded_share_pct"], hrows))
        web.add_layer(ctx, cfg, S._valley_view(ctx, cfg), {
            "id": f"depth_{eid.lower()}", "label": f"Water depth, {label}", "subtitle": subtitle,
            "data": shown, "cmap": cmap, "norm": norm, "mask_color": masks,
            "legend": {"label": "Water depth (m)", "fmt": "{:g}", "extend": "max", "ticks": edges},
            "reads": [{"tpl": "about {v} m of water", "data": dep, "dec": 1},
                      {"tpl": "{v} m above the nearest river", "data": hand, "dec": 1}],
            "summary": f"{heading}; half of it under {p[0]:.1f} m of water or less, "
                       f"9 in 10 under {p[1]:.1f} m or less." if fl.any() else heading,
            "credits": credits,
            "chart": {"type": "bars", "title": "Flooded land by water depth",
                      "ylabel": "Share of flooded land (%)",
                      "labels": [f"{edges[i]:g}–{edges[i + 1]:g}" for i in range(len(edges) - 1)]
                      + [f">{edges[-1]:g}"], "values": shares, "colors": class_colors,
                      "value_fmt": "{v}%"}})
        kept[eid] = {"flood": r["flood"], "mapped": mapped, "label": label, "files": frecs}
        rec["events"].append({
            "id": eid, "label": label, "date": str(ev.get("date") or ""),
            "flooded_km2": round(float(r["flood"].sum()) * cell_km2, 2),
            "with_depth_km2": round(km2, 2),
            "no_shore_km2": round(float(r.get("no_shore", np.zeros(1)).sum()) * cell_km2, 2),
            "unknown_km2": round(float(unknown.sum()) * cell_km2, 2),
            "shore_cells": int(r["shore"].sum()),
            "depth_median_m": round(float(p[0]), 2), "depth_p90_m": round(float(p[1]), 2),
            "depth_p99_m": round(float(p[2]), 2),
            "flooded_share_below_2m_hand_pct": None if not np.isfinite(low_share)
            else round(low_share, 2),
            "outline_files": frecs, "aoi_files": arecs})
    if d.get("compare"):
        o, crec = make_compare(cfg, ctx, run_dir, d, kept, water)
        outs += o
        rec["compare"] = crec
    return outs, rec


# ---------- two events compared ----------

def compare_classes(first, second, first_mapped, second_mapped, water):
    """Where both outlines were mapped: water after the first event only, after both, after
    the second only, or dry both times. Outside either mapped area: not compared."""
    both_mapped = first_mapped & second_mapped & ~water
    return {"first_only": both_mapped & first & ~second,
            "both": both_mapped & first & second,
            "second_only": both_mapped & ~first & second,
            "dry": both_mapped & ~first & ~second,
            "not_compared": ~both_mapped & ~water}


def make_compare(cfg, ctx, run_dir, d, kept, water):
    from matplotlib.colors import to_rgba
    from . import chart, web
    from . import series as S
    from .outputs import write_csv, write_geotiff
    from .render import render_poster

    area, grid, hill = ctx["area"], ctx["grid"], ctx["hill"]
    a_id, b_id = (str(x) for x in d["compare"])
    a, b = kept[a_id], kept[b_id]
    cls = compare_classes(a["flood"], b["flood"], a["mapped"], b["mapped"], water)
    cell_km2 = grid.cell_m ** 2 / 1e6
    cc = {**DEFAULTS["compare_colors"], **(d.get("compare_colors") or {})}
    # labels as the config writes them ("after Eta", "during Sara"): used whole, never cut
    lab_a, lab_b = a["label"], b["label"]
    names = {"first_only": f"Water only {lab_a}", "both": "Water both times",
             "second_only": f"Water only {lab_b}"}
    km2 = {k: float(v.sum()) * cell_km2 for k, v in cls.items()}
    print(f"      {a_id} and {b_id}: " + ", ".join(f"{names[k].lower()} {km2[k]:,.1f} km²"
                                                  for k in names))
    small = max(km2["first_only"], km2["both"], km2["second_only"]) < 10
    kfmt = "{:,.1f}" if small else "{:,.0f}"
    rgba = np.zeros(grid.shape + (4,), "float32")
    for k, col in (("dry", d["dry_color"]), ("not_compared", d["unmapped_color"])):
        rgba[cls[k]] = to_rgba(col)
    rgba[water] = to_rgba(cfg["render"]["sea_color"])
    for k in ("first_only", "second_only", "both"):
        rgba[cls[k]] = to_rgba(cc[k])
    wet_a = km2["first_only"] + km2["both"]
    stayed = 100 * km2["both"] / wet_a if wet_a else float("nan")
    heading = (f"{kfmt.format(km2['both'])} km² under water both times"
               + (f" · {stayed:.0f}% of the water {lab_a} was there again {lab_b}"
                  if np.isfinite(stayed) else ""))
    key = [(cc["first_only"], names["first_only"]), (cc["both"], names["both"]),
           (cc["second_only"], names["second_only"]), (d["dry_color"], "Dry both times"),
           (d["unmapped_color"], "Not mapped both times")]
    parts = [S._hand_note(area).strip(),
             f"Water {lab_a} and {lab_b}, compared only where both outlines were "
             "mapped; each outline shows one moment.",
             _outline_credit(a["files"] + b["files"])]
    if ctx.get("rivers"):
        parts.append(S._credit(cfg, "rivers"))
    parts.append(f"Relief: {S._credit(cfg, 'dem')}")
    credits = S._with_locator_credit(" ".join(x for x in parts if x), ctx)
    texts = {"title": area["title"],
             "subtitle": f"{area['subtitle']} · Water {lab_a} and {lab_b}",
             "scale_label": "", "credits": credits}
    rcfg = {**cfg["render"], "interpolation": "nearest"}      # classes, not a smooth surface
    labels = [f"Only {lab_a}", "Both times", f"Only {lab_b}"]
    vals = [km2["first_only"], km2["both"], km2["second_only"]]
    cols = [cc["first_only"], cc["both"], cc["second_only"]]
    base = f"compare_{area['area_id']}_{a_id}_{b_id}"
    tc = cfg["render"]["title_color"]

    def draw(ax):
        chart.bars(ax, labels, vals, cols, tc, "Area (km²)", fmt=kfmt)
        return f"Water after each storm · {heading}"
    outs = render_poster(grid, rgba, None, None, hill, texts, rcfg, run_dir / base,
                         places=S._places_xy(grid, ctx["places"]), lines=S._lines(ctx, cfg),
                         key=key, locator=S._loc(ctx), chart=draw)
    code = np.full(grid.shape, np.nan, "float32")      # 1 first only, 2 both, 3 second only, 0 dry
    for v, k in ((0, "dry"), (1, "first_only"), (2, "both"), (3, "second_only")):
        code[cls[k]] = v
    outs.append(write_geotiff(run_dir / f"{base}.tif", grid, [
        ("class_0dry_1first_2both_3second", code)]))
    outs.append(write_csv(run_dir / f"{base}.csv", ["class", "event_ids", "area_km2"], [
        ["first_only", a_id, f"{km2['first_only']:.3f}"],
        ["both", f"{a_id};{b_id}", f"{km2['both']:.3f}"],
        ["second_only", b_id, f"{km2['second_only']:.3f}"],
        ["dry", "", f"{km2['dry']:.3f}"],
        ["not_compared", "", f"{km2['not_compared']:.3f}"]]))
    web.add_layer(ctx, cfg, S._valley_view(ctx, cfg), {
        "id": f"compare_{a_id.lower()}_{b_id.lower()}",
        "label": f"Water {lab_a} and {lab_b}", "subtitle": texts["subtitle"], "rgba": rgba,
        "key": [[c, t] for c, t in key], "summary": heading + ".", "credits": credits,
        "chart": {"type": "bars", "title": "Water after each storm", "ylabel": "Area (km²)",
                  "labels": labels, "values": [round(v, 1 if small else 0) for v in vals],
                  "colors": cols, "value_fmt": "{v} km²"}})
    return outs, {"first": a_id, "second": b_id,
                  **{f"{k}_km2": round(v, 2) for k, v in km2.items()},
                  "share_of_first_again_after_second_pct":
                      None if not np.isfinite(stayed) else round(stayed, 2)}


def _outline_credit(frecs):
    seen = []
    for f in frecs:
        og = f.get("origin") or {}
        c = (og.get("credit") or f"Flood outline: {og.get('name', f['file'])}").strip().rstrip(".")
        if c not in seen:
            seen.append(c)
    return ". ".join(seen) + "." if seen else ""
