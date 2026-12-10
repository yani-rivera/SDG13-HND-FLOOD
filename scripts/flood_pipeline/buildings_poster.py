"""Poster: how often the water came, and how high to build, as 3D hexagons over the relief.

Each hexagon gathers the buildings counted (estimate) inside it. Its HEIGHT is a ratio, so a
city of thousands of homes and a village of forty compare fairly (poster.height):
  chance     = storms that left its buildings under water / storms whose outline covered them,
               summed over its buildings (default): "how often the water came here"
  mean_raise = the raise every building needs, summed, / all its buildings (m per building)
  share      = buildings that need a higher floor / all its buildings
  count      = buildings that need a higher floor (not a ratio: big towns stand tallest)
Its COLOUR is the raise of the deepest quarter of its buildings (the 75th percentile, poster.
colour_quantile), on the floor map's scale, so a few deep homes do not vanish behind many
shallow ones. Hexagons with fewer than poster.min_buildings buildings are left out (a ratio of
three buildings says little). Prisms are seen from the south, drawn back to front.
The chance is from the storms in depth.events only (outlines of one storm count once, see
depth.events[].storm): a record of what happened, not a probability of what will.
"""

import numpy as np

SQ3 = np.sqrt(3.0)

DEFAULTS = {
    "make": True,
    "hex_km": None,           # None = about 45 hexagons across the map
    "max_height_frac": 0.16,  # the tallest prism, as a share of the map height
    "height": "chance",       # chance, mean_raise, share or count (see above)
    "colour_quantile": 0.75,  # colour = raise of the deepest quarter of the buildings
    "min_buildings": 10,      # hexagons with fewer buildings (with a value) are left out
    "label_reported": 15,     # name the reported places to raise when there are this many or
}                             # fewer (more would crowd the map; all are in the CSV)


def poster_config(cfg):
    return {**DEFAULTS, **((cfg.get("buildings") or {}).get("poster") or {})}


def hex_bin(x, y, size):
    """Flat-top hexagons of circumradius size: (q, r) axial index of each point."""
    q = (2.0 / 3.0 * x) / size
    r = (-1.0 / 3.0 * x + SQ3 / 3.0 * y) / size
    cx, cz = q, r
    cy = -cx - cz
    rx, ry, rz = np.round(cx), np.round(cy), np.round(cz)
    dx, dy, dz = np.abs(rx - cx), np.abs(ry - cy), np.abs(rz - cz)
    fix_x = (dx > dy) & (dx > dz)
    fix_y = ~fix_x & (dy > dz)
    rx = np.where(fix_x, -ry - rz, rx)
    ry = np.where(fix_y, -rx - rz, ry)
    rz = np.where(~fix_x & ~fix_y, -rx - ry, rz)
    return rx.astype(int), rz.astype(int)


def hex_center(q, r, size):
    return size * 1.5 * q, size * SQ3 * (r + q / 2.0)


def hex_corners(cx, cy, size):
    a = np.deg2rad(np.arange(0, 360, 60))
    return np.column_stack([cx + size * np.cos(a), cy + size * np.sin(a)])


def _shade(color, k):
    from matplotlib.colors import to_rgb
    return tuple(float(c) * k for c in to_rgb(color))


def draw_prisms(ax, hexes, size, colors, edge):
    """hexes: [(cx, cy, height_map_units, class_index)]; drawn back (north) to front."""
    from matplotlib.patches import Polygon
    z = 4.0
    for cx, cy, h, c in sorted(hexes, key=lambda t: -t[1]):
        corners = hex_corners(cx, cy, size)
        top = corners + [0, h]
        col = colors[c]
        # side faces whose outward normal looks south (towards the viewer)
        for i in range(6):
            a, b = corners[i], corners[(i + 1) % 6]
            mid_angle = np.deg2rad(30 + 60 * i)
            if np.sin(mid_angle) >= 0:            # faces north: hidden
                continue
            k = 0.62 if np.cos(mid_angle) < 0 else 0.78
            quad = np.array([a, b, b + [0, h], a + [0, h]])
            ax.add_patch(Polygon(quad, closed=True, facecolor=_shade(col, k), edgecolor=edge,
                                 linewidth=0.25, zorder=z, clip_on=True))
        ax.add_patch(Polygon(top, closed=True, facecolor=col, edgecolor=edge, linewidth=0.3,
                             zorder=z, clip_on=True))
        z += 1e-5


def _contrast_ring(ground, light_text):
    """Dark ring on a light map, light ring on a dark map."""
    from matplotlib.colors import to_rgb
    r, g, b = to_rgb(ground)
    return "#1d2630" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 else light_text


def draw_reported(ax, rep, colors, tc, bg, max_labels, ring="#1d2630"):
    """Reported places that need a higher floor, in their class colour, named if few: a filled
    dot if a storm put them under water, a hollow ring if the raise comes only from the
    low-land rule (no water seen there)."""
    from matplotlib import patheffects
    if not rep:
        return 0
    need = np.where(rep["cls"] > 0)[0]
    halo = [patheffects.withStroke(linewidth=2.4, foreground=bg)]
    l, r = ax.get_xlim()
    for i in need:
        x, y = rep["x"][i], rep["y"][i]
        wet = rep.get("wet") is not None and rep["wet"][i] > 0
        ax.plot(x, y, marker="o", ms=7 if wet else 6,
                mfc=colors[rep["cls"][i]] if wet else "none",
                mec=ring if wet else colors[rep["cls"][i]], mew=1.6 if wet else 2.2,
                zorder=6, clip_on=True)
        if len(need) <= max_labels and rep["places"][i]["name"]:
            ax.text(x + (r - l) * 0.008, y, rep["places"][i]["name"], color=tc, fontsize=7,
                    ha="left", va="center", zorder=6, path_effects=halo, clip_on=True)
    return len(need)


def make_buildings_poster(cfg, ctx, run_dir, f, labels, credits_base, summary, water,
                          classify):
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from . import chart
    from . import series as S
    from .render import render_poster
    pc = poster_config(cfg)
    est = ctx.get("_buildings_estimate")
    if not pc["make"] or est is None:
        return []
    area, grid, hill = ctx["area"], ctx["grid"], ctx["hill"]
    left, right, bottom, top = grid.extent
    size = (float(pc["hex_km"]) * 1000 / 2 if pc["hex_km"]
            else (right - left) / 45 / 1.5)
    x, y, inside = est["x"], est["y"], est["inside"]
    r_m = est["raise_m"]
    wet, seen = est["wet"].astype(float), est["seen"].astype(float)
    metric = str(pc["height"])
    edges = [float(v) for v in f["class_edges_m"]]
    ok = inside & np.isfinite(r_m)
    if metric == "chance":
        ok &= seen > 0                   # only buildings some storm's outline covered
    hexes, tallest = [], 0.0
    if ok.any():
        q, r = hex_bin(x[ok] - left, y[ok] - bottom, size)
        uk, inv, cnt = np.unique(np.column_stack([q, r]), axis=0, return_inverse=True,
                                 return_counts=True)
        inv = np.asarray(inv).ravel()
        rv, wv, sv = r_m[ok], wet[ok], seen[ok]
        need = (rv > 0).astype(float)
        if metric == "chance":
            val = np.bincount(inv, wv) / np.maximum(np.bincount(inv, sv), 1)
        elif metric == "mean_raise":
            val = np.bincount(inv, rv) / cnt
        elif metric == "share":
            val = np.bincount(inv, need) / cnt
        else:
            val = np.bincount(inv, need)
        flat = metric == "chance"        # mapped and dry: a flat plate ("we looked, no water")
        keep = (cnt >= int(pc["min_buildings"])) & ((val > 0) | flat)
        tallest = float(val[keep].max()) if keep.any() else 0.0
        max_h = (top - bottom) * float(pc["max_height_frac"])
        order = np.argsort(inv, kind="stable")
        groups = np.split(rv[order], np.cumsum(cnt)[:-1])
        qt = float(pc["colour_quantile"])
        plate = (top - bottom) * 0.002
        for j in np.where(keep)[0]:
            g = groups[j][groups[j] > 0]         # colour: the buildings that need raising
            c = int(classify(np.array([float(np.quantile(g, qt))]), edges)[0]) if g.size else 0
            cx, cy = hex_center(uk[j][0], uk[j][1], size)
            h = max_h * val[j] / tallest if tallest > 0 else 0.0
            hexes.append((cx + left, cy + bottom, max(h, plate), c))
    colors = list(f["colors"])
    tc, bg = cfg["render"]["title_color"], cfg["render"]["background"]
    edge = cfg["render"].get("edge_color", bg)
    ring = _contrast_ring(cfg["render"].get("map_base", "#ffffff"), tc)

    cmap = ListedColormap(colors)
    cmap._citation = f.get("colors_citation", "")
    norm = BoundaryNorm([-0.5] + [e if e > 0 else 0.001 for e in edges] + [edges[-1] * 10],
                        cmap.N)
    e = summary.get("estimate", {})
    rp = summary.get("reported")
    heading = (f"{e.get('raise', 0):,} of {e.get('total', 0):,} buildings (estimate) in the box, "
               f"{chart.pct(e.get('raise', 0), e.get('total', 0))}, where these storms say "
               f"raise the floor")
    if rp:
        cats = ", ".join(f"{c['raise']} of {c['total']} {cat}" for cat, c in
                         sorted(rp["by_category"].items(), key=lambda t: -t[1]["raise"])
                         if c["raise"])
        heading += (f" · {rp['raise']} of {rp['total']} reported places "
                    f"({chart.pct(rp['raise'], rp['total'])})"
                    + (f": {cats}" if cats else ""))
    rep = ctx.get("_buildings_reported")
    storms = ", ".join(est.get("storms") or [])
    what = {"chance": f"how often the water came: storms that left its buildings under water "
                      f"of the storms whose outline covered them ({storms}; tallest "
                      f"{100 * tallest:.0f}%)",
            "mean_raise": f"the average raise per building (tallest {tallest:.2f} m)",
            "share": f"the share of its buildings that need a higher floor (tallest "
                     f"{100 * tallest:.0f}%)",
            "count": f"the number of buildings that need a higher floor (tallest "
                     f"{tallest:,.0f})"}.get(metric, metric)
    hex_note = (f"Each hexagon is about {2 * size / 1000:.1f} km across, with at least "
                f"{int(pc['min_buildings'])} buildings; its height is {what}, and its colour the "
                f"raise of the deepest quarter of its buildings that need one"
                + (" (flat: mapped by the outlines, no water seen)" if metric == "chance" else "")
                + ". A record of these storms, not "
                "a probability."
                + (" Dots: reported places (OpenStreetMap) that need a higher floor, in the "
                   "colour of their raise: filled if a storm put them under water, a ring if "
                   "the raise comes only from the height above the nearest river; the full list "
                   "is in the CSV." if rep else ""))
    credits = S._with_locator_credit(f"{hex_note} {credits_base}", ctx)
    texts = {"title": area["title"],
             "subtitle": f"{area['subtitle']} · Homes above the water: buildings to raise",
             "scale_label": "Raise the floor (m)", "fmt": "{:g}", "extend": "neither",
             "ticks": [0] + edges[1:], "credits": credits}
    vals = [e.get("classes", {}).get(lab, 0) for lab in labels[1:]]

    areas = summary.get("by_area")
    show_areas = bool(areas) and pc.get("chart", "areas") == "areas"

    def draw(ax):
        if show_areas:                  # municipalities set the building rules: one bar each
            from .buildings_areas import areas_config, draw_bars
            draw_bars(ax, areas, areas_config(cfg)["top"], colors[2], tc)
            return heading + " · by municipality: share of its buildings that need a higher floor"
        else:
            chart.bars(ax, labels[1:], vals, colors[1:], tc, "Buildings (estimate)",
                       fmt="{:,.0f}", total=e.get("total", 0))
        return heading
    base = f"buildings_{area['area_id']}"
    rcfg = cfg["render"]
    if show_areas:                      # room for one bar per area
        from .buildings_areas import areas_config
        n = min(len([r for r in areas if not r["area"].startswith("Other")]),
                int(areas_config(cfg)["top"]))
        rcfg = {**rcfg, "graph_height_in": max(float(rcfg.get("graph_height_in", 1.8)),
                                               1.1 + 0.2 * n)}
    return render_poster(grid, np.full(grid.shape, np.nan, "float32"), cmap, norm, hill, texts,
                         rcfg, run_dir / base,
                         places=S._places_xy(grid, ctx["places"]), lines=S._lines(ctx, cfg),
                         mask_color=(water, cfg["render"]["sea_color"]), locator=S._loc(ctx),
                         chart=draw,
                         overlay=lambda ax: (draw_prisms(ax, hexes, size, colors, edge),
                                             draw_reported(ax, rep, colors, tc, bg,
                                                           int(pc["label_reported"]), ring)))
