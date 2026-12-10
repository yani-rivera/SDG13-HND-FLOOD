"""Map furniture: continuous colour scale, distance scale bar, north star.
Scale bar and north star follow the Tanaka series (SDG11-TANAKA-STYLE), so the posters match."""

import numpy as np
from matplotlib.colorbar import ColorbarBase
from matplotlib.patches import Circle, FancyBboxPatch, Polygon


def add_color_scale(fig, cmap, norm, label, text_color, fig_h, footer_in, width_frac=0.32,
                    fmt="{:,.0f}", extend="both", ticks=None):
    """Horizontal colour bar in the footer, right side."""
    w, h = width_frac, 0.12 / fig_h
    cax = fig.add_axes([0.98 - w, (footer_in * 0.62) / fig_h, w, h])
    cb = ColorbarBase(cax, cmap=cmap, norm=norm, orientation="horizontal", extend=extend)
    cb.outline.set_visible(False)
    cb.ax.minorticks_off()
    cb.ax.tick_params(labelsize=7, colors=text_color, length=2, width=0.5)
    if ticks is not None:
        cb.set_ticks(ticks)
    cb.ax.xaxis.set_major_formatter(lambda v, _: fmt.format(v))
    cb.set_label(label, color=text_color, fontsize=7.5, labelpad=2)
    cb.ax.xaxis.set_label_position("top")
    return cb


def _nice_length(target_m):
    mag = 10 ** np.floor(np.log10(target_m))
    for m in (5, 2, 1):
        if m * mag <= target_m:
            return m * mag
    return mag


def add_scale_bar(ax, extent, scfg, text_color, box_color):
    """Scale bar in the lower-left corner of the map (map units are metres)."""
    left, right, bottom, top = extent
    width = right - left
    length = _nice_length(width * scfg.get("fraction", 0.2))
    x0 = left + width * 0.04
    y0 = bottom + (top - bottom) * 0.04
    bar_h = (top - bottom) * 0.006
    pad = width * 0.012
    ax.add_patch(FancyBboxPatch((x0 - pad, y0 - pad), length + 2 * pad,
                                bar_h + (top - bottom) * 0.035 + pad,
                                boxstyle=f"round,pad=0,rounding_size={pad}",
                                facecolor=box_color, edgecolor="none", alpha=0.7, zorder=5))
    half = length / 2
    for i, (start, color) in enumerate([(0, text_color), (half, box_color)]):
        ax.add_patch(FancyBboxPatch((x0 + start, y0), half, bar_h, boxstyle="square,pad=0",
                                    facecolor=color, edgecolor=text_color, linewidth=0.5,
                                    zorder=6))
    label = f"{length / 1000:g} km" if length >= 1000 else f"{length:g} m"
    # labels end at the bar ends (0 left-aligned, the length right-aligned), so a long label
    # such as "10 km" stays inside the box instead of hanging past its right edge
    for xv, txt, ha in ((x0, "0", "left"), (x0 + length, label, "right")):
        ax.text(xv, y0 + bar_h * 2, txt, color=text_color, fontsize=7, ha=ha,
                va="bottom", zorder=6)


STAR_PLACEMENTS = ("header", "map")


def _draw_star(star, light, dark, box_color, disc=True):
    """Four-point compass star with N into an axes of 2.6 x 3.5 shape."""
    star.set_xlim(-1.3, 1.3)
    star.set_ylim(-1.3, 2.2)
    star.set_aspect("equal")
    star.set_axis_off()
    if disc:
        star.add_patch(Circle((0, 0), 1.25, facecolor=box_color, edgecolor="none", alpha=0.6))
    long, short = 1.0, 0.22
    # each point is split into a lit half and a shaded half, like the contours
    for angle in (0, 90, 180, 270):
        a = np.deg2rad(angle)
        tip = (np.sin(a) * long, np.cos(a) * long)
        left = (np.sin(a - np.pi / 4) * short, np.cos(a - np.pi / 4) * short)
        right = (np.sin(a + np.pi / 4) * short, np.cos(a + np.pi / 4) * short)
        star.add_patch(Polygon([(0, 0), left, tip], closed=True, facecolor=light,
                               edgecolor=light, linewidth=0.4))
        star.add_patch(Polygon([(0, 0), tip, right], closed=True, facecolor=dark,
                               edgecolor=light, linewidth=0.4))
    star.text(0, 1.45, "N", ha="center", va="bottom", color=light, fontsize=9,
              fontweight="bold")
    return star


def add_north_star(ax, ncfg, light, dark, box_color, header_in=None):
    """North star, grid north (the map is in UTM; within ~1 degree of true north here).
    placement header (default): right end of the title band, off the map, so it never
    hides land or water; map: top-right corner inside the map, on a disc."""
    size = ncfg.get("size", 0.09)                        # share of map width
    pos, fig = ax.get_position(), ax.figure
    fw, fh = fig.get_figwidth(), fig.get_figheight()
    if ncfg.get("placement", "header") == "header" and header_in:
        h_in = min(header_in * 0.8, size * fw * 3.5 / 2.6)   # fit the band
        w_in = h_in * 2.6 / 3.5
        x = 0.97 - w_in / fw
        y = 1 - (header_in + h_in) / 2 / fh               # centred in the band
        return _draw_star(fig.add_axes([x, y, w_in / fw, h_in / fh]), light, dark,
                          box_color, disc=False)
    # the box keeps the star's 2.6 x 3.5 shape in inches, whatever the map's proportions;
    # same margin (in inches) from the top as from the right
    w_in, h_in = pos.width * fw, pos.height * fh
    h = size * (3.5 / 2.6) * w_in / h_in
    margin_y = 0.03 * w_in / h_in
    return _draw_star(ax.inset_axes([0.97 - size, 1 - margin_y - h, size, h]), light, dark,
                      box_color)


def add_swatch_key(fig, items, heading, text_color, edge_color, fig_h, footer_in,
                   fontsize=7.0, x0=0.53):
    """Colour key in the footer, right side: a heading and one row per (colour, label).
    Used for images, where colours are read as classes, not on a scale."""
    from matplotlib.patches import Rectangle
    top = footer_in - 0.1
    if heading:
        fig.text(x0, top / fig_h, heading, color=text_color, fontsize=fontsize + 0.5,
                 ha="left", va="top", fontweight="bold")
        top -= 0.2
    step = min(0.17, (top - 0.06) / max(len(items), 1))
    sw = 0.11                                           # swatch size in inches
    fig_w = fig.get_figwidth()
    for i, (color, label) in enumerate(items):
        yc = top - i * step - step / 2
        fig.patches.append(Rectangle((x0, (yc - sw / 2) / fig_h), sw / fig_w, sw / fig_h,
                                     transform=fig.transFigure, figure=fig,
                                     facecolor=color, edgecolor=edge_color, linewidth=0.4))
        fig.text(x0 + (sw + 0.07) / fig_w, yc / fig_h, label, color=text_color,
                 fontsize=fontsize, ha="left", va="center")


def add_footer_note(fig, text, text_color, fig_h, footer_in, wrap=40, x=0.98):
    """Short note in the footer (e.g. how an image was made, or a key number).
    x = 0.98: right-aligned at the right edge; otherwise right-aligned at x."""
    import textwrap
    fig.text(x, (footer_in * 0.55) / fig_h, "\n".join(textwrap.wrap(text, wrap)),
             color=text_color, fontsize=7, ha="right", va="center", alpha=0.85,
             linespacing=1.3)
