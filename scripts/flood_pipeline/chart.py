"""Small graph under each map: monthly lollipops (rain), daily storm bars, HAND classes."""

import calendar

import numpy as np


def _style(ax, color):
    ax.set_facecolor("none")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("bottom", "left"):
        ax.spines[side].set_color(color)
        ax.spines[side].set_alpha(0.5)
        ax.spines[side].set_linewidth(0.6)
    ax.tick_params(colors=color, labelsize=7, length=2, width=0.5)


def monthly(ax, rows, kind, cmap, norm, color, background, target_year, normal_label):
    """rows: [{month, target, normal}] for the valley. kind: rain | temperature.
    Normal as a soft bar (rain) or a ring (temperature); the target year as a lollipop
    coloured like the map."""
    x = np.arange(len(rows))
    t = np.array([r["target"] for r in rows])
    n = np.array([r["normal"] for r in rows])
    anomaly = (t / n * 100) if kind == "rain" else (t - n)
    colors = cmap(norm(anomaly))
    if kind == "rain":
        ax.bar(x, n, width=0.6, color=color, alpha=0.18, zorder=1, label=normal_label)
        base = np.zeros_like(t)
        ax.set_ylabel("Rain (mm)", color=color, fontsize=7, labelpad=2)
        ax.set_ylim(0, max(np.nanmax(t), np.nanmax(n)) * 1.15)
    else:
        ax.scatter(x, n, s=40, facecolors="none", edgecolors=color, linewidths=0.9,
                   zorder=2, label=normal_label)
        lo = min(np.nanmin(t), np.nanmin(n))
        hi = max(np.nanmax(t), np.nanmax(n))
        pad = max((hi - lo) * 0.25, 0.5)
        ax.set_ylim(lo - pad, hi + pad)
        base = n                                     # stem = difference from the normal
        ax.set_ylabel("Temperature (°C)", color=color, fontsize=7, labelpad=2)
    ax.vlines(x, base, t, colors=colors, linewidth=1.6, zorder=3)
    ax.scatter(x, t, s=26, c=colors, edgecolors=color, linewidths=0.5, zorder=4,
               label=str(target_year))
    ax.set_xticks(x, [calendar.month_abbr[r["month"]] for r in rows])
    ax.set_xlim(-0.6, len(rows) - 0.4)
    _style(ax, color)
    leg = ax.legend(loc="upper right", fontsize=6.5, frameon=False, labelcolor=color,
                    ncol=2, handlelength=1.2)
    for h in leg.legend_handles:
        h.set_alpha(1)
    title = "Monthly rain in the valley" if kind == "rain" else "Monthly temperature in the valley"
    return title


def histogram(ax, values, cmap, norm, color, label):
    """Distribution of a change map (e.g. NDVI difference) over the valley floor."""
    v = values[np.isfinite(values)]
    lim = max(abs(norm.vmin), abs(norm.vmax))
    edges = np.linspace(-lim, lim, 41)
    counts, _ = np.histogram(np.clip(v, -lim, lim), bins=edges)
    share = counts / max(counts.sum(), 1) * 100
    mids = (edges[:-1] + edges[1:]) / 2
    ax.bar(edges[:-1], share, width=np.diff(edges), align="edge", color=cmap(norm(mids)),
           edgecolor=color, linewidth=0.2, zorder=2)
    ax.axvline(0, color=color, linewidth=0.6, alpha=0.6, zorder=3)
    med = float(np.median(v)) if v.size else float("nan")
    ax.axvline(med, color=color, linewidth=1.0, linestyle=(0, (3, 2)), zorder=4)
    ax.text(med, share.max() * 1.05, f"median {med:+.2f}",
            color=color, fontsize=6.5, ha="center", va="bottom")
    ax.set_xlim(-lim, lim)
    ax.set_ylim(0, share.max() * 1.25 if share.max() > 0 else 1)
    ax.set_xlabel(label, color=color, fontsize=7, labelpad=1)
    ax.set_ylabel("Share of valley floor (%)", color=color, fontsize=7, labelpad=2)
    _style(ax, color)
    return "Change across the valley floor"


def daily(ax, rows, color, event_color, mm_label="Rain (mm per day)"):
    """rows: [{date, rain_mm, event_id}] for the valley floor. Event days in event_color."""
    x = np.arange(len(rows))
    v = np.array([r["rain_mm"] for r in rows], dtype=float)
    ev = [bool(r["event_id"]) for r in rows]
    cols = [event_color if e else color for e in ev]
    ax.bar(x, np.nan_to_num(v), width=0.75, color=cols, alpha=0.95, zorder=2,
           edgecolor="none")
    for i, r in enumerate(rows):                       # event names over their first day
        if r["event_id"] and (i == 0 or rows[i - 1]["event_id"] != r["event_id"]):
            ax.text(i, np.nanmax(v) * 1.02 if np.isfinite(v).any() else 1, r["event_name"],
                    color=color, fontsize=6.5, ha="left", va="bottom")
    step = max(1, len(rows) // 12)
    ax.set_xticks(x[::step], [f"{r['date']:%d %b}" for r in rows][::step])
    ax.set_xlim(-0.6, len(rows) - 0.4)
    top = np.nanmax(v) if np.isfinite(v).any() else 1
    ax.set_ylim(0, top * 1.22 if top > 0 else 1)
    ax.set_ylabel(mm_label, color=color, fontsize=7, labelpad=2)
    _style(ax, color)
    return "Daily rain on the valley floor"


def classes(ax, edges, shares_pct, colors, color, unit="m",
            title="Valley floor by height above the nearest river",
            ylabel="Share of valley floor (%)"):
    """Share of the valley floor in each class (height above the nearest river, slope)."""
    labels = [f"{edges[i]:g}–{edges[i + 1]:g}" for i in range(len(edges) - 1)] + [f">{edges[-1]:g}"]
    x = np.arange(len(labels))
    ax.bar(x, shares_pct, width=0.7, color=colors, edgecolor=color, linewidth=0.3, zorder=2)
    for xi, v in zip(x, shares_pct):
        ax.text(xi, v, f"{v:.0f}%", color=color, fontsize=6.5, ha="center", va="bottom")
    ax.set_xticks(x, [f"{lab}{' ' if unit != '%' else ''}{unit}" for lab in labels])
    ax.set_ylim(0, max(max(shares_pct), 1) * 1.25)
    ax.set_ylabel(ylabel, color=color, fontsize=7, labelpad=2)
    _style(ax, color)
    return title


def pct(part, whole):
    """A share as text: 17%, 0.4% (small ones keep a decimal), <0.1%."""
    if not whole:
        return "–"
    p = 100 * float(part) / float(whole)
    if p == 0:
        return "0%"
    if p < 0.1:
        return "<0.1%"
    if p >= 99.5 and part < whole:        # never round "almost all" up to 100%
        return ">99%"
    return f"{p:.1f}%" if p < 10 else f"{p:.0f}%"


def bars(ax, labels, values, colors, color, ylabel, fmt="{:,.0f}", total=None):
    """Plain labelled bars (e.g. km² per class of a categorical map). With total, each label
    also gives the bar's share of it ("27,814 · 7%")."""
    x = np.arange(len(labels))
    ax.bar(x, values, width=0.6, color=colors, edgecolor=color, linewidth=0.3, zorder=2)
    for xi, v in zip(x, values):
        txt = fmt.format(v)
        if total:
            txt += f" · {pct(v, total)}"
        ax.text(xi, v, txt, color=color, fontsize=6.5, ha="center", va="bottom")
    ax.set_xticks(x, labels)
    ax.set_ylim(0, max(max(values), 1) * 1.25)
    ax.set_ylabel(ylabel, color=color, fontsize=7, labelpad=2)
    _style(ax, color)
