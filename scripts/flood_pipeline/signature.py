"""Signature on every poster and viewer: the same module in SDG11-TANAKA-STYLE,
SDG13-HND-DROUGHT and SDG13-HND-FLOOD.

A short line (and, optionally, a small logo) that travels with the map:
  - in the poster footer, under the credits;
  - inside the map frame, in a corner, so it survives when a screenshot is cropped;
  - in the corner of the viewer's map.

Config (`render.signature`, every key optional):
  show: true
  text:                  # default: "Map: <author> · ORCID <id>" from CITATION.cff
  footer: true           # line in the poster footer
  corner: bottom-right   # mark inside the map: bottom-right | bottom-left | top-right |
                         #   top-left | none
  opacity: 0.6
  size_pt: 7
  logo:                  # optional PNG (e.g. a monogram), drawn before the text
  logo_height_in: 0.3
  logo_tint: none        # none = keep the logo's colours | auto = the poster's text colour
                         #   (for a one-colour logo: cream on dark posters, ink on light) |
                         #   a colour, e.g. "#f4f1e8"
  viewer: true           # mark on the viewer's map
"""

import base64
from pathlib import Path

CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left", "none")
DEFAULTS = {"show": True, "text": None, "footer": True, "corner": "bottom-right",
            "opacity": 0.6, "size_pt": 7.0, "logo": None, "logo_height_in": 0.3,
            "logo_tint": "none", "viewer": True}
CURRENT = None          # set once per run by configure(); read by the poster and viewer code


def _author_line(root):
    import yaml
    path = Path(root) / "CITATION.cff"
    if not path.exists():
        return ""
    with path.open(encoding="utf-8") as f:
        cit = yaml.safe_load(f) or {}
    a = (cit.get("authors") or [{}])[0]
    name = " ".join(x for x in (a.get("given-names"), a.get("family-names")) if x) or a.get("name", "")
    orcid = str(a.get("orcid") or "").rstrip("/").split("/")[-1]
    return "Map: " + name + (f" · ORCID {orcid}" if orcid else "") if name else ""


def _logo_image(sc, color):
    """The logo as an RGBA float array, tinted if logo_tint asks for it."""
    import matplotlib.image as mpimg
    import numpy as np
    from matplotlib.colors import to_rgb
    img = mpimg.imread(sc["_logo"])
    if img.dtype != np.float32 and img.max() > 1:
        img = img / 255.0
    if img.ndim == 2:
        img = np.dstack([img, img, img, np.ones_like(img)])
    elif img.shape[2] == 3:
        img = np.dstack([img, np.ones(img.shape[:2])])
    tint = str(sc.get("logo_tint") or "none").lower()
    if tint != "none":
        rgb = to_rgb(color if tint == "auto" else sc["logo_tint"])
        img = img.copy()
        img[..., :3] = rgb
    return img


def configure(cfg):
    """Read render.signature, fill the defaults, check it, and make it CURRENT."""
    global CURRENT
    sc = {**DEFAULTS, **((cfg.get("render") or {}).get("signature") or {})}
    if sc["corner"] not in CORNERS:
        raise ValueError(f"render.signature.corner {sc['corner']!r}: choose from {list(CORNERS)}")
    if not sc.get("text"):
        sc["text"] = _author_line(cfg["_project_root"])
    sc["text"] = " ".join(str(sc["text"] or "").split())
    sc["_logo"] = None
    if sc.get("logo"):
        p = Path(sc["logo"])
        p = p if p.is_absolute() else Path(cfg["_project_root"]) / p
        if not p.exists() or p.suffix.lower() != ".png":
            raise ValueError(f"render.signature.logo: a PNG file is needed, not found: {p}")
        sc["_logo"] = str(p)
    if not sc["show"] or not (sc["text"] or sc["_logo"]):
        sc["show"] = False
    CURRENT = sc
    return sc


def draw_footer(fig, color, fig_h, x=0.02, y_in=0.13):
    """Signature line in the poster footer (under the credits)."""
    sc = CURRENT
    if not sc or not sc["show"] or not sc["footer"] or not sc["text"]:
        return
    fig.text(x, y_in / fig_h, sc["text"], ha="left", va="center", color=color,
             fontsize=max(5.5, sc["size_pt"] - 0.5), alpha=0.8, gid="signature_footer")


def draw_corner(ax, color, halo):
    """Signature mark inside the map frame, in the configured corner."""
    sc = CURRENT
    if not sc or not sc["show"] or sc["corner"] == "none":
        return
    from matplotlib import patheffects
    right = "right" in sc["corner"]
    top = "top" in sc["corner"]
    x, y = (0.985 if right else 0.015), (0.985 if top else 0.015)
    ha, va = ("right" if right else "left"), ("top" if top else "bottom")
    if sc["text"]:
        ax.text(x, y, sc["text"], transform=ax.transAxes, ha=ha, va=va, color=color,
                fontsize=sc["size_pt"], alpha=sc["opacity"], zorder=9, gid="signature",
                path_effects=[patheffects.withStroke(linewidth=2.2, foreground=halo)])
    if sc["_logo"]:
        from matplotlib.offsetbox import AnnotationBbox, OffsetImage
        img = _logo_image(sc, color)
        fig = ax.figure
        zoom = sc["logo_height_in"] * fig.dpi / img.shape[0]
        # logo just above (bottom corners) or below (top corners) the text line
        dy = (sc["size_pt"] / 72 + 0.06) / (ax.get_position().height * fig.get_figheight())
        ab = AnnotationBbox(OffsetImage(img, zoom=zoom, alpha=sc["opacity"]),
                            (x, y - dy if top else y + dy), xycoords="axes fraction",
                            box_alignment=(1 if right else 0, 1 if top else 0), frameon=False,
                            zorder=9)
        ab.set_gid("signature_logo")
        ax.add_artist(ab)


def viewer_data(color="#f4f1e8"):
    """{'text', 'logo' (data URI or None), 'opacity'} for the viewer, or None.
    color: the viewer's text colour, for logo_tint: auto."""
    sc = CURRENT
    if not sc or not sc["show"] or not sc["viewer"]:
        return None
    logo = None
    if sc["_logo"]:
        import io
        import numpy as np
        from PIL import Image
        im = Image.fromarray((np.clip(_logo_image(sc, color), 0, 1) * 255).astype("uint8"), "RGBA")
        im.thumbnail((240, 120))
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        logo = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    return {"text": sc["text"], "logo": logo, "opacity": float(sc["opacity"]),
            "corner": sc["corner"] if sc["corner"] != "none" else "bottom-right"}
