"""Proof sheet: the palette as seen normally, with CVD, in greyscale, plus lightness."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
from matplotlib.patches import Rectangle

from .accessibility import CVD_LABELS, CVD_TYPES, greyscale, lightness, simulate
from .model import Palette


def _row(ax, rgb, label, light=None, shadow=None):
    n = len(rgb)
    for i, c in enumerate(rgb):
        ax.add_patch(Rectangle((i, 0), 1, 1, color=c, lw=0))
    x = n + 0.3
    for c in (light, shadow):
        if c is not None:
            ax.add_patch(Rectangle((x, 0.15), 0.7, 0.7, fc=c, ec="#888888", lw=0.5))
            x += 0.9
    ax.set_xlim(0, n + 2.2)
    ax.set_ylim(0, 1)
    ax.set_axis_off()
    ax.text(-0.15, 0.5, label, ha="right", va="center", fontsize=9)


def proof_sheet(pal: Palette, out_png: Path, check: dict | None = None) -> Path:
    rgb = pal.rgb()
    extras = [c for c in (pal.light, pal.shadow) if c]
    ext_rgb = Palette("e", "x", extras).rgb() if extras else np.empty((0, 3))

    rows = [("As designed", rgb, ext_rgb)]
    for t in CVD_TYPES:
        rows.append((CVD_LABELS[t], simulate(rgb, t), simulate(ext_rgb, t) if len(ext_rgb) else ext_rgb))
    rows.append(("Greyscale", greyscale(rgb), greyscale(ext_rgb) if len(ext_rgb) else ext_rgb))

    fig = plt.figure(figsize=(10, 7.2), dpi=150)
    gs = fig.add_gridspec(len(rows) + 2, 1, height_ratios=[1] * len(rows) + [0.3, 2.2],
                          left=0.27, right=0.97, top=0.88, bottom=0.12)
    fig.suptitle(f"{pal.spec_id}  ·  {pal.kind}", fontsize=13, x=0.27, ha="left")
    for i, (label, cols, ext) in enumerate(rows):
        ax = fig.add_subplot(gs[i])
        l = ext[0] if len(ext) > 0 else None
        s = ext[1] if len(ext) > 1 else None
        _row(ax, cols, label, l, s)
        if i == 0 and len(ext_rgb):
            n = len(rgb)
            for k, lab in enumerate(["light", "shadow"][:len(ext_rgb)]):
                ax.text(n + 0.65 + 0.9 * k, 1.12, lab, ha="center", va="bottom", fontsize=8)

    ax = fig.add_subplot(gs[-1])
    j = lightness(rgb)
    ax.plot(range(len(j)), j, color="#333333", lw=1.5, marker="o", ms=4)
    ax.set_ylim(0, 100)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.set_ylabel("Lightness J′", fontsize=9)
    ax.set_xlabel("Colour step", fontsize=9)
    ax.grid(axis="y", color="#e5e5e5", lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if check is not None:
        verdict = "PASSED" if check.get("passed") else "CHECK: " + " ".join(check.get("warnings", []))
        fig.text(0.27, 0.02, verdict, fontsize=8, color="#333333", wrap=True)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png)
    plt.close(fig)
    return out_png
