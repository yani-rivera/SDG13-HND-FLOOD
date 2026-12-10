"""Interactive page for the floor-height map: floor_<area>.html, one self-contained file.

People move the freeboard and switch the low-land rule on or off, and the map, the areas
and the reading under the finger change at once. The page carries, per cell, the deepest
water estimated across the storms, the storm it came from and the height above the nearest
river (small byte grids), and recomputes the recommendation in the browser with the same
rule as floor.recommend.

Same rules as the viewer (web.py): nothing loaded from the internet, a Content-Security-
Policy with hashes for the page's own script and style, all text set with textContent.
"""

import base64
import hashlib
import io
import json
import math
from pathlib import Path

import numpy as np
from matplotlib.colors import to_rgba
from PIL import Image, ImageDraw

from .render import relief_for

TEMPLATE = Path(__file__).with_name("floor_template.html")
DEPTH_STEP, HAND_STEP = 0.05, 0.1           # metres per byte step (254 steps; 255 = none)


def _blocks(a, k, fill):
    """Pad to a multiple of k and reshape into (rows, k, cols, k) blocks."""
    h, w = a.shape
    H, W = math.ceil(h / k) * k, math.ceil(w / k) * k
    p = np.full((H, W), fill, dtype=a.dtype)
    p[:h, :w] = a
    return p.reshape(H // k, k, W // k, k)


def reduce_grids(maxdep, which, hand, water, k):
    """Coarser grids for the page, kept on the safe side: the deepest water in each block,
    the storm that gave it, the lowest height above a river, water where most of it is."""
    if k == 1:
        return maxdep, which, hand, water
    d = _blocks(np.where(np.isfinite(maxdep), maxdep, -1.0).astype("float32"), k, -1.0)
    flat = d.transpose(0, 2, 1, 3).reshape(d.shape[0], d.shape[2], k * k)
    idx = flat.argmax(axis=2)
    dmax = np.take_along_axis(flat, idx[..., None], axis=2)[..., 0]
    wb = _blocks(which.astype("int16"), k, -1).transpose(0, 2, 1, 3).reshape(flat.shape)
    wmax = np.take_along_axis(wb, idx[..., None], axis=2)[..., 0]
    h = _blocks(np.where(np.isfinite(hand), hand, np.inf).astype("float32"), k, np.inf)
    hmin = h.min(axis=(1, 3))
    wt = _blocks(water.astype("float32"), k, 1.0).mean(axis=(1, 3)) > 0.5
    return (np.where(dmax >= 0, dmax, np.nan), np.where(dmax >= 0, wmax, -1),
            np.where(np.isfinite(hmin), hmin, np.nan), wt)


def _b64(a):
    return base64.b64encode(np.ascontiguousarray(a, dtype="uint8").tobytes()).decode("ascii")


def _u8(v, step):
    return np.where(np.isfinite(v), np.clip(np.round(v / step), 0, 254), 255).astype("uint8")


def background(ctx, cfg, shape):
    """Relief over a plain land colour, water in the sea colour, rivers on top, at the page size."""
    rc = cfg["render"]
    grid, hill = ctx["grid"], ctx["hill"]
    named = (cfg.get("_theme") or {}).get("name")     # a theme: its map ground; else as before
    land = np.array(to_rgba(rc.get("map_base") if named else "#f4efe2"), "float32")
    img = np.ones(grid.shape + (4,), "float32") * land
    rel = relief_for(hill, rc)
    a = rel[..., 3:4]
    img[..., :3] = img[..., :3] * (1 - a) + rel[..., :3] * a
    from .series import hand_fields
    water = hand_fields(cfg, ctx)["sea"]
    img[water] = to_rgba(rc["sea_color"])
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype("uint8"), "RGBA")
    im = im.resize((shape[1], shape[0]), Image.LANCZOS)
    lines = ctx.get("rivers")
    if lines:
        from .series import _lines
        drw = ImageDraw.Draw(im)
        left, right, bottom, top = grid.extent
        sx, sy = shape[1] / (right - left), shape[0] / (top - bottom)
        col = tuple(int(c * 255) for c in to_rgba(rc.get("river_color", "#9fd3e6")))
        for xy, wpt in _lines(ctx, cfg):
            pts = [((x - left) * sx, (top - y) * sy) for x, y in np.asarray(xy)]
            if len(pts) > 1:
                drw.line(pts, fill=col, width=max(1, int(round(wpt * 0.9))))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "WEBP", quality=82)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def write_page(data, out):
    """Fill the template with data ({areas: [...], cite, signature, ui}) under a CSP whose
    hashes come from the template alone, so no text in the data can widen what it allows."""
    html = TEMPLATE.read_text(encoding="utf-8")
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    style = html.split("<style>", 1)[1].split("</style>", 1)[0]
    payload = (json.dumps(data, ensure_ascii=False, separators=(",", ":"))
               .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))

    def sha(s):
        return "sha256-" + base64.b64encode(hashlib.sha256(s.encode("utf-8")).digest()).decode()
    csp = (f"default-src 'none'; img-src data:; style-src '{sha(style)}'; "
           f"script-src '{sha(script)}'; base-uri 'none'; form-action 'none'")
    Path(out).write_text(html.replace("__DATA__", payload).replace("__CSP__", csp),
                         encoding="utf-8")
    return str(out)


def read_page(path):
    """The data of a floor page written by write_page."""
    html = Path(path).read_text(encoding="utf-8")
    tag = '<script type="application/json" id="data">'
    if tag not in html:
        raise ValueError(f"{Path(path).name} is not a floor-height page")
    return json.loads(html.split(tag, 1)[1].split("</script>", 1)[0])


def build_page(cfg, ctx, run_dir, f, maxdep, which, names, hand, water, labels, credits=""):
    from . import web
    from .series import _places_xy
    grid, area = ctx["grid"], ctx["area"]
    ic = f["interactive"]
    k = max(1, math.ceil(max(grid.shape) / int(ic["max_px"])))
    d, w, h, wt = reduce_grids(maxdep, which, hand, water, k)
    H, W = d.shape
    left, right, bottom, top = grid.extent
    places = []
    for x, y, name in _places_xy(grid, ctx["places"]):
        places.append({"name": str(name), "x": (x - left) / (right - left),
                       "y": (top - y) / (top - bottom)})
    rc = cfg["render"]
    one = {
        "id": area["area_id"], "title": area["title"],
        "subtitle": f"{area['subtitle']} · {f['label']}",
        "note": f["note"], "credit": f["credit"], "credits": " ".join(str(credits).split()),
        "w": W, "h": H, "width_km": (right - left) / 1000, "cell_km2": (grid.cell_m * k) ** 2 / 1e6,
        "depth": _b64(_u8(d, DEPTH_STEP)), "hand": _b64(_u8(h, HAND_STEP)),
        "which": _b64(np.where(w >= 0, w, 255).astype("uint8")), "water": _b64(wt.astype("uint8")),
        "depth_step": DEPTH_STEP, "hand_step": HAND_STEP, "events": [str(n) for n in names],
        "freeboard": float(f["freeboard_m"]), "fb_range": [float(v) for v in ic["freeboard_range_m"]],
        "fb_step": float(ic["step_m"]), "hand_rule": [[float(a), float(b)] for a, b in f["hand_rule"]],
        "edges": [float(v) for v in f["class_edges_m"]], "labels": labels,
        "colors": list(f["colors"]), "bg": background(ctx, cfg, (H, W)), "places": places}
    data = {"areas": [one], "cite": web.citation(cfg), "signature": web._signature(cfg),
            "ui": {"bg": rc["background"], "text": rc["title_color"],
                   **web._ui_colors(rc["background"], rc["title_color"])}}
    out = Path(run_dir) / f"floor_{area['area_id']}.html"
    write_page(data, out)
    return str(out)
