"""Themes: light or dark posters from one word (render.theme).

A theme sets the poster's frame (background, text), the map ground (map_base) and how the
relief is drawn on it, the sea and the rivers, and the colours of "dry" and "not mapped" land.
Built in: night (dark frame, light map: the look so far), paper (light frame and map) and dark
(dark frame and map). Your own go in config/themes.yaml with the same keys; a theme there with
a built-in's name replaces it. render.theme_overrides changes single keys of the chosen theme.

With render.theme set, the theme's colours are used and the same keys written directly in
render: are ignored (the run says so), so switching mode is one word. Without render.theme,
render: works as before.
"""

from pathlib import Path

import yaml

THEME_KEYS = ("background", "title_color", "map_base", "sea_color", "river_color",
              "relief_shadow", "relief_light", "relief_light_gain", "hillshade_alpha",
              "dry_color", "unmapped_color", "edge_color")

THEMES = {
    "night": {                       # dark frame, light map (the posters so far)
        "background": "#2b3a42", "title_color": "#f4f1e8", "map_base": "#ffffff",
        "sea_color": "#3e5a69", "river_color": "#9fd3e6",
        "relief_shadow": "#000000", "relief_light": "#ffffff", "relief_light_gain": 0.5,
        "hillshade_alpha": 0.45,
        "dry_color": "#f1ecdd", "unmapped_color": "#cfcac0", "edge_color": "#2b3a42",
    },
    "paper": {                       # light frame and map, dark text: for print
        "background": "#f4efe4", "title_color": "#2b3a42", "map_base": "#fbf8f1",
        "sea_color": "#b8d0d9", "river_color": "#5b9bb5",
        "relief_shadow": "#3b3226", "relief_light": "#ffffff", "relief_light_gain": 0.5,
        "hillshade_alpha": 0.40,
        "dry_color": "#ece4d1", "unmapped_color": "#d6d0c4", "edge_color": "#4a4a42",
    },
    "dark": {                        # dark frame and map: relief lit from the north-west
        "background": "#1b232a", "title_color": "#eef0ea", "map_base": "#2a3640",
        "sea_color": "#131b21", "river_color": "#5fa9c6",
        "relief_shadow": "#05080b", "relief_light": "#c9d6de", "relief_light_gain": 1.4,
        "hillshade_alpha": 0.55,
        "dry_color": "#3a4752", "unmapped_color": "#303a42", "edge_color": "#121a20",
    },
}


def themes_available(cfg):
    from .config import resolve
    out = {k: dict(v) for k, v in THEMES.items()}
    p = Path(resolve(cfg, (cfg.get("render") or {}).get("themes_file")
                     or "config/themes.yaml"))
    if p.exists():
        with p.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        for name, t in (data.get("themes") or {}).items():
            out[str(name)] = {**THEMES["night"], **(out.get(str(name)) or {}), **(t or {})}
    return out


def apply_theme(cfg):
    """Fill render: with the theme's colours (and depth's dry/unmapped colours unless the
    depth block sets them). Records the theme in cfg['_theme'] for provenance."""
    r = cfg.setdefault("render", {})
    name = r.get("theme")
    if not name:
        for k, v in THEMES["night"].items():       # keys new in this version, as before
            r.setdefault(k, v)
        cfg["_theme"] = {"name": None}
        return
    themes = themes_available(cfg)
    if str(name) not in themes:
        raise ValueError(f"render.theme {name!r}: choose from {sorted(themes)} or add it to "
                         "config/themes.yaml")
    t = {**themes[str(name)], **(r.get("theme_overrides") or {})}
    bad = [k for k in t if k not in THEME_KEYS]
    if bad:
        raise ValueError(f"theme {name}: unknown keys {bad}; theme keys are {list(THEME_KEYS)}")
    ignored = [k for k in THEME_KEYS if k in r and r[k] != t.get(k)]
    if ignored:
        print(f"theme {name}: using the theme's {', '.join(ignored)} (not the ones in render:; "
              "change them in render.theme_overrides)")
    r.update(t)
    d = cfg.get("depth")
    if isinstance(d, dict):
        d.setdefault("dry_color", t["dry_color"])
        d.setdefault("unmapped_color", t["unmapped_color"])
    cfg["_theme"] = {"name": str(name), **t}
