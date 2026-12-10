"""Palette data model shared by every source (scientific or custom)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional

import numpy as np
from matplotlib.colors import LinearSegmentedColormap, ListedColormap, to_hex, to_rgb

KINDS = ("sequential", "diverging", "multisequential", "cyclic", "categorical", "tanaka")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass
class Palette:
    """A resolved palette: a list of colours plus where it came from."""

    name: str
    source: str
    colors: list[str]
    kind: str = "sequential"
    light: Optional[str] = None          # Tanaka highlight line
    shadow: Optional[str] = None         # Tanaka shadow line
    citation: str = ""
    source_version: str = ""
    description: str = ""
    spec: dict = field(default_factory=dict)   # how it was requested (range, reverse, n)

    @property
    def spec_id(self) -> str:
        return f"{self.source}:{self.name}"

    @property
    def is_categorical(self) -> bool:
        return self.kind == "categorical"

    def rgb(self) -> np.ndarray:
        return np.array([to_rgb(c) for c in self.colors])

    def to_cmap(self, n: int = 256):
        """Matplotlib colormap for plotting (Listed for categories, smooth otherwise)."""
        if self.is_categorical:
            return ListedColormap(self.colors, name=self.spec_id)
        return LinearSegmentedColormap.from_list(self.spec_id, self.colors, N=n)

    def to_dict(self) -> dict:
        return asdict(self)


def validate_hex(colors: list[str]) -> list[str]:
    """Return colours as lowercase #rrggbb or raise with the offending value."""
    clean = []
    for c in colors:
        c = c.strip()
        if not c.startswith("#"):
            c = "#" + c
        if not HEX_RE.match(c):
            raise ValueError(f"Not a #rrggbb colour: {c!r}")
        clean.append(c.lower())
    return clean


def sample_cmap(cmap, n: int, lo: float = 0.0, hi: float = 1.0, reverse: bool = False) -> list[str]:
    """Sample n evenly spaced colours of a colormap between lo and hi (0-1)."""
    if not (0.0 <= lo < hi <= 1.0):
        raise ValueError(f"ramp_range must satisfy 0 <= lo < hi <= 1, got {lo}, {hi}")
    pos = np.linspace(lo, hi, n)
    if reverse:
        pos = pos[::-1]
    return [to_hex(cmap(p)) for p in pos]
