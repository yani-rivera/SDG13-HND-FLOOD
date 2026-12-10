"""Colours for every map, from one place.

A map's colours can be given as:
  - a list of hex colours          ["#2e6b5e", "#4f8a63", ...]          (as before)
  - a matplotlib colormap name     YlGnBu_r                              (as before)
  - a palette spec                 crameri:oslo, custom:arrecife, carto:BurgYl, cmocean:deep
  - a palette spec with options    {spec: crameri:oslo, ramp_range: [0.1, 0.9], reverse: true}
Palette specs go through the palettes module (the same one as SDG11-TANAKA-STYLE), so your
saved palettes (catalogs/palettes_custom.yaml) and the scientific colour maps work here too.
The colormap keeps the palette's short citation (cmap._citation), and render_poster adds it to
the credits, as Crameri and others ask.
"""

from pathlib import Path

from matplotlib import colormaps
from matplotlib.colors import LinearSegmentedColormap, ListedColormap, to_hex

BUILT_IN = {   # named ramps of this pipeline
    "water": ["#bfe0f2", "#7fbde0", "#3d8cc4", "#1b5a9c", "#0d3266", "#06183a"],
}


def library_path(cfg):
    from .config import resolve
    p = ((cfg.get("palettes") or {}).get("library")) or "catalogs/palettes_custom.yaml"
    return Path(resolve(cfg, p))


def _is_spec(spec):
    return isinstance(spec, dict) or (isinstance(spec, str) and ":" in spec)


def _palette(cfg, spec, n=None):
    from .palettes.registry import get_palette
    from .palettes.sources import SHORT_CITATIONS
    if isinstance(spec, dict):
        s = dict(spec)
        base = s.pop("spec", None)
        if base:
            src, name = str(base).split(":", 1)
            s.update({"source": src, "name": name})
        spec = s
    pal = get_palette(spec, library_path=library_path(cfg), n=n)
    cite = "" if pal.source == "custom" else SHORT_CITATIONS.get(pal.source, pal.citation)
    if pal.source == "custom" and pal.description:
        cite = ""                        # your own palette: nothing to cite
    return pal, cite


def colors_from(cfg, spec, n, what="colors"):
    """Exactly n hex colours from a list, a colormap name or a palette spec."""
    if isinstance(spec, (list, tuple)):
        cols = [to_hex(c) for c in spec]
        if len(cols) != n:
            cmap = LinearSegmentedColormap.from_list("tmp", cols, N=256)
            cols = [to_hex(cmap(i / max(n - 1, 1))) for i in range(n)]
        return cols, ""
    if _is_spec(spec):
        pal, cite = _palette(cfg, spec, n=n)
        return list(pal.colors), cite
    name = str(spec)
    if name in BUILT_IN:
        return colors_from(cfg, BUILT_IN[name], n, what)
    cmap = colormaps[name]
    return [to_hex(cmap(i / max(n - 1, 1))) for i in range(n)], ""


def cmap_from(cfg, spec, listed=False, n=256):
    """A matplotlib colormap from a list, a name or a palette spec; ._citation for credits."""
    if isinstance(spec, (list, tuple)):
        cols, cite = [to_hex(c) for c in spec], ""
    elif _is_spec(spec):
        pal, cite = _palette(cfg, spec)
        cols = list(pal.colors)
    elif str(spec) in BUILT_IN:
        cols, cite = BUILT_IN[str(spec)], ""
    else:
        cmap = colormaps[str(spec)]
        cmap._citation = ""
        return cmap
    cmap = (ListedColormap(cols) if listed
            else LinearSegmentedColormap.from_list("palette", cols, N=n))
    cmap._citation = cite
    return cmap


def check_spec(cfg, spec, where):
    """Fail early on a palette or colormap that does not exist."""
    if spec is None or isinstance(spec, (list, tuple)):
        return
    try:
        if _is_spec(spec):
            _palette(cfg, spec, n=3)
        elif str(spec) not in BUILT_IN:
            colormaps[str(spec)]
    except (KeyError, ValueError, ImportError) as e:
        raise ValueError(f"{where}: {spec!r} is not a palette or colormap here ({e}). See "
                         "python scripts/palettes_cli.py list") from None
