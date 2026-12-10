"""One entry point for every palette: get_palette('crameri:oleron', ...)."""
from __future__ import annotations

from pathlib import Path

from matplotlib.colors import LinearSegmentedColormap

from . import sources
from .library import entry_to_palette, load_library
from .model import Palette, sample_cmap, validate_hex

ALL_SOURCES = ["custom", *sources.LOADERS]


def parse_spec(spec: str | dict) -> dict:
    """Accept 'source:name' or a dict {source, name, ramp_range, reverse, n}."""
    if isinstance(spec, dict):
        out = dict(spec)
    else:
        if ":" not in spec:
            raise ValueError(f"Palette spec must look like 'source:name', got {spec!r}")
        src, name = spec.split(":", 1)
        out = {"source": src, "name": name}
    out["source"] = out["source"].strip().lower()
    out["name"] = out["name"].strip()
    if out["source"] not in ALL_SOURCES:
        raise KeyError(f"Unknown source '{out['source']}'. Sources: {', '.join(ALL_SOURCES)}")
    return out


def get_palette(spec, library_path: Path | None = None, n: int | None = None,
                ramp_range=(0.0, 1.0), reverse: bool = False,
                light: str | None = None, shadow: str | None = None) -> Palette:
    """Resolve a palette spec into colours.

    n          number of colours (default: 9 for ramps, the palette's own size for categories)
    ramp_range trims the ends of continuous ramps, e.g. (0.15, 0.80) for Tanaka
    light/shadow default Tanaka line colours when the palette has none
    """
    s = parse_spec(spec)
    n = s.get("n", n)
    lo, hi = s.get("ramp_range", ramp_range)
    reverse = s.get("reverse", reverse)

    if s["source"] == "custom":
        lib = load_library(library_path) if library_path else {}
        from .library import normalize_name
        key = normalize_name(s["name"])
        if key not in lib:
            raise KeyError(f"No custom palette '{key}' in {library_path}")
        pal = entry_to_palette(key, lib[key])
        base_colors, cmap = pal.colors, None
        kind, citation, ver, desc = pal.kind, pal.citation, pal.source_version, pal.description
        light, shadow = pal.light or light, pal.shadow or shadow
    else:
        cmap, base_colors, kind = sources.LOADERS[s["source"]](s["name"])
        citation, ver, desc = sources.CITATIONS[s["source"]], sources.source_version(s["source"]), ""

    if kind == "categorical":
        pool = base_colors if base_colors else [cmap(i) for i in range(cmap.N)]
        pool = validate_hex([c if isinstance(c, str) else "#%02x%02x%02x" % tuple(
            int(round(v * 255)) for v in c[:3]) for c in pool])
        count = n or (len(pool) if base_colors else 8)
        if count > len(pool):
            raise ValueError(f"{s['source']}:{s['name']} has only {len(pool)} categories, asked {count}")
        colors = pool[:count][::-1] if reverse else pool[:count]
    else:
        if cmap is None:
            cmap = LinearSegmentedColormap.from_list("tmp", base_colors, N=256)
        untouched = base_colors and (lo, hi) == (0.0, 1.0) and n in (None, len(base_colors))
        if untouched:
            colors = list(base_colors)[::-1] if reverse else list(base_colors)   # exact, no resampling
        else:
            colors = sample_cmap(cmap, n or 9, lo, hi, reverse)

    return Palette(
        name=s["name"], source=s["source"], colors=colors, kind=kind,
        light=light, shadow=shadow, citation=citation, source_version=ver, description=desc,
        spec={"ramp_range": [lo, hi], "reverse": reverse, "n": len(colors)},
    )


def catalog_rows(library_path: Path | None = None, only: str | None = None) -> list[dict]:
    """One row per available palette, for the CSV catalog."""
    rows = []
    for src in ALL_SOURCES:
        if only and src != only:
            continue
        if src == "custom":
            lib = load_library(library_path) if library_path else {}
            for name, e in sorted(lib.items()):
                rows.append({"source": src, "name": name, "kind": e.get("kind", ""),
                             "spec": f"custom:{name}", "citation": e.get("citation", "")})
            continue
        try:
            names = sources.list_names(src)
        except ImportError as exc:
            rows.append({"source": src, "name": "", "kind": "", "spec": "", "citation": f"UNAVAILABLE: {exc}"})
            continue
        for name in names:
            try:
                _, _, kind = sources.LOADERS[src](name)
            except Exception:  # noqa: BLE001 - list everything we can, skip oddities
                continue
            rows.append({"source": src, "name": name, "kind": kind, "spec": f"{src}:{name}",
                         "citation": sources.CITATIONS[src]})
    return rows
