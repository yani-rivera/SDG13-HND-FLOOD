"""Poster check: the finished map as seen with colour blindness, in greyscale and on a phone.

Works on any PNG/JPG the pipeline (or Affinity) exports. The image is
downscaled for the simulation, so the check is fast even for print-size posters.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from .accessibility import CVD_LABELS, CVD_TYPES, greyscale, simulate

PHONE_WIDTH_PX = 390          # typical phone screen width in CSS pixels


def load_rgb(path: Path, max_side: int) -> np.ndarray:
    """Load an image as float RGB 0-1, transparent areas composited on white."""
    img = Image.open(path)
    img = img.convert("RGBA")
    bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
    img = Image.alpha_composite(bg, img).convert("RGB")
    scale = max_side / max(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    return np.asarray(img, dtype=np.float64) / 255.0


def _apply(rgb_img: np.ndarray, fn) -> np.ndarray:
    h, w, _ = rgb_img.shape
    return fn(rgb_img.reshape(-1, 3)).reshape(h, w, 3)


def phone_view(path: Path) -> np.ndarray:
    """The poster shrunk to phone width: shows whether labels and lines survive."""
    img = Image.open(path).convert("RGB")
    h = round(img.height * PHONE_WIDTH_PX / img.width)
    return np.asarray(img.resize((PHONE_WIDTH_PX, h), Image.LANCZOS), dtype=np.float64) / 255.0


def poster_views(path: Path, max_side: int = 1200) -> list[tuple[str, np.ndarray]]:
    rgb = load_rgb(path, max_side)
    views = [("As designed", rgb)]
    for t in CVD_TYPES:
        views.append((CVD_LABELS[t], _apply(rgb, lambda a, t=t: simulate(a, t))))
    views.append(("Greyscale (print, e-ink)", _apply(rgb, greyscale)))
    views.append((f"Phone width ({PHONE_WIDTH_PX} px; open the _phone file at 100 %)", phone_view(path)))
    return views


def poster_sheet(path: Path, out_dir: Path, max_side: int = 1200, save_each: bool = False) -> dict:
    path, out_dir = Path(path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    views = poster_views(path, max_side)
    stem = path.stem

    h, w, _ = views[0][1].shape
    cols = 3
    fig_w = 15
    fig_h = fig_w / cols * (h / w) * 2 + 1.2
    fig, axes = plt.subplots(2, cols, figsize=(fig_w, fig_h), dpi=150)
    for ax, (label, img) in zip(axes.flat, views):
        ax.imshow(img, interpolation="nearest" if label.startswith("Phone") else "antialiased")
        ax.set_title(label, fontsize=10)
        ax.set_axis_off()
    fig.suptitle(f"Poster check · {path.name}", fontsize=12)
    fig.tight_layout()
    sheet = out_dir / f"{stem}_poster_check.png"
    fig.savefig(sheet)
    plt.close(fig)

    files = {"sheet": str(sheet)}
    phone_png = out_dir / f"{stem}_phone_{PHONE_WIDTH_PX}px.png"   # open at 100 % to judge labels
    Image.fromarray((np.clip(views[-1][1], 0, 1) * 255).astype(np.uint8)).save(phone_png)
    files["phone"] = str(phone_png)
    if save_each:
        keys = ["normal", "deuteranopia", "protanopia", "tritanopia", "greyscale"]
        for key, (label, img) in zip(keys, views):
            p = out_dir / f"{stem}_{key}.png"
            Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(p)
            files[key] = str(p)
    return files
