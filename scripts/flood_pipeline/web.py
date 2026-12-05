"""Interactive viewer: one self-contained HTML file per run (config `viewer`).

The same module and page serve SDG13-HND-FLOOD and SDG13-HND-DROUGHT, so the two series
look and behave alike. Each map of the run becomes a layer of the viewer, drawn by the same
colour scales as its poster, over the same relief, with the rivers and places on top.
Layers live in "views" (the valley, the wider region), each with its own frame.
Tap or click reads the values under the finger (e.g. height above the nearest river and
height above sea level), from small grids embedded in the page.

Nothing is loaded from the internet: images and data are embedded, and a
Content-Security-Policy with hashes allows only the page's own script and style. All text
is set with textContent (never parsed as HTML). Works offline and on GitHub Pages, on
desktop and phone (touch: drag, pinch; keyboard: arrows, + and -, 0, Enter).
"""

import base64
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from matplotlib.colors import to_rgba
from PIL import Image

from .render import relief_rgba

TEMPLATE = Path(__file__).with_name("viewer_template.html")
DEFAULTS = {"make": True, "max_px": 1600, "value_px": 450, "image_format": "webp",
            "webp_quality": 85}


def viewer_config(cfg):
    return {**DEFAULTS, **(cfg.get("viewer") or {})}


def start(ctx, cfg):
    """Turn the viewer on for this run (if the config wants it)."""
    vc = viewer_config(cfg)
    ctx["web"] = {"views": {}, "order": [], "cfg": vc} if vc["make"] else None


# ---------- encoding ----------

def _png_uri(rgba):
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgba)).save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _img_uri(rgba, vc):
    """Map images: WebP (lossy with transparency, much smaller for satellite and noisy
    data; every current browser shows it) or PNG (lossless) per viewer.image_format."""
    if str(vc.get("image_format", "webp")).lower() != "webp":
        return _png_uri(rgba)
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgba)).save(buf, "WEBP", quality=int(vc["webp_quality"]),
                                                     method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _stride(shape, max_px):
    return max(1, int(np.ceil(max(shape) / max_px)))


def _rgba8(a):
    return (np.clip(a, 0, 1) * 255).round().astype("uint8")


def _values(arr, k, decimals):
    """Int16 grid (little endian, base64), value = q / 10**decimals; -32768 = no data."""
    a = np.asarray(arr, dtype="float64")[::k, ::k]
    f = 10 ** int(decimals)
    q = np.where(np.isfinite(a), np.clip(np.round(a * f), -32767, 32767), -32768).astype("<i2")
    return {"cols": int(a.shape[1]), "rows": int(a.shape[0]), "dec": int(decimals),
            "b64": base64.b64encode(q.tobytes()).decode("ascii")}


def _legend_uri(cmap, norm, label, fmt, extend, ticks, rcfg):
    """Small colour scale image, drawn by the posters' own legend code."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from .legend import add_color_scale
    fig = plt.figure(figsize=(3.4, 0.62))
    fig.patch.set_alpha(0)
    kw = {"ticks": ticks} if ticks is not None else {}
    cb = add_color_scale(fig, cmap, norm, label, rcfg["title_color"], 0.62, 0.62,
                         width_frac=0.9, fmt=fmt, extend=extend, **kw)
    cb.ax.set_position([0.05, 0.28, 0.9, 0.2])
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, transparent=True)
    plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


# ---------- views and layers ----------

def _frame(grid):
    left, right, bottom, top = grid.extent
    return left, top, right - left, top - bottom


def _view(ctx, vid, label, grid, hill, rcfg, places_xy=(), lines=(), box=None):
    w = ctx["web"]
    if vid in w["views"]:
        return w["views"][vid]
    vc = w["cfg"]
    left, top, fw, fh = _frame(grid)
    k = _stride(grid.shape, int(vc["max_px"]))
    relief = None
    if hill is not None and rcfg.get("hillshade_alpha", 0) > 0:
        relief = _img_uri(_rgba8(relief_rgba(hill[::k, ::k], float(rcfg["hillshade_alpha"]),
                                             float(rcfg.get("light_altitude_deg", 45)))), vc)
    rivers = []
    tol = grid.cell_m * k
    if lines:
        import shapely                # only when there are lines (the drought series has none)
        frame = shapely.box(left, top - fh, left + fw, top)
    for xy, wpt in lines:
        # cut at the map frame: lines must not run over the title or past the edges
        g = shapely.simplify(shapely.LineString(xy), tol).intersection(frame)
        for part in getattr(g, "geoms", [g]):
            if part.is_empty or part.geom_type != "LineString":
                continue
            c = np.asarray(part.coords)
            if len(c) < 2:
                continue
            pts = " L".join(f"{x - left:.0f} {top - y:.0f}" for x, y in c)
            rivers.append({"d": "M" + pts, "w": round(float(wpt), 2)})
    places = [{"x": round(x - left, 1), "y": round(top - y, 1), "n": str(n)} for x, y, n in places_xy]
    b = None
    if box is not None:
        bl, br, bb, bt = box
        b = {"x": round(bl - left, 1), "y": round(top - bt, 1), "w": round(br - bl, 1),
             "h": round(bt - bb, 1)}
    v = {"id": vid, "label": label, "frame": {"w": round(fw, 1), "h": round(fh, 1)},
         "k": k, "kv": _stride(grid.shape, int(vc["value_px"])), "shape": list(grid.shape),
         "relief": relief, "rivers": rivers, "places": places, "box": b, "layers": []}
    w["views"][vid] = v
    w["order"].append(vid)
    return v


def add_layer(ctx, cfg, view, layer):
    """view: {id, label, grid, hill, places, lines, box}.
    layer: {id, label, subtitle, data + cmap + norm (or rgba), mask_color, legend:
            {label, fmt, extend, ticks}, reads: [{tpl, data, dec, sign}], summary, credits,
            chart}.
    chart (drawn in the side panel as SVG), one of:
      {"type": "lollipop", "title", "ylabel", "labels", "target": [..], "normal": [..],
       "colors": [hex per target], "names": [target name, normal name], "normal_style": "bar"|"ring"}
      {"type": "bars", "title", "ylabel", "labels", "values", "colors", "value_fmt": "{v}%",
       "label_every": 1}
      {"type": "box", "title", "ylabel", "labels", "boxes": [[low, q1, median, q3, high]],
       "colors": [hex per box] (optional), "points": [..] (optional, e.g. this year),
       "point_colors": [..], "names": [points name, boxes name], "note": "whiskers ..."}
    rgba layers: prescaled = already at the view's image size; first = put before the others.
    tpl: text with {v} for the value, e.g. "{v} m above the nearest river";
    sign: show + before positive values (for differences)."""
    if not ctx.get("web"):
        return
    rcfg = cfg["render"]
    v = _view(ctx, view["id"], view["label"], view["grid"], view.get("hill"), rcfg,
              view.get("places", ()), view.get("lines", ()), view.get("box"))
    k, kv = v["k"], v["kv"]
    if layer.get("rgba") is not None:
        img = np.asarray(layer["rgba"])
        if not layer.get("prescaled"):          # prescaled: already drawn at the view's size
            img = img[::k, ::k]
        rgba = _rgba8(img)
    else:
        d = np.asarray(layer["data"], dtype="float64")[::k, ::k]
        rgba = layer["cmap"](layer["norm"](np.ma.masked_invalid(d)))
        rgba[~np.isfinite(d)] = (0, 0, 0, 0)
        mc = layer.get("mask_color")
        if mc is not None:
            m = np.asarray(mc[0], bool)[::k, ::k]
            rgba[m] = to_rgba(mc[1])
        rgba = _rgba8(rgba)
    lg = layer.get("legend")
    legend = None
    if lg and layer.get("cmap") is not None:
        legend = _legend_uri(layer["cmap"], layer["norm"], lg["label"], lg.get("fmt", "{:,.0f}"),
                             lg.get("extend", "both"), lg.get("ticks"), rcfg)
    reads = [{"tpl": r["tpl"], "sign": bool(r.get("sign", False)),
              "grid": _values(r["data"], kv, r.get("dec", 0))}
             for r in layer.get("reads", [])]
    (v["layers"].insert if layer.get("first") else lambda _i, x: v["layers"].append(x))(0, {
                        "id": layer["id"], "label": layer["label"],
                        "subtitle": layer.get("subtitle", ""), "img": _img_uri(rgba, ctx["web"]["cfg"]),
                        "legend": legend, "key": layer.get("key"), "reads": reads,
                        "summary": layer.get("summary", ""), "chart": _chart(layer.get("chart")),
                        "credits": " ".join(str(layer.get("credits", "")).split())})


def _chart(c):
    """Chart spec with plain numbers (NaN -> null) and hex colours, or None."""
    if not c:
        return None
    from matplotlib.colors import to_hex

    def num(v):
        v = float(v)
        return round(v, 3) if np.isfinite(v) else None
    out = {k: c[k] for k in ("type", "title", "ylabel", "value_fmt", "normal_style", "names",
                             "label_every", "note") if k in c}
    out["labels"] = [str(x) for x in c["labels"]]
    for k in ("target", "normal", "values", "points"):
        if k in c:
            out[k] = [num(v) for v in c[k]]
    if "boxes" in c:
        out["boxes"] = [None if b is None or not np.all(np.isfinite(b)) else [num(v) for v in b]
                        for b in c["boxes"]]
    for k in ("colors", "point_colors"):
        if k in c:
            out[k] = [to_hex(col) for col in c[k]]
    return out


# ---------- page ----------

def _ui_colors(bg, text):
    """Panel and line colours that suit the poster background (dark or light)."""
    def rgb(h):
        return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    b, t = rgb(bg), rgb(text)
    lum = 0.2126 * b[0] + 0.7152 * b[1] + 0.0722 * b[2]
    target, kk = ([0, 0, 0], 0.2) if lum < 0.5 else (t, 0.07)
    panel = [b[i] * (1 - kk) + target[i] * kk for i in range(3)]
    return {"panel": "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in panel),
            "line": "rgba(%d,%d,%d,.22)" % tuple(int(round(c * 255)) for c in t)}


DOI_RE = r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$"


def _signature(cfg):
    from . import signature
    return signature.viewer_data(cfg["render"]["title_color"])


def citation(cfg):
    """{'text', 'doi'} from the repository's CITATION.cff, or None if there is none.
    e.g. 'Yanira A Rivera (2026). SDG13-HND-FLOOD ... (version 0.6.0) [Software].'"""
    import re
    import yaml
    path = Path(cfg["_project_root"]) / "CITATION.cff"
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as f:
        cit = yaml.safe_load(f) or {}
    names = [" ".join(x for x in (a.get("given-names"), a.get("family-names")) if x)
             or a.get("name", "") for a in cit.get("authors", [])]
    names = [n for n in names if n]
    who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""
    year = str(cit.get("date-released") or "")[:4]
    text = (f"{who} ({year}). " if who else "") + f"{cit.get('title', '')}"
    if cit.get("version"):
        text += f" (version {cit['version']})"
    text += " [Software]."
    doi = str(cit.get("doi") or "").strip()
    return {"text": " ".join(text.split()), "doi": doi if re.match(DOI_RE, doi) else ""}


def build(cfg, ctx, run_dir, outputs, title, subtitle, series, locator_png=None):
    """Write <series>_<area>.html in the run folder; returns its path, or None."""
    w = ctx.get("web")
    if not w or not w["order"]:
        return None
    rcfg = cfg["render"]
    loc = None
    if locator_png and Path(locator_png).exists():
        im = Image.open(locator_png).convert("RGBA")
        im.thumbnail((640, 640))
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        loc = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    views = []
    for vid in w["order"]:
        v = {k: val for k, val in w["views"][vid].items() if k not in ("k", "kv", "shape")}
        views.append(v)
    data = {"title": title, "subtitle": subtitle, "series": series, "views": views,
            "locator": loc, "cite": citation(cfg), "signature": _signature(cfg),
            "colors": {"bg": rcfg["background"], "text": rcfg["title_color"],
                       "river": rcfg.get("river_color", "#9fd3e6"),
                       **_ui_colors(rcfg["background"], rcfg["title_color"])},
            "files": [Path(o).name for o in outputs if not str(o).endswith(".html")]}
    html = TEMPLATE.read_text(encoding="utf-8")
    # hashes come from the template itself, before any data goes in, so no text in the
    # data (a place name, a title, a credit) can change what the policy allows
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    style = html.split("<style>", 1)[1].split("</style>", 1)[0]
    # every < > & in the data is written as a \\u escape: the JSON block can never be
    # closed or confused by its contents, and JSON.parse gives the same text back
    payload = (json.dumps(data, ensure_ascii=False, separators=(",", ":"))
               .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    html = html.replace("__DATA__", payload)

    def sha(s):
        return "sha256-" + base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode()

    csp = (f"default-src 'none'; img-src data:; style-src '{sha(style)}'; "
           f"script-src '{sha(script)}'; base-uri 'none'; form-action 'none'")
    out = Path(run_dir) / f"{series}_{ctx['area']['area_id']}.html"
    out.write_text(html.replace("__CSP__", csp), encoding="utf-8")
    return str(out)


def box_stats(values, whiskers=(5, 95)):
    """[low, q1, median, q3, high] of the finite values (whiskers as percentiles), or None."""
    v = np.asarray(values, dtype="float64")
    v = v[np.isfinite(v)]
    if not v.size:
        return None
    return [float(x) for x in np.percentile(v, [whiskers[0], 25, 50, 75, whiskers[1]])]
