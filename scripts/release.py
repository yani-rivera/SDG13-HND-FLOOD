"""Make one data pack (a .zip) per area from its newest run, ready for Zenodo.

    python scripts/release.py SULA CHOLOMA AGUAN
    python scripts/release.py SULA --compact            # smaller GeoTIFFs (see below)
    python scripts/release.py SULA --product flood      # only the flood profile
    python scripts/release.py SULA --product floor      # only "Above the water" (floor, buildings)

Two products per area, each its own pack and Zenodo record (--product all makes both):
  flood  the flood profile: elevation, height above the river, rain, storms, observed water and
         its depth, comparisons, the viewer;
  floor  "Above the water": how high to build the floor, and the buildings (count, reported
         places, by municipality), with the interactive floor page.
Each takes the newest finished run that has its maps, so a run of --only floor counts.
Every file gets its own licence in the README and manifest: the maps carry
report.map_license (CC BY-NC-SA 4.0 with FABDEM), and tables of OpenStreetMap places stay
under the ODbL 1.0, as that licence asks.
    python scripts/release.py --runs output/SULA_20261210T060000Z

Each pack, SDG13-HND-FLOOD_<AREA>_v<version>.zip, holds the run's outputs (posters, GeoTIFFs,
CSVs, GeoPackage, interactive pages, run report, provenance.json) plus:
  README.md           what each file is (from OUTPUTS.md), how it was made, the inputs and
                      where they came from (with SHA-256), the licence and how to cite;
  manifest.csv        every file with its size and SHA-256 (utf-8-sig);
  CITATION.cff        the pack as a dataset (authors from the repository's CITATION.cff);
  config_used.yaml    the settings of the run.
Inputs (FABDEM, flood outlines, HydroRIVERS, CHIRPS, boundaries) are NOT copied: each has
its own licence and home; the README says where to get them, so anyone can rebuild the pack.
Next to each zip: zenodo_<AREA>.json, metadata ready to paste into a Zenodo upload.

--compact stores heights and depths as 16-bit integers with a scale (1 cm while values stay
under 327 m, else 10 cm or 1 m) and 0/1 bands as bytes, in Cloud-Optimized GeoTIFFs: much
smaller, and finer than the DEM's own accuracy. QGIS applies the scale itself; in Python,
multiply by the band's scale (rasterio: src.scales).

Works on Windows, macOS and Linux.
"""

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parent.parent
SERIES = "SDG13-HND-FLOOD"
LICENSES = {"CC BY 4.0": "cc-by-4.0", "CC BY-NC-SA 4.0": "cc-by-nc-sa-4.0",
            "CC BY-SA 4.0": "cc-by-sa-4.0", "CC BY-NC 4.0": "cc-by-nc-4.0"}
ODBL = "ODbL 1.0 (© OpenStreetMap contributors)"

# which files belong to which product (by name); shared files go in both
PRODUCTS = {
    "flood": {"prefixes": ("elevation_", "hand_", "rain_", "storm_", "image_", "depth_",
                           "compare_", "flood_"),
              "title": "flood profile",
              "about": "Flood profile of the valley: height and slope, height above the nearest "
                       "river, rain and storms, observed flood water and its estimated depth, "
                       "and how the storms compare.",
              "keywords": ["flood", "flood depth", "HAND", "height above nearest drainage",
                           "Copernicus EMS"]},
    "floor": {"prefixes": ("floor_", "buildings_"),
              "title": "Above the water, how high to build the floor",
              "about": "Above the water: how high to build the floor so it stays dry in floods "
                       "like the ones observed, and the buildings on that land: how many, which "
                       "reported places (schools, health centres, shelters...), and by "
                       "municipality, since municipalities set the building rules.",
              "keywords": ["flood", "floor height", "freeboard", "buildings", "OpenStreetMap",
                           "flood preparedness", "municipalities"]},
}
SHARED = ("locator_", "report_", "provenance")


def product_of(name):
    for k, p in PRODUCTS.items():
        if name.startswith(p["prefixes"]):
            return k
    return "shared" if name.startswith(SHARED) else None


def file_license(name, lic):
    """Per file: tables of OpenStreetMap places stay ODbL; the rest takes the maps' licence."""
    if re.match(r"buildings_.+_reported\.csv$", name) or re.match(r"buildings_.+\.gpkg$", name):
        return ODBL
    return lic


# ---------- finding the run ----------

def newest_run(area_id, product=None):
    """Newest output/<AREA>_<timestamp>/ that finished (has provenance.json) and, for a
    product, has at least one of its files."""
    runs = sorted(p for p in (ROOT / "output").glob(f"{area_id}_*")
                  if (p / "provenance.json").exists()
                  and re.fullmatch(rf"{re.escape(area_id)}_\d{{8}}T\d{{6}}Z", p.name))
    if product:
        runs = [r for r in runs if any(product_of(f.name) == product for f in r.iterdir())]
    if not runs:
        what = f" with {product} maps" if product else ""
        raise SystemExit(f"no finished run{what} for {area_id} in output/ (run the pipeline "
                         "first)")
    return runs[-1]


# ---------- describing files (from OUTPUTS.md, the shared contract) ----------

def descriptions():
    """[(regex, description)] from the tables of OUTPUTS.md: `hand_<area>.tif` etc."""
    out = []
    text = (ROOT / "OUTPUTS.md").read_text(encoding="utf-8") if (ROOT / "OUTPUTS.md").exists() else ""
    for line in text.splitlines():
        m = re.match(r"\|\s*(`[^|]+`)\s*\|\s*(.+?)\s*\|\s*$", line)
        if not m:
            continue
        desc = m.group(2)
        for pat in re.findall(r"`([^`]+)`", m.group(1)):
            parts = re.split(r"(<[a-z_]+>)", pat)      # <area>, <event>, <formats> ...
            rx = "".join(("[a-z]+" if x == "<formats>" else "[^/]+") if x.startswith("<")
                         else re.escape(x) for x in parts)
            literal = len(re.sub(r"<[a-z_]+>", "", pat))
            out.append((literal, re.compile(rf"^{rx}$"), desc))
    # the most specific pattern first: floor_<area>.html before <series>_<area>.html
    return [(rx, desc) for _, rx, desc in sorted(out, key=lambda t: -t[0])]


EXTRA = {"provenance.json": "full record of the run: settings, inputs with SHA-256, packages",
         "config_used.yaml": "the settings of this run", "manifest.csv": "this list",
         "CITATION.cff": "how to cite this data pack", "README.md": "start here"}


def describe(name, table):
    if name in EXTRA:                    # files of the pack itself
        return EXTRA[name]
    for rx, desc in table:
        if rx.match(name):
            return desc
    if name.startswith("report_") and name.endswith(".pdf"):
        return "run report: findings, inputs, settings, credits, how to cite, the posters"
    if name.startswith("locator_"):
        return "locator map: the area in Honduras"
    if name.startswith("flood_") and name.endswith(".html"):
        return "interactive viewer of all the maps of the run"
    return ""


# ---------- smaller GeoTIFFs ----------

def compact_tif(src_path):
    """Bytes of a compact copy: 0/1 bands as uint8, others as scaled int16; COG if possible."""
    import rasterio
    with rasterio.open(src_path) as src:
        bands = [src.read(i) for i in range(1, src.count + 1)]
        names = list(src.descriptions)
        prof = src.profile
    flags = all(np.isin(b[np.isfinite(b)], (0, 1)).all() for b in bands)
    tmp = io.BytesIO()
    from rasterio.io import MemoryFile
    if flags:
        dtype, nodata = "uint8", 255
        data = [np.where(np.isfinite(b), b, 255).astype("uint8") for b in bands]
        scales = [1.0] * len(bands)
    else:
        dtype, nodata, data, scales = "int16", -32768, [], []
        for b in bands:
            m = np.nanmax(np.abs(b)) if np.isfinite(b).any() else 0
            sc = next(s for s in (0.01, 0.1, 1.0, 10.0) if m / s < 32000)
            data.append(np.where(np.isfinite(b), np.round(b / sc), nodata).astype("int16"))
            scales.append(sc)
    with MemoryFile() as mem:
        driver = "COG"
        try:
            ds = mem.open(driver=driver, width=prof["width"], height=prof["height"],
                          count=len(data), dtype=dtype, crs=prof["crs"],
                          transform=prof["transform"], nodata=nodata, compress="deflate")
        except Exception:
            driver = "GTiff"
            ds = mem.open(driver=driver, width=prof["width"], height=prof["height"],
                          count=len(data), dtype=dtype, crs=prof["crs"],
                          transform=prof["transform"], nodata=nodata, compress="deflate",
                          tiled=True, predictor=2)
        with ds:
            for i, (arr, name, sc) in enumerate(zip(data, names, scales), start=1):
                ds.write(arr, i)
                if name:
                    ds.set_band_description(i, name)
            ds.scales = scales
            ds.offsets = [0.0] * len(scales)
            ds.update_tags(compacted="values = stored integer x band scale; nodata as stated")
        tmp.write(mem.read())
    return tmp.getvalue(), dict(zip(names, scales))


# ---------- the texts ----------

def citation():
    p = ROOT / "CITATION.cff"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def dataset_cff(cit, title, version, license_name, keywords):
    cff = {"cff-version": "1.2.0", "message": "If you use this data, please cite it as below.",
           "type": "dataset", "title": title, "version": version,
           "date-released": date.today().isoformat(), "license": license_name.replace(" ", "-"),
           "authors": cit.get("authors", []), "keywords": keywords}
    if cit.get("repository-code"):
        cff["repository-code"] = cit["repository-code"]
    return yaml.safe_dump(cff, allow_unicode=True, sort_keys=False)


def inputs_table(prov):
    """Inputs of the run, with where they came from (not included in the pack)."""
    rows, maps = [], prov.get("maps", {})

    def add(what, og, files):
        og = og or {}
        rows.append((what, og.get("name", ""), og.get("url", ""), og.get("obtained", ""),
                     og.get("license", ""), "; ".join(files)))
    cfg = prov.get("config", {})
    dem = cfg.get("dem", {})
    add("Relief (DEM)", dem.get("origin") or {"name": "Copernicus DEM GLO-30",
                                              "url": "https://registry.opendata.aws/copernicus-dem/",
                                              "license": "Copernicus DEM licence"},
        [str(s) for s in maps.get("relief", {}).get("sources", [])][:12])
    if maps.get("rivers"):
        r = maps["rivers"]
        add("Rivers", r.get("origin"), [f"{r.get('file')} sha256:{r.get('sha256')}"])
    if maps.get("locator"):
        lo = maps["locator"]
        add("Boundaries", lo.get("boundaries_origin"),
            [f"{lo.get('boundaries_file')} sha256:{lo.get('boundaries_sha256')}"])
    for ev in (maps.get("depth") or {}).get("events", []):
        for f in ev.get("outline_files", []) + ev.get("aoi_files", []):
            sha = f.get("sha256")
            sha = "; ".join(f"{k} sha256:{v}" for k, v in sha.items()) if isinstance(sha, dict) \
                else f"{f.get('file')} sha256:{sha}"
            add(f"Flood outline ({ev.get('id')}{', ' + f['role'] if f.get('role') else ''})",
                f.get("origin"), [sha])
    seen, uniq = set(), []
    for row in rows:                     # one row per input (flood and AOI can share a zip)
        if row not in seen:
            seen.add(row)
            uniq.append(row)
    rows[:] = uniq
    for key, label in (("rain", "Rain (monthly)"), ("storm", "Rain (daily)"),
                       ("image", "Satellite images")):
        if maps.get(key):
            add(label, {"name": (cfg.get(key) or cfg.get("imagery") or {}).get("credit", ""),
                        "url": (cfg.get(key) or {}).get("url_template", "")}, [])
    return rows


def readme(area, prov, files, version, license_name, cit, compact_scales, product="all"):
    a = prov["areas"]["area"]
    who = ", ".join(" ".join(x for x in (au.get("given-names"), au.get("family-names")) if x)
                    for au in cit.get("authors", []))
    pr = PRODUCTS.get(product)
    about = pr["about"] if pr else ("Flood profile of the valley: height above the nearest "
                                    "river, storm rain, observed flood water and its estimated "
                                    "depth, and how high to build the floor.")
    head = f"{a['title']}: {pr['title']}" if pr else a["title"]
    lines = [f"# {head} · {SERIES} data pack, version {version}", "",
             f"{a['subtitle']}. {about} Made by the open pipeline "
             f"{cit.get('repository-code', SERIES)} (script version {prov.get('script_version')}, "
             f"run {prov.get('run_id')}).", "",
             f"Area box (WGS84): W {a['west']}, S {a['south']}, E {a['east']}, N {a['north']}; "
             f"maps in EPSG:{a['utm_epsg']} (UTM, metres).", "",
             "## Start here", "",
             "- Open `report_*.pdf` for the findings, settings, inputs and credits.",
             "- Open the `.html` pages in any browser (they work offline).",
             "- The GeoTIFFs and CSVs open in QGIS, R, Python or a spreadsheet; band names are "
             "stored in the files.", "",
             "## Files", "", "| File | What it is |", "|---|---|"]
    lines[-2:] = ["| File | What it is | Licence |", "|---|---|---|"]
    lines += [f"| `{f}` | {d} | {file_license(f, license_name)} |" for f, d in files]
    if compact_scales:
        lines += ["", "## Compact GeoTIFFs", "",
                  "Heights and depths are stored as 16-bit integers with a scale: the value is "
                  "the stored number times the band's scale. QGIS applies it by itself; in "
                  "Python, multiply by `src.scales[band - 1]` (rasterio) after masking nodata. "
                  "0/1 bands are bytes with nodata 255. Scales per file and band:", ""]
        for f, sc in compact_scales.items():
            lines.append(f"- `{f}`: " + ", ".join(f"{b} × {s:g}" for b, s in sc.items()))
    lines += ["", "## Inputs (not included: get them from their source)", "",
              "| Input | Dataset | Where | Obtained | Licence | Files used |", "|---|---|---|---|---|---|"]
    for row in inputs_table(prov):
        lines.append("| " + " | ".join(str(x).replace("|", "/") for x in row) + " |")
    lines += ["", "## Read with care", "",
              "- Height above the nearest river shows where the land is low, not where the water "
              "goes with the levees (bordos) and canals, which a 30 m DEM cannot see.",
              "- Water depths are an estimate from the flood outline and the DEM (FwDET method); "
              "radar misses water between buildings and under trees, so depths in towns are "
              "probably too shallow.",
              "- How high to build is guidance from these storms, not a building code.",
              *(["- Buildings: OpenStreetMap has what people have mapped, so counts are a lower "
                 "bound; footprints detected from imagery are estimates. The chance (storms "
                 "under water / storms mapped) is a record of these storms, not a probability; "
                 "an image taken days after the peak shows less water than there was.",
                 "- By municipality: only the part of each municipality inside the map box is "
                 "counted."] if product in ("floor", "all") else []), "",
              "## Licence", "",
              f"Maps and data in this pack: © {date.today().year} {who}, {license_name}, "
              "except where the Files table says otherwise: tables of OpenStreetMap places are "
              f"a database derived from OpenStreetMap and stay under the {ODBL}. "
              "Keep the data credits in the report when you reuse them. The code that made "
              f"them is under its own licence ({cit.get('license', 'see the repository')}).", "",
              "## How to cite", "", "See `CITATION.cff`, or:", "",
              f"{who} ({date.today().year}). {head}: {SERIES} data pack "
              f"(version {version}) [Data set]." + (f" https://doi.org/{cit['doi']}"
                                                    if cit.get("doi") else ""), "",
              "## Rebuild it", "",
              "Get the inputs above, then with the repository at script version "
              f"{prov.get('script_version')}: `python scripts/run.py --config "
              f"{prov.get('config_path')}` (settings in `config_used.yaml`). "
              "Every file's SHA-256 is in `manifest.csv`."]
    return "\n".join(lines) + "\n"


def zenodo_meta(area, version, license_name, cit, keywords, product="all", has_odbl=False):
    a = area
    creators = []
    for au in cit.get("authors", []):
        c = {"name": ", ".join(x for x in (au.get("family-names"), au.get("given-names")) if x)}
        if au.get("orcid"):
            c["orcid"] = str(au["orcid"]).rsplit("/", 1)[-1]
        creators.append(c)
    return {"metadata": {
        "upload_type": "dataset",
        "title": f"{a['title']}: {PRODUCTS[product]['title'] if product in PRODUCTS else 'flood profile'} "
                 f"({SERIES}, version {version})",
        "version": version, "creators": creators, "license": LICENSES.get(license_name, license_name),
        "description": (f"<p>{a['subtitle']}. "
                        + (PRODUCTS[product]["about"] if product in PRODUCTS else
                           "Height above the nearest river, storm rain, observed flood water and "
                           "estimated depth, and how high to build the floor.")
                        + " Posters, GeoTIFFs, CSVs, interactive pages, a run report and full "
                        "provenance. Inputs are referenced, not included."
                        + (" Guidance, not a building code." if product != "flood" else "")
                        + (f" Tables of OpenStreetMap places are under the {ODBL}; see the "
                           "README's Files table." if has_odbl else "") + "</p>"),
        "keywords": keywords, "related_identifiers": (
            [{"identifier": cit["repository-code"], "relation": "isSupplementTo",
              "resource_type": "software"}] if cit.get("repository-code") else []),
        "notes": "Add the Zenodo community (e.g. Honduras Sustainability Data) when uploading."}}


# ---------- the pack ----------

def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def pack(run_dir, version, out_dir, compact, product="all"):
    prov = json.loads((run_dir / "provenance.json").read_text(encoding="utf-8"))
    area = prov["areas"]["area"]
    aid = area["area_id"]
    lic = (prov.get("config", {}).get("report") or {}).get("map_license") or "CC BY 4.0"
    cit = citation()
    extra = PRODUCTS[product]["keywords"] if product in PRODUCTS else ["flood depth"]
    keywords = list(dict.fromkeys(list(cit.get("keywords", [])) + [area["title"], "Honduras"]
                                  + extra))
    table = descriptions()
    name = f"{SERIES}_{aid}_v{version}" if product == "all" else \
        f"{SERIES}_{aid}_{product}_v{version}"
    out_dir.mkdir(parents=True, exist_ok=True)
    zpath = out_dir / f"{name}.zip"
    entries, scales = [], {}
    for p in sorted(run_dir.iterdir()):
        if not p.is_file() or p.name.startswith("."):
            continue
        if product != "all" and product_of(p.name) not in (product, "shared"):
            continue
        if compact and p.suffix.lower() in (".tif", ".tiff"):
            data, sc = compact_tif(p)
            scales[p.name] = sc
        else:
            data = p.read_bytes()
        entries.append((p.name, data))
    entries.append(("config_used.yaml",
                    yaml.safe_dump(prov.get("config", {}), allow_unicode=True,
                                   sort_keys=False).encode("utf-8")))
    entries.append(("CITATION.cff", dataset_cff(
        cit, f"{area['title']}: "
             f"{PRODUCTS[product]['title'] if product in PRODUCTS else 'flood profile'} "
             f"({SERIES} data pack)", version, lic,
        keywords).encode("utf-8")))
    files = [(n, describe(n, table)) for n, _ in entries] + [("manifest.csv", "this list"),
                                                             ("README.md", "start here")]
    text = readme(area, prov, files, version, lic, cit, scales, product).encode("utf-8")
    entries.append(("README.md", text))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["file", "bytes", "sha256", "licence", "description"])
    for n, data in entries:
        w.writerow([n, len(data), sha256_bytes(data), file_license(n, lic), describe(n, table)])
    entries.append(("manifest.csv", buf.getvalue().encode("utf-8-sig")))
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for n, data in entries:
            z.writestr(f"{name}/{n}", data)
    has_odbl = any(file_license(n, lic) == ODBL for n, _ in entries)
    meta = out_dir / (f"zenodo_{aid}.json" if product == "all" else f"zenodo_{aid}_{product}.json")
    meta.write_text(json.dumps(zenodo_meta(area, version, lic, cit, keywords, product, has_odbl),
                               indent=2, ensure_ascii=False), encoding="utf-8")
    raw = sum(p.stat().st_size for p in run_dir.iterdir() if p.is_file())
    print(f"{zpath.name}: {len(entries)} files, {zpath.stat().st_size / 1e6:.1f} MB "
          f"(run folder {raw / 1e6:.1f} MB){', compact GeoTIFFs' if compact else ''}; "
          f"licence {lic}{' (+ ODbL for OpenStreetMap places)' if has_odbl else ''}; "
          f"from {run_dir.name}")
    return zpath


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("areas", nargs="*", help="area ids; the newest finished run of each is packed")
    ap.add_argument("--runs", nargs="*", default=[], help="run folders instead of area ids")
    ap.add_argument("--version", help="pack version (default: the pipeline's script version)")
    ap.add_argument("--out", default="release", help="folder for the zips (default: release/)")
    ap.add_argument("--compact", action="store_true", help="smaller GeoTIFFs (scaled integers, COG)")
    ap.add_argument("--product", choices=["flood", "floor", "all", "both"], default="both",
                    help="flood, floor, both (two packs, default) or all (one pack)")
    a = ap.parse_args()
    if not a.areas and not a.runs:
        ap.error("give area ids (e.g. SULA CHOLOMA) or --runs")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from flood_pipeline import __version__
    version = a.version or __version__
    cv = str(citation().get("version") or "")
    if cv and cv != __version__:
        print(f"Note: CITATION.cff says version {cv}, the pipeline is {__version__}. Update "
              "CITATION.cff (version and date-released) before publishing the code release.")
    out = Path(a.out) if Path(a.out).is_absolute() else ROOT / a.out
    products = ["flood", "floor"] if a.product == "both" else [a.product]
    for prod in products:
        want = None if prod == "all" else prod
        runs = [newest_run(x, want) for x in a.areas] + [Path(r).resolve() for r in a.runs]
        for r in runs:
            if not (r / "provenance.json").exists():
                raise SystemExit(f"{r} has no provenance.json (not a finished run)")
            if want and not any(product_of(f.name) == want for f in r.iterdir()):
                print(f"{r.name}: no {prod} maps, skipped")
                continue
            pack(r, version, out, a.compact, prod)
    print(f"Zips and Zenodo metadata in {out}. Upload each zip with its zenodo_*.json, one "
          "Zenodo record per zip.")


if __name__ == "__main__":
    main()
