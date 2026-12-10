"""Make a config for a valley from config/template.yaml, with no copy-and-paste.

    python scripts/new_config.py SULA
    python scripts/new_config.py AGUAN --dem copernicus
    python scripts/new_config.py LEAN --events ETA,IOTA --year 2020 \
        --image-dates 2020-11-20 2020-12-31

The valley and its region must already be rows in catalogs/areas.csv (region id defaults to
<AREA>_REGION). Writes config/<area>.yaml (lower case), checks it the way a run would, and for
FABDEM prints the tiles to download. Shared settings live in the template: change them there.
Works on Windows, macOS and Linux.
"""

import argparse
import csv
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from flood_pipeline.config import ID_RE, check_dem, check_text  # noqa: E402

COPERNICUS_CREDIT = ("Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space "
                     "GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA.")
FABDEM_CREDIT = ("FABDEM V1-2 (Hawker et al. 2022, doi:10.1088/1748-9326/ac4d4f), University of "
                 "Bristol and Fathom, CC BY-NC-SA 4.0; made from " + COPERNICUS_CREDIT)
COPERNICUS_URL = ("https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{lat}_00_{lon}"
                  "_00_DEM/Copernicus_DSM_COG_10_{lat}_00_{lon}_00_DEM.tif")
SOURCES = {
    "bristol": ("FABDEM V1-2 (Forest And Buildings removed Copernicus DEM)",
                "https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn"),
    "mirror": ("FABDEM V1-2 (Forest And Buildings removed Copernicus DEM), mirror of the "
               "University of Bristol release",
               "https://huggingface.co/datasets/pavelzaitsau/fabdem-v12"),
}
DEM = {
    "fabdem": {"name": "FABDEM (bare earth)", "license": "CC BY-NC-SA 4.0",
               "elevation": "Height above sea level: FABDEM V1-2 (bare earth).",
               "hand": "Height above the nearest river: computed from FABDEM V1-2 (HAND method)."},
    "copernicus": {"name": "Copernicus GLO-30 (surface model)", "license": "CC BY 4.0",
                   "elevation": "Height above sea level: Copernicus DEM GLO-30.",
                   "hand": "Height above the nearest river: computed from Copernicus DEM "
                           "GLO-30 (HAND method)."},
}


# ---------- catalogs ----------

def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        check_text(r, path.name)
    return rows


def area_row(rows, area_id):
    for r in rows:
        if r["area_id"] == area_id:
            return r
    raise SystemExit(f"{area_id} is not in catalogs/areas.csv; add its row first "
                     "(edit in a UTF-8 editor, not Excel).")


def tiles_for(*boxes):
    """FABDEM / Copernicus 1x1 degree tile names covering the boxes (named by SW corner)."""
    out = []
    for b in boxes:
        w, s, e, n = (float(b[k]) for k in ("west", "south", "east", "north"))
        for lat in range(math.floor(s), math.ceil(n)):
            for lon in range(math.floor(w), math.ceil(e)):
                t = (f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}"
                     f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}")
                if t not in out:
                    out.append(t)
    return out


def fabdem_record(tiles):
    """(obtained date, source key) from data/local/fabdem/download_record.csv, if every tile
    is listed there; else (None, None)."""
    rec = ROOT / "data" / "local" / "fabdem" / "download_record.csv"
    if not rec.exists():
        return None, None
    rows = {r["file"].split("_FABDEM")[0]: r for r in read_csv(rec)}
    if not all(t in rows for t in tiles):
        return None, None
    used = [rows[t] for t in tiles]
    obtained = max(r["downloaded"][:10] for r in used)
    src = "mirror" if any("huggingface" in r["source_url"] for r in used) else "bristol"
    return obtained, src


# ---------- the dem block ----------

def dem_block(kind, tiles, obtained, src):
    common = (f"  local_path: data/raw/dem.tif\n"
              f"  copernicus_url_template: \"{COPERNICUS_URL}\"\n"
              f"  cache_dir: data/raw/dem\n"
              f"  region_resolution_m: 250    # grid of the rain and storm maps\n")
    head = "dem:\n  # Relief for the hillshade under every map, for the valley-floor mask and for HAND.\n"
    if kind == "copernicus":
        return (head + "  source: copernicus          # copernicus | fabdem | local\n" + common
                + f"  credit: \"{COPERNICUS_CREDIT}\"\n")
    name, url = SOURCES[src or "mirror"]
    when = obtained or ""
    note = "" if obtained else "      # FILL IN: the date you downloaded the tiles"
    return (head
            + "  source: fabdem              # copernicus | fabdem | local\n"
            + "  fabdem_dir: data/local/fabdem   # the .zip as downloaded, or the unzipped .tif tiles\n"
            + "  fabdem_version: V1-2\n"
            + f"  # tiles: {' '.join(tiles)}  (python scripts/get_fabdem.py {' '.join(tiles)})\n"
            + "  origin:                     # REQUIRED for fabdem and local\n"
            + f"    name: {name}\n    url: {url}\n    obtained: {when}{note}\n"
            + "    license: CC BY-NC-SA 4.0\n"
            + common + f"  credit: \"{FABDEM_CREDIT}\"\n")


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("area_id", help="valley id in catalogs/areas.csv, e.g. SULA")
    ap.add_argument("--region", help="region id (default: <AREA>_REGION)")
    ap.add_argument("--dem", choices=sorted(DEM), default="fabdem")
    ap.add_argument("--events", default="ETA,IOTA", help="event ids, comma-separated")
    ap.add_argument("--year", type=int, default=2020, help="target year of the rain map")
    ap.add_argument("--image-dates", nargs=2, default=["2020-11-20", "2020-12-31"],
                    metavar=("FROM", "TO"))
    ap.add_argument("--out", help="output path (default: config/<area>.yaml)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing config")
    a = ap.parse_args()

    area_id, region_id = a.area_id, a.region or f"{a.area_id}_REGION"
    for v in (area_id, region_id):
        if not ID_RE.match(v):
            sys.exit(f"{v!r}: use only letters, digits, - and _")
    areas = read_csv(ROOT / "catalogs" / "areas.csv")
    area, region = area_row(areas, area_id), area_row(areas, region_id)
    events = [e.strip() for e in a.events.split(",") if e.strip()]
    ev_path = ROOT / "catalogs" / "events.csv"
    if ev_path.exists():
        known = {r["event_id"] for r in read_csv(ev_path)}
        missing = [e for e in events if e not in known]
        if missing:
            sys.exit(f"events not in catalogs/events.csv: {', '.join(missing)}")
    for d in a.image_dates:
        date.fromisoformat(d)

    tiles = tiles_for(area, region)
    obtained, src = fabdem_record(tiles) if a.dem == "fabdem" else (None, None)
    d = DEM[a.dem]
    text = (ROOT / "config" / "template.yaml").read_text(encoding="utf-8")
    text = text.split("\n", 4)[4] if text.startswith("# TEMPLATE") else text   # drop the note
    fills = {"AREA_ID": area_id, "REGION_ID": region_id, "VALLEY": area["title"],
             "DEM_NAME": d["name"], "MADE": date.today().isoformat(),
             "DEM_BLOCK": dem_block(a.dem, tiles, obtained, src).rstrip("\n"),
             "ELEVATION_CREDIT": d["elevation"], "HAND_CREDIT": d["hand"],
             "MAP_LICENSE": d["license"], "EVENT_IDS": ", ".join(events), "YEAR": str(a.year),
             "IMAGE_FROM": a.image_dates[0], "IMAGE_TO": a.image_dates[1]}
    for k, v in fills.items():
        text = text.replace("{{" + k + "}}", v)
    if "{{" in text:
        sys.exit("template has a field this script does not fill: "
                 + text[text.index("{{"):text.index("}}", text.index("{{")) + 2])

    # check it the way a run would: one copy of each key, clean text, DEM and licence
    import yaml
    from flood_pipeline.config import _UniqueKeyLoader
    cfg = yaml.load(text, Loader=_UniqueKeyLoader)
    check_text(cfg, "new config")
    if obtained or a.dem == "copernicus":
        check_dem(cfg)

    out = Path(a.out) if a.out else ROOT / "config" / f"{area_id.lower()}.yaml"
    if out.exists() and not a.force:
        sys.exit(f"{out} exists; use --force to replace it, or --out for another name")
    out.write_text(text, encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out} "
          f"({area['title']}, {d['name']}, maps {d['license']})")
    if a.dem == "fabdem":
        if obtained:
            print(f"  FABDEM tiles all downloaded ({src}, {obtained}).")
        else:
            print(f"  FABDEM tiles needed: {' '.join(tiles)}\n"
                  f"    python scripts/get_fabdem.py {' '.join(tiles)}\n"
                  "  then run this again with --force (it fills in dem.origin.obtained).")
    print(f"  python scripts/run.py --config {out.relative_to(ROOT).as_posix() if out.is_relative_to(ROOT) else out} --only hand")


if __name__ == "__main__":
    main()
