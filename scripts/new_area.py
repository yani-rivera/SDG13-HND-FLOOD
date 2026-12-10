"""Add an area (a box) to catalogs/areas.csv from the extent of a vector layer, e.g. the area
of interest of a Copernicus EMS product, so a close-up map fits what was mapped.

    python scripts/new_area.py CHOLOMA --title "CHOLOMA" --subtitle "Cortés" \
        --from data/local/flood/EMSR778_AOI10_DEL_PRODUCT_v1 --match "*areaOfInterestA*.shp"

Then make its config with the region of the valley it sits in:

    python scripts/new_config.py CHOLOMA --region SULA_REGION

The box is the layer's extent plus --pad (share of its size, default 0.08) on each side.
The UTM zone comes from the box centre. Never overwrites an existing area_id.
Works on Windows, macOS and Linux.
"""

import argparse
import csv
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from flood_pipeline.config import ID_RE, check_text  # noqa: E402
from flood_pipeline.depth import _vector_paths  # noqa: E402


def layer_bounds(paths):
    """(west, south, east, north) in lon/lat of all features in the files."""
    import pyogrio
    import shapely
    from rasterio.warp import transform_bounds
    w = s = float("inf")
    e = n = float("-inf")
    for p in paths:
        meta, _, wkb, _ = pyogrio.raw.read(p)
        geoms = shapely.from_wkb(wkb)
        if not len(geoms):
            continue
        b = shapely.total_bounds(geoms)
        crs = meta.get("crs") or "EPSG:4326"
        if str(crs).upper() not in ("EPSG:4326", "OGC:CRS84"):
            b = transform_bounds(crs, "EPSG:4326", *b)
        w, s, e, n = min(w, b[0]), min(s, b[1]), max(e, b[2]), max(n, b[3])
    if w == float("inf"):
        raise SystemExit("the layer has no features")
    return w, s, e, n


def utm_epsg(lon, lat):
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("area_id", help="new id, e.g. CHOLOMA")
    ap.add_argument("--title", required=True, help="poster title, e.g. CHOLOMA")
    ap.add_argument("--subtitle", required=True, help="e.g. Cortés")
    ap.add_argument("--from", dest="src", required=True,
                    help="vector file, .zip package or unzipped folder")
    ap.add_argument("--match", help="file pattern inside a .zip or folder, "
                                    "e.g. '*areaOfInterestA*.shp'")
    ap.add_argument("--pad", type=float, default=0.08, help="margin, share of the box size")
    ap.add_argument("--floor-max", type=float, help="valley floor: ground at or below (m)")
    ap.add_argument("--hand-note", default="", help="optional note for the HAND map")
    a = ap.parse_args()

    if not ID_RE.match(a.area_id):
        sys.exit(f"{a.area_id!r}: use only letters, digits, - and _")
    try:
        for label, text in (("title", a.title), ("subtitle", a.subtitle),
                            ("hand-note", a.hand_note)):
            check_text(text, f"--{label}")
    except ValueError as err:
        sys.exit(str(err))
    src = Path(a.src) if Path(a.src).is_absolute() else ROOT / a.src
    if not src.exists():
        sys.exit(f"not found: {src}")
    paths = _vector_paths(src, a.match)
    if not paths:
        sys.exit(f"nothing in {src.name} matches {a.match!r}")

    w, s, e, n = layer_bounds(paths)
    dx, dy = (e - w) * a.pad, (n - s) * a.pad
    w, s, e, n = w - dx, s - dy, e + dx, n + dy
    epsg = utm_epsg((w + e) / 2, (s + n) / 2)

    cat = ROOT / "catalogs" / "areas.csv"
    with open(cat, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    if any(r["area_id"] == a.area_id for r in rows):
        sys.exit(f"{a.area_id} is already in catalogs/areas.csv; choose another id")
    row = {k: "" for k in fields}
    row.update({"area_id": a.area_id, "title": a.title, "subtitle": a.subtitle,
                "west": f"{w:.4f}", "south": f"{s:.4f}", "east": f"{e:.4f}", "north": f"{n:.4f}",
                "utm_epsg": str(epsg),
                "floor_max_m": "" if a.floor_max is None else f"{a.floor_max:g}"})
    if "hand_note" in fields:
        row["hand_note"] = a.hand_note
    raw = cat.read_bytes()
    with open(cat, "a", encoding="utf-8-sig" if not raw else "utf-8", newline="") as f:
        if raw and not raw.endswith(b"\n"):        # last row had no line break
            f.write("\r\n")
        csv.DictWriter(f, fieldnames=fields).writerow(row)
    km_w = (e - w) * 111.32 * math.cos(math.radians((s + n) / 2))
    km_h = (n - s) * 110.57
    print(f"Added {a.area_id} to catalogs/areas.csv: W {w:.4f} S {s:.4f} E {e:.4f} N {n:.4f} "
          f"(about {km_w:.0f} x {km_h:.0f} km), EPSG:{epsg}; box from "
          f"{', '.join(Path(p).name for p in paths)}")


if __name__ == "__main__":
    main()
