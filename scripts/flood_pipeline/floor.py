"""Above the water: how high to build the floor, from the floods already seen.

For every 30 m cell:
  observed = the deepest water estimated there across the storms of depth.events (the depth
             map's FwDET estimate) plus a freeboard, the "just in case" height that covers DEM
             error, waves and a storm a little bigger than these;
  low land = a minimum from the height above the nearest river (HAND), for land the outlines
             did not see under water (radar misses water between buildings and under trees,
             and an outline covers only its own area and moment);
  raise    = the larger of the two (0 = these storms give no reason to raise the floor).

It is guidance from these storms, not a building code: a larger storm can come, and the depths
are an estimate (probably too shallow in towns). The interactive page lets people change the
freeboard and the low-land rule and see the map change.
"""

import numpy as np

DEFAULTS = {
    "freeboard_m": 0.5,
    "hand_rule": [[1.0, 1.0], [2.0, 0.5]],   # [HAND below (m), raise at least (m)]
    "class_edges_m": [0, 0.5, 1, 2],         # 0 = no raise; then up to 0.5, 0.5-1, 1-2, over 2
    # no raise, up to 0.5 m, 0.5-1 m, 1-2 m, over 2 m ("think twice about building here")
    "colors": ["#efe9d8", "#bfe3d6", "#5fb3b0", "#2a7f9e", "#2a1f5e"],
    "events": None,                          # None = every event of depth.events
    "label": "Above the water: how high to build the floor",
    "note": "Guidance from these storms, not a building code: a larger storm can come, and the "
            "depths are an estimate (probably too shallow in towns).",
    "credit": "Floor height: deepest water estimated across the storms plus a freeboard, or a "
              "minimum from the height above the nearest river where no water was seen.",
    "interactive": {"make": True, "max_px": 900, "freeboard_range_m": [0, 1.5], "step_m": 0.1},
}


def floor_config(cfg):
    """The floor settings; colours resolved to one per class (a list, or a palette spec)."""
    f = {**DEFAULTS, **(cfg.get("floor") or {})}
    if not isinstance(f["colors"], (list, tuple)):
        from .colors import colors_from
        n = len(f["class_edges_m"]) + 1
        f["colors_spec"] = f["colors"]
        raise_cols, f["colors_citation"] = colors_from(cfg, f["colors"], n - 1)
        dry = (cfg.get("render") or {}).get("dry_color", "#efe9d8")
        f["colors"] = [dry] + raise_cols          # the palette for the classes to raise;
        #                                           "no raise" is the theme's dry land
    f["interactive"] = {**DEFAULTS["interactive"], **((cfg.get("floor") or {}).get("interactive")
                                                     or {})}
    return f


def check_floor(cfg):
    f = floor_config(cfg)
    if float(f["freeboard_m"]) < 0:
        raise ValueError("floor.freeboard_m must be 0 or more")
    for rule in f["hand_rule"] or []:
        if len(rule) != 2 or float(rule[0]) <= 0 or float(rule[1]) < 0:
            raise ValueError("floor.hand_rule: pairs [HAND below (m), raise at least (m)], "
                             "e.g. [[1, 1.0], [2, 0.5]]")
    edges = [float(v) for v in f["class_edges_m"]]
    if edges != sorted(edges) or edges[0] != 0 or len(edges) < 2:
        raise ValueError("floor.class_edges_m must start at 0 and increase, e.g. [0, 0.5, 1, 2]")
    if isinstance(f["colors"], (list, tuple)) and len(f["colors"]) != len(edges) + 1:
        raise ValueError(f"floor.colors: give {len(edges) + 1} colours (no raise, then one per "
                         "class, then the top class), or a palette such as crameri:davos")
    ids = [str(e.get("id")) for e in (cfg.get("depth") or {}).get("events") or []]
    if not ids:
        raise ValueError("the floor map needs depth.events (the flood outlines)")
    bad = [e for e in (f["events"] or []) if str(e) not in ids]
    if bad:
        raise ValueError(f"floor.events: {bad} not in depth.events {ids}")
    lo, hi = (float(v) for v in f["interactive"]["freeboard_range_m"])
    if not 0 <= lo < hi:
        raise ValueError("floor.interactive.freeboard_range_m: [low, high], e.g. [0, 1.5]")


def hand_minimum(hand, rule):
    """Raise at least this much where HAND is below each threshold (the largest that applies)."""
    out = np.zeros(hand.shape, "float32")
    h = np.where(np.isfinite(hand), hand, np.inf)
    for below, raise_m in rule or []:
        out = np.where(h < float(below), np.maximum(out, float(raise_m)), out)
    return out


def recommend(maxdep, hand, freeboard, rule, use_hand=True):
    """(raise_m, source): source 1 = from observed water, 2 = from low land (HAND), 0 = none.
    NaN where neither the outlines nor HAND say anything."""
    obs = np.where(np.isfinite(maxdep), maxdep + freeboard, -np.inf)
    low = hand_minimum(hand, rule) if use_hand else np.zeros(hand.shape, "float32")
    low = np.where(np.isfinite(hand), low, -np.inf)
    rec = np.maximum(obs, low)
    known = np.isfinite(maxdep) | np.isfinite(hand)
    source = np.where(obs >= low, 1, 2).astype("float32")
    source[np.isfinite(rec) & (rec <= 0)] = 0
    rec = np.where(known, np.maximum(rec, 0), np.nan).astype("float32")
    source[~known] = np.nan
    return rec, source


def _fmt(v):
    return f"{v:g}"


def class_labels(edges):
    """['No raise', 'Up to 0.5 m', '0.5–1 m', '1–2 m', 'Over 2 m'] for [0, 0.5, 1, 2]."""
    out = ["No raise"]
    for lo, hi in zip(edges[:-1], edges[1:]):
        out.append(f"Up to {_fmt(hi)} m" if lo == 0 else f"{_fmt(lo)}–{_fmt(hi)} m")
    out.append(f"Over {_fmt(edges[-1])} m")
    return out


def classify(rec, edges):
    """0 = no raise, 1.. = classes by edges, len(edges) = over the last; -1 = unknown."""
    c = np.full(rec.shape, -1, "int16")
    ok = np.isfinite(rec)
    c[ok & (rec <= 0)] = 0
    for i, (lo, hi) in enumerate(zip(edges[:-1], edges[1:]), start=1):
        c[ok & (rec > lo) & (rec <= hi)] = i
    c[ok & (rec > edges[-1])] = len(edges)
    return c


def make_floor(cfg, ctx, run_dir, refresh):
    from . import chart, web
    from . import depth as D
    from . import series as S
    from .outputs import write_csv, write_geotiff
    from .render import render_poster

    area, grid, hill = ctx["area"], ctx["grid"], ctx["hill"]
    f, d = floor_config(cfg), D.depth_config(cfg)
    hf = S.hand_fields(cfg, ctx)
    hand, water = hf["hand"], hf["sea"]
    events = [e for e in d["events"] if not f["events"] or str(e["id"]) in map(str, f["events"])]
    res = [D.event_result(cfg, ctx, ev, d, water) for ev in events]
    stack = np.stack([r["r"]["depth"] for r in res])
    has = np.isfinite(stack).any(axis=0)
    maxdep = np.where(has, np.nanmax(np.where(np.isfinite(stack), stack, -np.inf), axis=0), np.nan)
    which = np.where(has, np.argmax(np.where(np.isfinite(stack), stack, -np.inf), axis=0), -1)
    fb = float(f["freeboard_m"])
    rec, source = recommend(maxdep, hand, fb, f["hand_rule"])
    rec[water] = np.nan
    source[water] = np.nan
    edges = [float(v) for v in f["class_edges_m"]]
    labels = class_labels(edges)
    cls = classify(rec, edges)
    cell_km2 = grid.cell_m ** 2 / 1e6
    km2 = [float((cls == i).sum()) * cell_km2 for i in range(len(labels))]
    seen = [str(r["label"]) for r in res]
    print(f"      floor: freeboard {fb:g} m over {', '.join(r['id'] for r in res)}; "
          + ", ".join(f"{lab.lower()} {k:,.1f} km²" for lab, k in zip(labels, km2)))

    # poster: one colour per class, read on a scale like the other maps
    from matplotlib.colors import BoundaryNorm, ListedColormap
    cmap = ListedColormap(f["colors"])
    cmap._citation = f.get("colors_citation", "")
    bnorm_edges = [-0.5] + [e if e > 0 else 0.001 for e in edges] + [edges[-1] * 10]
    norm = BoundaryNorm(bnorm_edges, cmap.N)
    heading = (f"{sum(km2[1:]):,.1f} km² where these storms say raise the floor, "
               f"{km2[0]:,.1f} km² no raise · freeboard {fb:g} m")
    parts = [S._hand_note(area).strip(), f["note"], f["credit"],
             f"Storms: {', '.join(seen)}.", D._outline_credit([x for r in res for x in r["files"]])]
    if ctx.get("rivers"):
        parts.append(S._credit(cfg, "rivers"))
    parts.append(f"Relief: {S._credit(cfg, 'dem')}")
    credits = S._with_locator_credit(" ".join(x for x in parts if x), ctx)
    texts = {"title": area["title"], "subtitle": f"{area['subtitle']} · {f['label']}",
             "scale_label": "Raise the floor (m)", "fmt": "{:g}", "extend": "neither",
             "ticks": [0] + edges[1:], "credits": credits}
    # classes are closed on the right ("up to 1 m" includes 1 m), as in classify(); the colour
    # scale's bins are closed on the left, so values are nudged just under their class top
    shown = np.where(np.isfinite(rec), np.where(rec <= 0, -0.25, rec - 1e-4), np.nan)
    tc = cfg["render"]["title_color"]
    cols = list(f["colors"])

    def draw(ax):                        # the classes that need raising ("no raise" is in the
        vals = km2[1:]                   # heading, it would flatten the bars)
        chart.bars(ax, labels[1:], vals, cols[1:], tc, "Area (km²)",
                   fmt="{:,.1f}" if max(vals) < 10 else "{:,.0f}", total=sum(km2))
        return heading
    base = f"floor_{area['area_id']}"
    outs = render_poster(grid, shown, cmap, norm, hill, texts, cfg["render"], run_dir / base,
                         places=S._places_xy(grid, ctx["places"]), lines=S._lines(ctx, cfg),
                         mask_color=(water, cfg["render"]["sea_color"]), locator=S._loc(ctx),
                         chart=draw)
    outs.append(write_geotiff(run_dir / f"{base}.tif", grid, [
        ("raise_m", rec), ("max_observed_depth_m", maxdep),
        ("deepest_event_1based", np.where(which >= 0, which + 1, np.nan).astype("float32")),
        ("source_0none_1water_2lowland", source), ("hand_m", hand)]))
    rows = []
    for i, lab in enumerate(labels):
        m = cls == i
        rows.append([lab, f"{km2[i]:.3f}",
                     f"{float((m & (source == 1)).sum()) * cell_km2:.3f}",
                     f"{float((m & (source == 2)).sum()) * cell_km2:.3f}"])
    outs.append(write_csv(run_dir / f"{base}_classes.csv",
                          ["class", "area_km2", "from_observed_water_km2", "from_low_land_km2"],
                          rows))
    # viewer layer (fixed freeboard; the interactive page lets people change it)
    names = [r["label"] for r in res]
    web.add_layer(ctx, cfg, S._valley_view(ctx, cfg), {
        "id": "floor", "label": "How high to build", "subtitle": texts["subtitle"],
        "data": shown, "cmap": cmap, "norm": norm,
        "mask_color": (water, cfg["render"]["sea_color"]),
        "legend": {"label": "Raise the floor (m)", "fmt": "{:g}", "extend": "neither",
                   "ticks": [0] + edges[1:]},
        "reads": [{"tpl": "raise the floor about {v} m", "data": rec, "dec": 1},
                  {"tpl": "deepest water seen about {v} m", "data": maxdep, "dec": 1},
                  {"tpl": "{v} m above the nearest river", "data": hand, "dec": 1}],
        "summary": heading + ". " + f["note"], "credits": credits,
        "chart": {"type": "bars", "title": "Area by how high to build", "ylabel": "Area (km²)",
                  "labels": labels[1:], "values": [round(k, 1) for k in km2[1:]],
                  "colors": cols[1:], "value_fmt": "{v} km²"}})
    bsum = None
    if cfg.get("buildings"):            # how many buildings, and which places we know of
        from .buildings import make_buildings
        from .buildings_poster import make_buildings_poster
        bouts, brec, bsum, bcred = make_buildings(cfg, ctx, run_dir, f, rec, maxdep, which,
                                                  res, hand, labels, classify)
        outs += bouts
        base_cred = " ".join(x for x in [bcred] + parts if x)
        outs += make_buildings_poster(cfg, ctx, run_dir, f, labels, base_cred, bsum, water,
                                      classify)
    if f["interactive"]["make"]:
        from .floor_web import build_page
        page = build_page(cfg, ctx, run_dir, f, maxdep, which, names, hand, water, labels,
                          credits)
        outs.append(page)
        print(f"      interactive: {page.rsplit('/', 1)[-1]}")
    rec_out = {"freeboard_m": fb, "hand_rule": f["hand_rule"], "class_edges_m": edges,
               "events": [r["id"] for r in res],
               "classes_km2": {lab: round(k, 2) for lab, k in zip(labels, km2)},
               "from_observed_water_km2": round(float((source == 1).sum()) * cell_km2, 2),
               "from_low_land_km2": round(float((source == 2).sum()) * cell_km2, 2),
               "method": "max FwDET depth across events + freeboard, or HAND minimum; larger"}
    if bsum is not None:
        rec_out["buildings"] = brec
    return outs, rec_out
