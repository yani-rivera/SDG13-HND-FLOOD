"""Poster for one map of the series, in the same frame as the Tanaka posters:
title band, map (data over a soft hillshade, or a satellite image), optional graph band,
footer with credits and a colour scale, a colour key or a short note."""

import textwrap

import matplotlib
matplotlib.use("Agg")  # headless, works on any OS
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patheffects
from matplotlib.patches import Rectangle

from . import signature
from .legend import add_color_scale, add_footer_note, add_north_star, add_scale_bar, add_swatch_key

HEADER_IN, FOOTER_IN = 1.3, 0.9
BASE_WIDTH_IN = 10          # text sizes are set for this width and shrink for narrower posters


def relief_rgba(hill, strength, altitude_deg=45, shadow="#000000", light_color="#ffffff",
                light_gain=0.5):
    """Relief as shadows and soft highlights only, so flat ground keeps the data colours
    untouched: slopes facing away from the light darken, slopes facing it brighten a little.
    On a dark map (theme dark) the highlights carry the relief: light_gain is larger."""
    from matplotlib.colors import to_rgb
    flat = np.sin(np.deg2rad(altitude_deg))           # hillshade value of flat ground
    dark = np.clip((flat - hill) / flat, 0, 1)
    light = np.clip((hill - flat) / (1 - flat), 0, 1)
    rgba = np.zeros(hill.shape + (4,), dtype="float32")
    lit = (light > 0)[..., None]
    rgba[..., :3] = np.where(lit, np.array(to_rgb(light_color), "float32"),
                             np.array(to_rgb(shadow), "float32"))
    rgba[..., 3] = np.clip(np.where(light > 0, light * strength * float(light_gain),
                                    dark * strength), 0, 1)
    return rgba


def relief_for(hill, rcfg):
    """relief_rgba with the theme's colours (render: relief_shadow, relief_light...)."""
    return relief_rgba(hill, float(rcfg.get("hillshade_alpha", 0.45)),
                       float(rcfg.get("light_altitude_deg", 45)),
                       rcfg.get("relief_shadow", "#000000"), rcfg.get("relief_light", "#ffffff"),
                       float(rcfg.get("relief_light_gain", 0.5)))


def _plain(text):
    return str(text).replace("$", r"\$")


def _north_star_zone(fig, ax, ncfg):
    """Lower-left corner (axes fractions) of the area the north star covers, with a margin;
    place names inside it are written to the left of their dot instead of above it."""
    if ncfg.get("placement", "header") == "header":
        return 1.0, 1.0                                  # star is in the title band
    size = ncfg.get("size", 0.09)
    pos = ax.get_position()
    w_in, h_in = pos.width * fig.get_figwidth(), pos.height * fig.get_figheight()
    star_h = size * w_in * (3.5 / 2.6) / h_in          # star box keeps its 2.6 x 3.5 shape
    margin_y = 0.03 * w_in / h_in                       # as in legend.add_north_star
    return 0.97 - size - 0.04, 1 - margin_y - star_h - 0.03


def _credit_lines(credits, fig_w, has_key):
    """Credit lines and font size. A long block gets slightly smaller text, and longer lines
    when no colour key sits in the middle of the footer."""
    flat = " ".join(str(credits).split())
    lines = textwrap.wrap(flat, int(9.5 * fig_w))
    if len(lines) <= 5:
        return lines, 6.5
    if not has_key:
        lines = textwrap.wrap(flat, int(11.5 * fig_w))
    return lines, 6.0


def render_poster(grid, data, cmap, norm, hill, texts, rcfg, out_base, places=(),
                  box=None, chart=None, key=None, lines=(), mask_color=None, locator=None,
                  overlay=None):
    """data: array on the grid, or an RGBA image (rows, cols, 4) with cmap=None.
    texts: {title, subtitle, scale_label, credits, fmt, note}.
    places: [(x, y, name)] in map units. box: (left, right, bottom, top) to outline.
    chart: callable(ax) -> heading, drawn in a band under the map, or None.
    key: [(colour, label)] drawn in the footer instead of the colour scale (images).
    lines: [(xy array, width_pt)] drawn over the map (rivers), colour rcfg river_color.
    mask_color: (bool mask, colour) painted flat over the data, e.g. the sea, or a list of
    them (painted in order).
    locator: {"bnd", "lc"} from locator.py: inset of the country with this map's frame.
    overlay: callable(ax) drawing over the rivers and under the place names (e.g. the 3D
    hexagons of the buildings poster)."""
    cite = getattr(cmap, "_citation", "") if cmap is not None else ""
    if cite and cite not in texts["credits"]:          # palettes that ask to be credited
        texts = {**texts, "credits": f"{texts['credits']} Colours: {cite}."}
    left, right, bottom, top = grid.extent
    aspect = (top - bottom) / (right - left)
    fig_w = rcfg["figure_width_in"]
    graph_h = float(rcfg.get("graph_height_in", 1.8)) if chart else 0.0
    cred_lines, fs = _credit_lines(texts["credits"], fig_w, bool(key))
    # the footer grows with the credits (and the key rows), so nothing reaches the graph
    text_in = 0.24 + len(cred_lines) * fs * 1.15 / 72 + 0.12
    key_in = (0.3 + 0.17 * len(key)) if key else 0.0
    footer_in = max(FOOTER_IN, text_in, key_in)
    fig_h = fig_w * aspect + HEADER_IN + footer_in + graph_h
    bg, tc = rcfg["background"], rcfg["title_color"]
    fig = plt.figure(figsize=(fig_w, fig_h), facecolor=bg)
    ax = fig.add_axes([0, (footer_in + graph_h) / fig_h, 1, fig_w * aspect / fig_h])
    ax.set_axis_off()

    is_image = cmap is None
    from matplotlib.colors import to_rgba as _rgba
    base = "#8c8c8c" if is_image else rcfg.get("map_base", "#ffffff")   # ground under gaps
    ax.imshow(np.ones(grid.shape + (4,), "float32") * np.array(_rgba(base), "float32"),
              extent=grid.extent, interpolation="nearest", zorder=0)
    if is_image:
        ax.imshow(data, extent=grid.extent, interpolation=rcfg.get("interpolation",
                                                                   "bilinear"), zorder=1)
    else:
        ax.imshow(np.ma.masked_invalid(data), extent=grid.extent, cmap=cmap, norm=norm,
                  interpolation=rcfg.get("interpolation", "bilinear"), zorder=1)
    masks = mask_color if isinstance(mask_color, list) else ([mask_color] if mask_color else [])
    if any(np.asarray(mk).any() for mk, _ in masks):
        from matplotlib.colors import to_rgba
        m = np.zeros(grid.shape + (4,), dtype="float32")
        for mk, col in masks:                       # later masks paint over earlier ones
            m[np.asarray(mk, bool)] = to_rgba(col)
        ax.imshow(m, extent=grid.extent, interpolation="nearest", zorder=1.5)
    if hill is not None and rcfg.get("hillshade_alpha", 0) > 0:
        ax.imshow(relief_for(hill, rcfg), extent=grid.extent, interpolation="bilinear",
                  zorder=2)
    halo = [patheffects.withStroke(linewidth=2.4, foreground=bg)]
    if lines:
        from matplotlib.collections import LineCollection
        rc = rcfg.get("river_color", "#9fd3e6")
        segs, widths = [xy for xy, _ in lines], [w for _, w in lines]
        ax.add_collection(LineCollection(segs, colors=bg, linewidths=[w + 0.9 for w in widths],
                                         alpha=0.55, zorder=3, capstyle="round"))
        ax.add_collection(LineCollection(segs, colors=rc, linewidths=widths, zorder=3,
                                         capstyle="round"))
    if overlay is not None:
        overlay(ax)
    if box is not None:
        bl, br, bb, bt = box
        ax.add_patch(Rectangle((bl, bb), br - bl, bt - bb, fill=False, edgecolor=tc,
                               linewidth=1.0, linestyle=(0, (4, 3)), zorder=4,
                               path_effects=halo))
    star_zone = _north_star_zone(fig, ax, rcfg.get("north_star", {}))
    for x, y, name in places:
        ax.plot(x, y, "o", ms=4.5, mfc=tc, mec=bg, mew=1.0, zorder=5)
        fx, fy = (x - left) / (right - left), (y - bottom) / (top - bottom)
        if fx > star_zone[0] and fy > star_zone[1]:      # under the north star: name to the left
            ax.text(x - (right - left) * 0.008, y, _plain(name), color=tc, fontsize=8,
                    ha="right", va="center", zorder=5, path_effects=halo)
        else:
            ax.text(x, y + (top - bottom) * 0.012, _plain(name), color=tc, fontsize=8,
                    ha="center", va="bottom", zorder=5, path_effects=halo)
    ax.set_xlim(left, right)
    ax.set_ylim(bottom, top)
    ax.set_aspect("auto")

    k = min(1.0, fig_w / BASE_WIDTH_IN)                          # text scale
    if key:
        add_swatch_key(fig, key, texts.get("scale_label", ""), tc, bg, fig_h, footer_in,
                       fontsize=max(6.0, 7.5 * k))
    elif not is_image:
        add_color_scale(fig, cmap, norm, texts["scale_label"], tc, fig_h, footer_in,
                        fmt=texts.get("fmt", "{:,.0f}"), extend=texts.get("extend", "both"),
                        ticks=texts.get("ticks"))
    if texts.get("note") and not key and is_image:
        add_footer_note(fig, texts["note"], tc, fig_h, footer_in, wrap=int(4.0 * fig_w))
    if locator is not None and locator["lc"]["show"]:
        from .locator import add_inset
        add_inset(ax, locator["bnd"], locator["lc"], grid.extent, None, tc, bg)
    add_scale_bar(ax, grid.extent, rcfg.get("scale_bar", {}), tc, bg)
    add_north_star(ax, rcfg.get("north_star", {}), tc, bg, bg, header_in=HEADER_IN)
    signature.draw_corner(ax, tc, bg)

    if chart:
        cax = fig.add_axes([0.09, (footer_in + 0.42) / fig_h, 0.86, (graph_h - 0.72) / fig_h])
        heading = chart(cax)
        hfs, width = 8.0, int(fig_w * 14)          # long headings: one line per part
        parts_h = heading.split(" · ")             # (split at " · "), wrapped to the width
        lines_h = [w for part in parts_h for w in textwrap.wrap(part, width)]
        if len(lines_h) > 2:                       # smaller type if still long
            hfs = 7.0
            lines_h = [w for part in parts_h for w in textwrap.wrap(part, int(width * 8 / 7))]
        lines_h = lines_h[:3]
        extra_in = (len(lines_h) - 1) * hfs * 1.2 / 72     # make room: the graph gets shorter
        if extra_in:
            pos = cax.get_position()
            cax.set_position([pos.x0, pos.y0, pos.width, pos.height - extra_in / fig_h])
        cax.text(0.5, 1.04, "\n".join(lines_h), transform=cax.transAxes, color=tc,
                 fontsize=hfs, alpha=0.9, ha="center", va="bottom", linespacing=1.2)

    fig.text(0.5, 1 - 0.55 / fig_h, _plain(texts["title"]), ha="center", va="center",
             color=tc, fontsize=max(18.0, 30 * k), fontweight="bold",
             fontfamily="DejaVu Sans")
    subtitle = "\n".join(textwrap.wrap(_plain(texts["subtitle"]), int(9.5 * fig_w / k)))
    fig.text(0.5, 1 - 1.0 / fig_h, subtitle, ha="center", va="center",
             color=tc, fontsize=max(9.0, 12 * k), alpha=0.85, linespacing=1.15)
    fig.text(0.02, 0.24 / fig_h, "\n".join(cred_lines), ha="left", va="bottom", color=tc,
             fontsize=fs, alpha=0.75, linespacing=1.15)
    signature.draw_footer(fig, tc, fig_h)

    written = []
    for fmt in rcfg["formats"]:
        path = f"{out_base}.{fmt}"
        fig.savefig(path, dpi=rcfg["dpi"], facecolor=bg)
        written.append(path)
    plt.close(fig)
    return written
