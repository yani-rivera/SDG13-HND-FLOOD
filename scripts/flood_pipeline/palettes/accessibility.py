"""Accessibility checks: colour-vision deficiency, greyscale, lightness, Tanaka contrast.

Uses colorspacious (pure Python): CAM02-UCS for perceptual lightness (J')
and distances, and the Machado et al. (2009) model for CVD simulation.
"""
from __future__ import annotations

import itertools
import warnings

import numpy as np

with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)
    from colorspacious import cspace_convert

from .model import Palette

CVD_TYPES = ("deuteranomaly", "protanomaly", "tritanomaly")
CVD_LABELS = {"deuteranomaly": "Deuteranopia (green-blind)",
              "protanomaly": "Protanopia (red-blind)",
              "tritanomaly": "Tritanopia (blue-blind)"}


def simulate(rgb: np.ndarray, cvd_type: str, severity: int = 100) -> np.ndarray:
    space = {"name": "sRGB1+CVD", "cvd_type": cvd_type, "severity": severity}
    return np.clip(cspace_convert(rgb, space, "sRGB1"), 0, 1)


def lightness(rgb: np.ndarray) -> np.ndarray:
    """Perceptual lightness J' (0-100) in CAM02-UCS."""
    return cspace_convert(np.clip(rgb, 0, 1), "sRGB1", "CAM02-UCS")[:, 0]


def greyscale(rgb: np.ndarray) -> np.ndarray:
    j = np.clip(lightness(rgb) / 100.0, 0, 1)
    return np.stack([j, j, j], axis=1)


def min_pair_distance(rgb: np.ndarray) -> float:
    ucs = cspace_convert(np.clip(rgb, 0, 1), "sRGB1", "CAM02-UCS")
    return float(min(np.linalg.norm(a - b) for a, b in itertools.combinations(ucs, 2)))


def _monotonic(j: np.ndarray, tol: float) -> bool:
    d = np.diff(j)
    return bool(np.all(d >= -tol) or np.all(d <= tol))


def check_palette(pal: Palette, cfg: dict) -> dict:
    """Run the checks that apply to this kind of palette. Returns a plain dict."""
    rgb = pal.rgb()
    j = lightness(rgb)
    res = {"kind": pal.kind, "lightness_min": round(float(j.min()), 1),
           "lightness_max": round(float(j.max()), 1), "warnings": []}

    if pal.kind in ("sequential", "tanaka"):
        ok = _monotonic(j, cfg.get("monotonic_tolerance", 2.0))
        res["lightness_monotonic"] = ok
        if not ok:
            res["warnings"].append("Lightness goes up and down: the ramp can invent features.")
        span = float(j.max() - j.min())
        res["lightness_span"] = round(span, 1)
        if span < cfg.get("min_lightness_span", 30):
            res["warnings"].append(f"Small lightness span ({span:.0f}): weak in greyscale.")

    if pal.kind == "categorical":
        need = cfg.get("min_category_distance", 10)
        worst = {"normal": min_pair_distance(rgb)}
        for t in CVD_TYPES:
            worst[t] = min_pair_distance(simulate(rgb, t))
        res["min_category_distance"] = {k: round(v, 1) for k, v in worst.items()}
        bad = [CVD_LABELS.get(k, k) for k, v in worst.items() if v < need]
        if bad:
            res["warnings"].append(f"Some categories look alike for: {', '.join(bad)}.")

    if pal.light and pal.shadow:
        lj = lightness(Palette("l", "x", [pal.light]).rgb())[0]
        sj = lightness(Palette("s", "x", [pal.shadow]).rgb())[0]
        need = cfg.get("min_line_contrast", 15)
        res["light_vs_brightest"] = round(float(lj - j.max()), 1)
        res["shadow_vs_darkest"] = round(float(j.min() - sj), 1)
        if lj - j.max() < need:
            res["warnings"].append("Highlight lines too close to the brightest ground colour.")
        if j.min() - sj < need:
            res["warnings"].append("Shadow lines too close to the darkest ground colour.")

    res["passed"] = not res["warnings"]
    return res
