"""Locator (context) map: where the mapped area sits in the country.

Draws the country and its departments from a local boundary file (e.g. OCHA COD-AB,
admin level 1), fills the department(s) the map falls in, and marks the map frame.
Used twice from the same function, so both always match:
  - an inset on the poster (config `locator.corner`), and
  - a standalone figure locator_<area>.png/.svg/.pdf (config `locator.standalone`).

The boundary file is local and its origin is required (name + url), like a local DEM:
it goes to provenance.json and the run report, and its credit goes on the poster.
"""

from pathlib import Path

import numpy as np
import shapely
from matplotlib.patches import PathPatch, Rectangle, Circle
from matplotlib.path import Path as MplPath
from rasterio.warp import transform as warp_transform

from .config import resolve

CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
REQUIRED_ORIGIN = ("name", "url")
DEFAULTS = {
    "show": False,
    "corner": "top-left",
    "size": 0.24,                  # inset width, share of the map width
    "standalone": True,            # also write locator_<area>.<formats>
    "standalone_width_in": 5.0,
    "highlight": "auto",           # auto | overlap | none | a name in name_field (or a list)
    "overlap_min_share": 0.10,     # overlap: units holding at least this share of the land
                                   #   inside the map frame
    "label_highlight": True,       # write the highlighted department's name
    "simplify_frac": 0.0015,       # simplify outlines to this share of the country width
    "extent_min_part_share": 0.0001,   # islands smaller than this share of the land area
                                       # are drawn but don't widen the view (e.g. far cays)
    "extent": None,                # or [west, south, east, north] in lon/lat
    "places": [],                  # reference dots: [{name, lon, lat}]
}
BOUNDARY_DEFAULTS = {"path": None, "layer": None, "name_field": None, "origin": {}}


# ---------- config ----------

def locator_config(cfg):
    """Merge config `locator` over the defaults and check it (before any download)."""
    lc = {**DEFAULTS, **(cfg.get("locator") or {})}
    lc["boundaries"] = {**BOUNDARY_DEFAULTS, **(lc.get("boundaries") or {})}
    # on only when the config has a locator block that asks for the inset or the file
    lc["_on"] = bool(cfg.get("locator")) and bool(lc["show"] or lc["standalone"])
    if not lc["_on"]:
        return lc
    if lc["corner"] not in CORNERS:
        raise ValueError(f"locator.corner {lc['corner']!r}: choose from {list(CORNERS)}")
    if not 0.05 <= float(lc["size"]) <= 0.5:
        raise ValueError("locator.size: use a share of the map width between 0.05 and 0.5")
    b = lc["boundaries"]
    if not str(b.get("path") or "").strip():
        raise ValueError("locator is on, so give the boundary file:\n"
                         "  locator:\n    boundaries:\n      path: data/local/hnd_adm1.gpkg")
    path = resolve(cfg, b["path"])
    if not Path(path).exists():
        raise ValueError(f"locator.boundaries.path: file not found: {path}")
    origin = b.get("origin") or {}
    missing = [k for k in REQUIRED_ORIGIN if not str(origin.get(k) or "").strip()]
    if missing:
        raise ValueError(
            "locator.boundaries: say where the boundary file was obtained - add to the config:\n"
            "  locator:\n    boundaries:\n      origin:\n"
            "        name: <dataset, e.g. OCHA COD-AB Honduras, admin level 1>\n"
            "        url: <where you downloaded it>\n"
            "        obtained: <date>     # recommended\n"
            "        license: <licence>   # recommended\n"
            "        credit: <credit line the licence asks for>   # recommended\n"
            f"Missing: {', '.join('origin.' + k for k in missing)}")
    ext = lc.get("extent")
    if ext is not None and not (len(ext) == 4 and ext[0] < ext[2] and ext[1] < ext[3]):
        raise ValueError("locator.extent: [west, south, east, north] in lon/lat, west<east, south<north")
    for p in lc["places"] or []:
        if not {"name", "lon", "lat"} <= set(p):
            raise ValueError("locator.places: each place needs name, lon and lat")
    lc["_path"] = str(path)
    nc = lc.get("names_catalog")
    if nc:
        npath = resolve(cfg, nc)
        if not Path(npath).exists():
            raise ValueError(f"locator.names_catalog: file not found: {npath}")
        lc["_names_path"] = str(npath)
    return lc


def credit_line(lc):
    """Short credit for the poster footer."""
    og = lc["boundaries"]["origin"]
    return str(og.get("credit") or f"Boundaries: {og['name']}").strip().rstrip(".") + "."


# ---------- data ----------

def _guess_name_field(names):
    for cand in ("ADM1_ES", "adm1_es", "ADM1_NAME", "shapeName", "NAME_1", "name", "NAME"):
        if cand in names:
            return cand
    return None


def _transform_geoms(geoms, src_crs, dst_crs):
    coords = shapely.get_coordinates(geoms)
    if not len(coords) or str(src_crs).upper() == str(dst_crs).upper():
        return geoms
    x, y = warp_transform(src_crs, dst_crs, coords[:, 0].tolist(), coords[:, 1].tolist())
    return shapely.set_coordinates(np.array(geoms, dtype=object).copy(), np.column_stack([x, y]))


def _display_names(lc):
    """Optional catalog of names to show instead of the file's (e.g. the file has 'Cortes',
    the map shows 'Cortés'): CSV with columns name_in_file,name_shown. Matching of
    locator.highlight still uses the names as they are in the file."""
    path = lc.get("_names_path")
    if not path:
        return {}
    import csv
    from .config import check_text
    out = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            check_text(row, Path(path).name)
            a, b = (row.get("name_in_file") or "").strip(), (row.get("name_shown") or "").strip()
            if a and b:
                out[a] = b
    return out


def load_boundaries(lc, crs):
    """Read the boundary file into the map CRS. Returns dict with geoms, names, country."""
    import pyogrio
    b = lc["boundaries"]
    kw = {"layer": b["layer"]} if b.get("layer") else {}
    meta, _, wkb, fields = pyogrio.raw.read(lc["_path"], **kw)
    names_avail = list(meta["fields"])
    nf = b.get("name_field") or _guess_name_field(names_avail)
    if b.get("name_field") and nf not in names_avail:
        raise ValueError(f"locator.boundaries.name_field {nf!r} not in the file; "
                         f"fields are {names_avail}")
    geoms = shapely.make_valid(shapely.from_wkb(wkb))
    src_crs = meta.get("crs") or "EPSG:4326"
    geoms = _transform_geoms(geoms, src_crs, crs)
    names = [str(v) for v in fields[names_avail.index(nf)]] if nf else [""] * len(geoms)
    shown = _display_names(lc)
    labels = [shown.get(n, n) for n in names]
    country = shapely.union_all(geoms)
    x0, _, x1, _ = country.bounds
    tol = (x1 - x0) * float(lc["simplify_frac"])
    return {"geoms": shapely.simplify(geoms, tol, preserve_topology=True),
            "country": shapely.simplify(country, tol, preserve_topology=True),
            "names": names, "labels": labels, "name_field": nf, "crs": crs}


def view_extent(bnd, lc, crs):
    """Bounds to show: the main land (small far islands left out), or locator.extent."""
    if lc.get("extent"):
        w, s, e, n = lc["extent"]
        xs, ys = warp_transform("EPSG:4326", crs, [w, e, w, e], [s, s, n, n])
        return min(xs), min(ys), max(xs), max(ys)
    parts = shapely.get_parts(bnd["country"])
    areas = shapely.area(parts)
    keep = parts[areas >= areas.sum() * float(lc["extent_min_part_share"])]
    return shapely.total_bounds(keep)


def pick_highlight(bnd, lc, frame):
    """Indices of the units to fill: auto = the one(s) holding the map centre (or most area);
    overlap = every unit holding at least overlap_min_share of the land in the frame."""
    hl = lc.get("highlight", "auto")
    if hl in (None, "none", False):
        return []
    if hl == "overlap":
        part = shapely.area(shapely.intersection(bnd["geoms"], frame))
        land = part.sum()
        if land <= 0:
            return []
        share = float(lc.get("overlap_min_share", 0.10))
        return [int(i) for i in np.flatnonzero(part / land >= share)]
    if hl != "auto":
        wanted = {h.casefold() for h in ([hl] if isinstance(hl, str) else hl)}
        labels = bnd.get("labels", bnd["names"])
        idx = [i for i, n in enumerate(bnd["names"])
               if n.casefold() in wanted or labels[i].casefold() in wanted]
        if not idx:
            raise ValueError(f"locator.highlight {hl!r}: no match in "
                             f"{bnd['name_field']}; names are {sorted(set(bnd['names']))}")
        return idx
    centre = frame.centroid
    idx = [i for i, g in enumerate(bnd["geoms"]) if g.contains(centre)]
    if idx:
        return idx
    overlap = shapely.area(shapely.intersection(bnd["geoms"], frame))
    return [int(np.argmax(overlap))] if overlap.max() > 0 else []


# ---------- drawing ----------

def _patch(geom, **kw):
    """Shapely (Multi)Polygon -> one matplotlib PathPatch (holes kept)."""
    verts, codes = [], []
    for poly in shapely.get_parts(geom):
        if poly.is_empty or poly.geom_type != "Polygon":
            continue
        for ring in [poly.exterior, *poly.interiors]:
            xy = np.asarray(ring.coords)
            verts.append(xy)
            codes.append([MplPath.MOVETO] + [MplPath.LINETO] * (len(xy) - 2) + [MplPath.CLOSEPOLY])
    if not verts:
        return None
    return PathPatch(MplPath(np.concatenate(verts), np.concatenate(codes)), **kw)


def _caption_band(lc):
    """Share of the locator height kept free under the country for the department names."""
    return 0.16 if lc.get("label_highlight", True) else 0.0


def draw_locator(ax, bnd, lc, frame_bounds, area, ink, paper, fontsize=6.0, box=True):
    """Draw the locator into an axes (inset or standalone). frame_bounds: map (l, r, b, t)."""
    left, right, bottom, top = frame_bounds
    frame = shapely.box(left, bottom, right, top)
    x0, y0, x1, y1 = view_extent(bnd, lc, bnd["crs"])
    pad = 0.06 * max(x1 - x0, y1 - y0)
    band = _caption_band(lc) * (y1 - y0 + 2 * pad)   # free strip under the country for the name
    ax.set_xlim(x0 - pad, x1 + pad)
    ax.set_ylim(y0 - pad - band, y1 + pad)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_facecolor(paper if box else "none")
    # nearly opaque: map lines (rivers) must not show through the inset
    ax.patch.set_alpha(float(lc.get("opacity", 0.96)) if box else 0)

    hl = pick_highlight(bnd, lc, frame)
    for i, g in enumerate(bnd["geoms"]):
        p = _patch(g, facecolor=ink, alpha=0.30 if i in hl else 0.10, edgecolor="none", zorder=1)
        if p:
            ax.add_patch(p)
        p = _patch(g, facecolor="none", edgecolor=ink, linewidth=0.3, alpha=0.45, zorder=2)
        if p:
            ax.add_patch(p)
    p = _patch(bnd["country"], facecolor="none", edgecolor=ink, linewidth=0.7, zorder=3)
    if p:
        ax.add_patch(p)

    ax.add_patch(Rectangle((left, bottom), right - left, top - bottom, facecolor="none",
                           edgecolor=ink, linewidth=1.1, zorder=5))
    view_w = x1 - x0 + 2 * pad
    if (right - left) < 0.04 * view_w:            # tiny frame: add a ring so it is seen
        r = 0.045 * view_w
        ax.add_patch(Circle(((left + right) / 2, (bottom + top) / 2), r, facecolor="none",
                            edgecolor=ink, linewidth=0.6, zorder=5))

    if lc.get("label_highlight", True) and hl and bnd["name_field"]:
        names = [bnd.get("labels", bnd["names"])[i] for i in hl]
        # in the strip under the country, two names a line, so it never leaves the box
        lines = [" · ".join(names[k:k + 2]) for k in range(0, len(names), 2)]
        ax.text((x0 + x1) / 2, y0 - pad - band / 2, "\n".join(lines), ha="center",
                va="center", color=ink, fontsize=fontsize, linespacing=1.15, zorder=6)

    places = lc.get("places") or []
    if places:
        xs, ys = warp_transform("EPSG:4326", bnd["crs"], [float(p["lon"]) for p in places],
                                [float(p["lat"]) for p in places])
        for p, x, y in zip(places, xs, ys):
            ax.plot(x, y, "o", ms=fontsize * 0.4, color=ink, zorder=6)
            ax.text(x, y - 0.025 * view_w, str(p["name"]), ha="center", va="top",
                    color=ink, fontsize=fontsize * 0.85, zorder=6)
    return {"highlight": [bnd.get("labels", bnd["names"])[i] for i in hl]}


def add_inset(map_ax, bnd, lc, frame_bounds, area, ink, paper):
    """Inset in a corner of the map axes; returns (axes, info)."""
    size = float(lc["size"])
    x0, y0, x1, y1 = view_extent(bnd, lc, bnd["crs"])
    l, r, b, t = frame_bounds
    pad = 0.06 * max(x1 - x0, y1 - y0)
    vw, vh = x1 - x0 + 2 * pad, (y1 - y0 + 2 * pad) * (1 + _caption_band(lc))
    h = size * (vh / vw) * ((r - l) / (t - b))   # keep the country's shape
    m = 0.025
    x = m if "left" in lc["corner"] else 1 - m - size
    y = 1 - m - h if "top" in lc["corner"] else m + 0.08      # leave room for the scale bar
    ax = map_ax.inset_axes([x, y, size, h])
    info = draw_locator(ax, bnd, lc, frame_bounds, area, ink, paper, fontsize=5.5)
    ax.set_gid("locator")
    return ax, info


def standalone(bnd, lc, frame_bounds, area, rcfg, out_base):
    """Write locator_<area>.<formats> with the poster's colours; returns the paths."""
    import matplotlib.pyplot as plt
    ink, paper = rcfg["title_color"], rcfg["background"]
    x0, y0, x1, y1 = view_extent(bnd, lc, bnd["crs"])
    w = float(lc["standalone_width_in"])
    head, foot = 0.55, 0.35
    h = w * (y1 - y0) / (x1 - x0) * 1.06 * (1 + _caption_band(lc)) + head + foot
    fig = plt.figure(figsize=(w, h), facecolor=paper)
    ax = fig.add_axes([0.03, foot / h, 0.94, 1 - (head + foot) / h])
    info = draw_locator(ax, bnd, lc, frame_bounds, area, ink, paper, fontsize=8, box=False)
    fig.text(0.5, 1 - 0.3 / h, area["title"], ha="center", va="center", color=ink,
             fontsize=13, fontweight="bold")
    fig.text(0.03, 0.17 / h, credit_line(lc), ha="left", va="center", color=ink,
             fontsize=6, alpha=0.75)
    paths = []
    for fmt in rcfg["formats"]:
        p = f"{out_base}.{fmt}"
        fig.savefig(p, dpi=rcfg["dpi"], facecolor=paper)
        paths.append(p)
    plt.close(fig)
    return paths, info
