"""Scientific palette sources: loaders, kinds and citations.

Every source is pure Python (pip installable) so the pipeline stays
platform independent. Libraries are imported lazily: a missing library
only fails when that source is actually requested.
"""
from __future__ import annotations

import importlib
from importlib.metadata import PackageNotFoundError, version

from matplotlib.colors import ListedColormap

# ---------------------------------------------------------------- citations
CITATIONS = {
    "crameri": (
        "Crameri, F. (2018). Scientific colour maps. Zenodo. https://doi.org/10.5281/zenodo.1243862; "
        "Crameri, F., Shephard, G.E., Heron, P.J. (2020). The misuse of colour in science communication. "
        "Nature Communications 11, 5444. https://doi.org/10.1038/s41467-020-19160-7"
    ),
    "cmocean": (
        "Thyng, K.M., Greene, C.A., Hetland, R.D., Zimmerle, H.M., DiMarco, S.F. (2016). True colors of "
        "oceanography: Guidelines for effective and accurate colormap selection. Oceanography 29(3), 9-13. "
        "https://doi.org/10.5670/oceanog.2016.66"
    ),
    "colorcet": (
        "Kovesi, P. (2015). Good colour maps: How to design them. arXiv:1509.03700. "
        "https://doi.org/10.48550/arXiv.1509.03700"
    ),
    "matplotlib": (
        "van der Walt, S., Smith, N. (2015). viridis/magma/inferno/plasma colormaps for matplotlib; "
        "cividis: Nunez, J.R., Anderton, C.R., Renslow, R.S. (2018). PLOS ONE 13(7), e0199239. "
        "https://doi.org/10.1371/journal.pone.0199239"
    ),
    "colorbrewer": (
        "Brewer, C.A., Harrower, M., The Pennsylvania State University. ColorBrewer 2.0. https://colorbrewer2.org"
    ),
    "carto": "CARTO. CARTOColors: data-driven color schemes. https://carto.com/carto-colors/",
    "tol": (
        "Tol, P. (2021). Colour Schemes. SRON Technical Note SRON/EPS/TN/09-002, issue 3.2. "
        "https://personal.sron.nl/~pault/"
    ),
    "okabe_ito": (
        "Okabe, M., Ito, K. (2008). Color Universal Design (CUD): How to make figures and presentations "
        "that are friendly to colorblind people. https://jfly.uni-koeln.de/color/"
    ),
}

SHORT_CITATIONS = {             # one line for the map credits
    "crameri": "Crameri (2018) Scientific colour maps, doi:10.5281/zenodo.1243862",
    "cmocean": "Thyng et al. (2016) cmocean, doi:10.5670/oceanog.2016.66",
    "colorcet": "Kovesi (2015) CET colour maps",
    "matplotlib": "matplotlib colormaps",
    "colorbrewer": "ColorBrewer (Brewer, Harrower, Penn State)",
    "carto": "CARTOColors",
    "tol": "Tol (2021) SRON colour schemes",
    "okabe_ito": "Okabe & Ito (2008) colour universal design",
}

PACKAGES = {
    "crameri": "cmcrameri",
    "cmocean": "cmocean",
    "colorcet": "colorcet",
    "matplotlib": "matplotlib",
    "colorbrewer": "palettable",
    "carto": "palettable",
}

# ------------------------------------------------- built-in hex sets (no package)
# Hex values transcribed from the published sources cited above.
# ABC rule: verify against the source document before a release.
TOL = {
    "bright": (["#4477aa", "#ee6677", "#228833", "#ccbb44", "#66ccee", "#aa3377", "#bbbbbb"], "categorical"),
    "muted": (["#cc6677", "#332288", "#ddcc77", "#117733", "#88ccee",
               "#882255", "#44aa99", "#999933", "#aa4499"], "categorical"),
    "iridescent": (["#fefbe9", "#fcf7d5", "#f5f3c1", "#eaf0b5", "#ddecbf", "#d0e7ca", "#c2e3d2",
                    "#b5ddd8", "#a8d8dc", "#9bd2e1", "#8dcbe4", "#81c4e7", "#7bbce7", "#7eb2e4",
                    "#88a5dd", "#9398d2", "#9b8ac4", "#9d7db2", "#9a709e", "#906388", "#805770",
                    "#684957", "#46353a"], "sequential"),
    "ylorbr": (["#ffffe5", "#fff7bc", "#fee391", "#fec44f", "#fb9a29",
                "#ec7014", "#cc4c02", "#993404", "#662506"], "sequential"),
}
OKABE_ITO = {
    "okabe_ito": (["#e69f00", "#56b4e9", "#009e73", "#f0e442",
                   "#0072b2", "#d55e00", "#cc79a7", "#000000"], "categorical"),
}

# Crameri kinds, from the Scientific Colour Maps overview poster.
CRAMERI_KINDS = {
    "multisequential": {"oleron", "bukavu", "fes"},
    "diverging": {"broc", "cork", "vik", "lisbon", "tofino", "berlin", "bam", "roma", "vanimo", "managua"},
    "cyclic": {"romaO", "bamO", "brocO", "corkO", "vikO", "batlowO"},
}

COLORBREWER_TYPES = ("sequential", "diverging", "qualitative")


def source_version(source: str) -> str:
    pkg = PACKAGES.get(source)
    if pkg is None:
        return "transcribed (see citation)"
    try:
        return f"{pkg} {version(pkg)}"
    except PackageNotFoundError:
        return f"{pkg} (not installed)"


def _require(module: str, source: str):
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise ImportError(
            f"Source '{source}' needs the package '{PACKAGES.get(source, module)}'. "
            f"Install it with: pip install {PACKAGES.get(source, module)}"
        ) from exc


def _crameri_kind(name: str) -> str:
    if name.endswith("S"):
        return "categorical"
    for kind, names in CRAMERI_KINDS.items():
        if name in names:
            return kind
    return "sequential"


# ---------------------------------------------------------------- loaders
# Each loader returns (cmap_or_None, hex_list_or_None, kind).

def load_crameri(name: str):
    cm = _require("cmcrameri.cm", "crameri")
    if not hasattr(cm, name) or name.startswith("_"):
        raise KeyError(f"Crameri has no colour map '{name}'")
    return getattr(cm, name), None, _crameri_kind(name)


def load_cmocean(name: str):
    cmocean = _require("cmocean", "cmocean")
    if name not in cmocean.cm.cmap_d:
        raise KeyError(f"cmocean has no colour map '{name}'")
    kind = "diverging" if name in {"balance", "delta", "curl", "diff", "tarn"} else \
           "cyclic" if name == "phase" else \
           "multisequential" if name == "topo" else "sequential"
    return cmocean.cm.cmap_d[name], None, kind


def load_colorcet(name: str):
    cc = _require("colorcet", "colorcet")
    if name not in cc.cm:
        raise KeyError(f"colorcet has no colour map '{name}'")
    low = name.lower()
    kind = "diverging" if low.startswith(("diverging", "cet_d")) else \
           "cyclic" if low.startswith(("cyclic", "cet_c")) else \
           "categorical" if low.startswith(("glasbey", "cet_glasbey")) else "sequential"
    return cc.cm[name], None, kind


def load_matplotlib(name: str):
    import matplotlib
    if name not in matplotlib.colormaps:
        raise KeyError(f"matplotlib has no colour map '{name}'")
    cmap = matplotlib.colormaps[name]
    kind = "categorical" if isinstance(cmap, ListedColormap) and cmap.N <= 20 else "sequential"
    return cmap, None, kind


def load_colorbrewer(name: str):
    """name like 'YlGnBu_9' (palette_count)."""
    _require("palettable", "colorbrewer")
    for kind in COLORBREWER_TYPES:
        mod = importlib.import_module(f"palettable.colorbrewer.{kind}")
        if hasattr(mod, name):
            out = "categorical" if kind == "qualitative" else kind
            return None, list(getattr(mod, name).hex_colors), out
    raise KeyError(f"ColorBrewer has no palette '{name}' (use the form 'YlGnBu_9')")


def load_carto(name: str):
    """name like 'Teal_7'."""
    _require("palettable", "carto")
    for kind in COLORBREWER_TYPES:
        mod = importlib.import_module(f"palettable.cartocolors.{kind}")
        if hasattr(mod, name):
            out = "categorical" if kind == "qualitative" else kind
            return None, list(getattr(mod, name).hex_colors), out
    raise KeyError(f"CARTOColors has no palette '{name}' (use the form 'Teal_7')")


def load_tol(name: str):
    if name not in TOL:
        raise KeyError(f"Paul Tol set '{name}' not included. Available: {', '.join(TOL)}")
    colors, kind = TOL[name]
    return None, list(colors), kind


def load_okabe_ito(name: str):
    if name not in OKABE_ITO:
        raise KeyError("Okabe-Ito source has one palette: 'okabe_ito'")
    colors, kind = OKABE_ITO[name]
    return None, list(colors), kind


LOADERS = {
    "crameri": load_crameri,
    "cmocean": load_cmocean,
    "colorcet": load_colorcet,
    "matplotlib": load_matplotlib,
    "colorbrewer": load_colorbrewer,
    "carto": load_carto,
    "tol": load_tol,
    "okabe_ito": load_okabe_ito,
}


def list_names(source: str) -> list[str]:
    """Names available in a source (reversed '_r' variants omitted; use reverse: true)."""
    if source == "crameri":
        cm = _require("cmcrameri.cm", "crameri")
        return sorted(n for n in getattr(cm, "cmaps", {}) if not n.endswith("_r"))
    if source == "cmocean":
        return sorted(_require("cmocean", "cmocean").cm.cmapnames)
    if source == "colorcet":
        return sorted(n for n in _require("colorcet", "colorcet").cm if not n.endswith("_r"))
    if source == "matplotlib":
        import matplotlib
        return sorted(n for n in matplotlib.colormaps if not n.endswith("_r"))
    if source in ("colorbrewer", "carto"):
        _require("palettable", source)
        base = "palettable.colorbrewer" if source == "colorbrewer" else "palettable.cartocolors"
        names = []
        for kind in COLORBREWER_TYPES:
            mod = importlib.import_module(f"{base}.{kind}")
            names += [n for n in dir(mod) if "_" in n and n[0].isupper() and not n.endswith("_r")]
        return sorted(set(names))
    if source == "tol":
        return sorted(TOL)
    if source == "okabe_ito":
        return list(OKABE_ITO)
    raise KeyError(f"Unknown source '{source}'")
