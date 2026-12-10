"""Run report (config `report`): one PDF per run, report_<area>.pdf, next to the outputs.
Shared, byte for byte, by SDG13-HND-FLOOD and SDG13-HND-DROUGHT; the series is read from the
provenance record.

Page 1 onwards: what the run found (the key numbers of each map), what was made, the area,
where every input came from, the settings, how to reproduce the run, credits and licences,
and how to cite it. Then, optionally, every poster of the run as a full page.
Built from provenance.json's record, so the report and the machine-readable provenance
always agree. Author, licence and citation come from CITATION.cff (no names in the code).
"""

import ast
import textwrap
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

from . import signature
from .web import citation

DEFAULTS = {"make": True, "include_posters": True, "map_license": "CC BY 4.0", "author": None}
A4 = (8.27, 11.69)
MARGIN, LINE = 0.75, 0.165          # inches; body line height
BODY, SMALL, HEAD = 9, 7.5, 12

TITLES = {"elevation": "Height above sea level", "hand": "Height above the nearest river",
          "ndvi": "Vegetation (NDVI)", "rain": "Rain against the normal",
          "temperature": "Temperature", "storm": "Storm rain",
          "image": "Satellite view", "depth": "Water depth after the storm",
          "compare": "Water after two storms", "floor": "How high to build"}
SERIES = {"flood_pipeline": "flood series", "drought_pipeline": "drought series"}
# used when a block's `credit:` line is missing from the config
DEFAULT_CREDITS = {
    "dem": "Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
           "2014-2018, provided under COPERNICUS by the European Union and ESA.",
    "rivers": "Rivers: HydroRIVERS (Lehner & Grill 2013), HydroSHEDS.",
    "elevation": "Height above sea level: Copernicus DEM GLO-30.",
    "hand": "Height above the nearest river: computed from Copernicus DEM GLO-30 (HAND method).",
    "ndvi": "Vegetation: Copernicus Sentinel-2 L2A (ESA), via Microsoft Planetary Computer.",
    "rain": "Rain: CHIRPS v3, Climate Hazards Center, UC Santa Barbara.",
    "temperature": "Temperature: ERA5-Land monthly means, Copernicus Climate Change Service (C3S).",
    "storm": "Storm rain: CHIRPS v3 daily (rnl), Climate Hazards Center, UC Santa Barbara.",
    "imagery": "Imagery: contains modified Copernicus Sentinel-2 data (ESA), L2A via "
               "Microsoft Planetary Computer.",
}
DESCRIBE = {".png": "poster (image)", ".pdf": "poster (vector)", ".svg": "poster (vector)",
            ".tif": "GeoTIFF of the mapped values", ".gpkg": "GIS layers (GeoPackage)",
            ".html": "interactive viewer (self-contained)", ".csv": "graph data (UTF-8)"}


def _credit(cfg, key):
    return (cfg.get(key) or {}).get("credit") or DEFAULT_CREDITS.get(key, "")


def report_config(cfg):
    return {**DEFAULTS, **(cfg.get("report") or {})}


class _Doc:
    """Very small text layout engine on A4 pages."""

    def __init__(self, pdf, color="#1b2433"):
        self.pdf, self.color, self.fig, self.y, self.page = pdf, color, None, 0, 0
        self._new_page()

    def _save(self):
        """Sign the page (render.signature: text and logo, in the ink colour) and save it."""
        self.page += 1
        sc = signature.CURRENT
        y = MARGIN * 0.55
        if sc and sc.get("text"):
            self.fig.text(MARGIN / A4[0], y / A4[1], sc["text"], fontsize=SMALL,
                          color=self.color, alpha=0.75, va="center", ha="left")
        self.fig.text(0.5, y / A4[1], str(self.page), fontsize=SMALL, color=self.color,
                      alpha=0.6, va="center", ha="center")
        if sc and sc.get("_logo"):
            img = signature._logo_image({**sc, "logo_tint": sc.get("logo_tint") or "none"},
                                        self.color)
            h_in = 0.42
            w_in = h_in * img.shape[1] / img.shape[0]
            ax = self.fig.add_axes([(A4[0] - MARGIN - w_in) / A4[0], (y - h_in / 2) / A4[1],
                                    w_in / A4[0], h_in / A4[1]])
            ax.imshow(img, alpha=0.85)
            ax.set_axis_off()
        self.pdf.savefig(self.fig)
        plt.close(self.fig)

    def _new_page(self):
        if self.fig is not None:
            self._save()
        self.fig = plt.figure(figsize=A4)
        self.y = A4[1] - MARGIN

    def _need(self, h):
        if self.y - h < MARGIN:
            self._new_page()

    def _text(self, x, s, size, **kw):
        s = str(s).replace("$", r"\$")          # a $ in a name must not start maths mode
        self.fig.text(x / A4[0], self.y / A4[1], s, fontsize=size, color=self.color,
                      va="top", ha="left", **kw)

    def heading(self, s):
        self._need(LINE * 3)
        self.y -= LINE * 0.8
        self._text(MARGIN, s, HEAD, fontweight="bold")
        self.y -= LINE * 1.6

    def para(self, s, size=BODY, width=100, indent=0.0):
        for line in textwrap.wrap(" ".join(str(s).split()), width) or [""]:
            self._need(LINE)
            self._text(MARGIN + indent, line, size)
            self.y -= LINE * (size / BODY)
        self.y -= LINE * 0.3

    def rows(self, pairs, key_w=2.2, width=70):
        for k, v in pairs:
            if v in (None, ""):
                continue
            lines = textwrap.wrap(" ".join(str(v).split()), width) or [""]
            self._need(LINE * len(lines))
            self._text(MARGIN, k, BODY, fontweight="bold")
            for line in lines:
                self._text(MARGIN + key_w, line, BODY)
                self.y -= LINE
        self.y -= LINE * 0.3

    def image_page(self, path, caption):
        """A full page with one poster, fitted inside the margins."""
        self._new_page()
        img = plt.imread(path)
        box_w, box_h = A4[0] - 2 * MARGIN, A4[1] - 2 * MARGIN - 0.4
        scale = min(box_w / img.shape[1], box_h / img.shape[0])
        w, h = img.shape[1] * scale, img.shape[0] * scale
        ax = self.fig.add_axes([(A4[0] - w) / 2 / A4[0], (A4[1] - MARGIN - 0.4 - h) / A4[1],
                                w / A4[0], h / A4[1]])
        ax.imshow(img)
        ax.set_axis_off()
        self.y = A4[1] - MARGIN
        self._text(MARGIN, caption, BODY, fontweight="bold")

    def close(self):
        self._save()


def _list(v):
    """provenance shortens long lists to strings; read them back when possible."""
    if isinstance(v, list):
        return v
    try:
        out = ast.literal_eval(str(v))
        return out if isinstance(out, list) else []
    except (ValueError, SyntaxError):
        return []


def _dict(v):
    if isinstance(v, dict):
        return v
    try:
        out = ast.literal_eval(str(v))
        return out if isinstance(out, dict) else {}
    except (ValueError, SyntaxError):
        return {}


def _months(ms):
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return ", ".join(names[int(m) - 1] for m in ms) if ms else "none"


def _pct(v, d=0):
    return f"{float(v):.{d}f}%" if v is not None else "n/a"


def findings(maps):
    """One plain sentence per map with its key numbers."""
    out = []
    e = maps.get("elevation")
    if e:
        out.append(("Height", f"valley floor of {e.get('floor_km2', 0):,.0f} km², median height "
                              f"{e.get('floor_elevation_median_m', 0):,.0f} m; "
                              f"{_pct(e.get('share_of_floor_slope_below_1pct'))} of it slopes "
                              f"less than 1%."))
    h = maps.get("hand")
    if h:
        out.append(("Near the river", f"{_pct(h.get('share_of_floor_below_2m_pct'))} of the "
                                      f"valley floor lies less than 2 m above the nearest river."))
    v = maps.get("ndvi")
    if v:
        yrs = v.get("normal_years_used") or []
        out.append(("Vegetation", f"{_months(v.get('months'))} {v.get('target_year')}: median "
                                  f"NDVI change on the valley floor "
                                  f"{float(v.get('median_change_valley_floor', 0)):+.2f} against "
                                  + (f"{yrs[0]}–{yrs[-1]}" if yrs else "the normal")
                                  + " (below 0 = less green than usual)."))
    r = maps.get("rain")
    if r:
        out.append(("Rain", f"{_months(r.get('months_used'))} {r.get('target_year')}: the valley "
                            f"got {_pct(r.get('valley_pct_of_normal'))} of its normal "
                            f"({r['normal_years'][0]}–{r['normal_years'][1]}) rain"
                            + (f"; missing months: {_months(r['months_missing'])}"
                               if r.get("months_missing") else "") + "."))
    t = maps.get("temperature")
    if t:
        out.append(("Temperature", f"{_months(t.get('months_used'))} {t.get('target_year')}: "
                                   f"{float(t.get('valley_diff_c', 0)):+.1f} °C against the "
                                   f"{t['normal_years'][0]}–{t['normal_years'][1]} normal."))
    s = maps.get("storm")
    if s:
        names = " and ".join(ev.get("name", ev.get("event_id", "")) for ev in _list(s.get("events")))
        out.append(("Storms", f"{names}: {s.get('valley_storm_total_mm', 0):,.0f} mm on the "
                              f"valley in {s.get('storm_days_used', 0)} days, "
                              f"{_pct(s.get('valley_pct_of_normal_month'))} of a normal "
                              f"{_months(s.get('normal_months'))}."))
    dp = maps.get("depth")
    if dp:
        for ev in _list(dp.get("events")):
            ev = _dict(ev)
            out.append((f"Water ({ev.get('id')})",           # short: the label column is narrow
                        f"{ev.get('with_depth_km2', 0):,.0f} km² under water with an estimated "
                        f"depth; median {ev.get('depth_median_m')} m, 9 in 10 cells under "
                        f"{ev.get('depth_p90_m')} m; "
                        + (f"{_pct(ev.get('flooded_share_below_2m_hand_pct'))} of the water lay "
                           f"less than 2 m above a river." if ev.get(
                               'flooded_share_below_2m_hand_pct') is not None else "")))
    cp = _dict((dp or {}).get("compare"))
    if cp:
        out.append((f"{cp.get('first')} and {cp.get('second')}",
                    f"{cp.get('both_km2', 0):,.0f} km² under water after both; "
                    f"{cp.get('first_only_km2', 0):,.0f} km² after {cp.get('first')} only, "
                    f"{cp.get('second_only_km2', 0):,.0f} km² after {cp.get('second')} only"
                    + (f"; {_pct(cp.get('share_of_first_again_after_second_pct'))} of the water "
                       f"after {cp.get('first')} was there again after {cp.get('second')}"
                       if cp.get('share_of_first_again_after_second_pct') is not None else "")
                    + " (only where both outlines were mapped)."))
    fl = maps.get("floor")
    if fl:
        cl = _dict(fl.get("classes_km2"))
        raise_km2 = sum(float(v) for k, v in cl.items() if k != "No raise")
        out.append(("Floor height", f"{raise_km2:,.1f} km² where the storms "
                    f"{', '.join(map(str, _list(fl.get('events'))))} say raise the floor "
                    f"(freeboard {fl.get('freeboard_m')} m); "
                    f"{fl.get('from_low_land_km2', 0):,.1f} km² of it from low land where no "
                    "water was seen. Guidance, not a building code."))
    i = maps.get("image")
    if i:
        d = i.get("dates") or []
        out.append(("Satellite", f"{i.get('n_scenes', 0)} Sentinel-2 scene(s)"
                                 + (f" from {d[0]} to {d[-1]}" if d else "")
                                 + f"; {_pct(100 * float(i.get('clear_share', 0)))} of the "
                                   f"valley seen clear of cloud."))
    return out


def _origin_rows(og):
    og = og or {}
    return [("Dataset", og.get("name", "not stated")), ("Obtained from", og.get("url", "not stated")),
            ("When", og.get("obtained")), ("Data licence", og.get("license"))]


def build_report(record, cfg, run_dir):
    rcfg = report_config(cfg)
    if not rcfg["make"]:
        return None
    cit = citation(cfg) or {}
    author = rcfg["author"] or (cit.get("text", "").split(" (")[0] if cit.get("text") else
                                "the author")
    year = record["timestamp_utc"][:4]
    area, region = record["areas"]["area"], record["areas"]["region"]
    maps, c = record["maps"], record["config"]
    out = Path(run_dir) / f"report_{area['area_id']}.pdf"
    when = datetime.fromisoformat(record["timestamp_utc"]).strftime("%d %B %Y, %H:%M UTC")
    posters = [o for o in record["outputs"] if o.endswith(".png")
               and not Path(o).name.startswith("locator_")]
    loc_png = next((o for o in record["outputs"] if Path(o).name.startswith("locator_")
                    and o.endswith(".png")), None)
    root = Path(cfg["_project_root"])

    series = SERIES.get(record["pipeline"], "series")
    with PdfPages(out, metadata={"Title": f"{area['title']} - {series} run report",
                                 "Author": author, "Subject": f"{series.capitalize()} run report",
                                 "Keywords": f"{series.split()[0]}; Honduras; provenance"}) as pdf:
        doc = _Doc(pdf)
        thumb = root / loc_png if loc_png else None
        if thumb and thumb.exists():                              # locator, top right
            img = plt.imread(thumb)
            w_in = 2.6
            h_in = w_in * img.shape[0] / img.shape[1]
            ax = doc.fig.add_axes([(A4[0] - MARGIN - w_in) / A4[0],
                                   (A4[1] - MARGIN - h_in) / A4[1], w_in / A4[0], h_in / A4[1]])
            ax.imshow(img)
            ax.set_axis_off()
        doc._text(MARGIN, area["title"], 20, fontweight="bold")
        doc.y -= 0.42
        doc._text(MARGIN, f"Run report · {series}", HEAD)
        doc.y -= 0.32
        doc.rows([("Run", record["run_id"]), ("Made", when), ("By", author),
                  ("Pipeline", f"{record['pipeline']} v{record['script_version']}")],
                 key_w=0.9, width=40)
        if thumb and thumb.exists():
            doc.y = min(doc.y, A4[1] - MARGIN - 2.4)

        doc.heading("What the run found")
        doc.rows(findings(maps), key_w=1.4, width=82)
        notes = {m.get("note") for m in maps.values() if isinstance(m, dict) and m.get("note")}
        for n in sorted(notes):
            doc.para(f"Note: {n}", size=SMALL)

        doc.heading("What was made")
        for o in record["outputs"]:
            name = Path(o).name
            what = ("locator map" if name.startswith("locator_")
                    else DESCRIBE.get(Path(o).suffix, "file"))
            doc.para(f"• {name} — {what}", indent=0.1)
        doc.para("• provenance.json — everything in this report, machine-readable", indent=0.1)
        doc.para(f"• {out.name} — this report", indent=0.1)

        doc.heading("Area")
        doc.rows([("Valley", f"{area['title']} · {area['subtitle']}"),
                  ("Valley box", f"W {area['west']}, S {area['south']}, E {area['east']}, "
                                 f"N {area['north']} (WGS84)"),
                  ("Valley floor", f"ground at or below {area['floor_max_m']:g} m"
                   if area.get("floor_max_m") is not None else "whole box"),
                  ("Region (rain)", f"W {region['west']}, S {region['south']}, E {region['east']}, "
                                    f"N {region['north']}"),
                  ("Projection", f"EPSG:{area['utm_epsg']} (UTM, metres)")])

        doc.heading("Where the data came from")
        dem = c.get("dem", {})
        relief_what = {"local": str(dem.get("local_path")),
                       "fabdem": f"FABDEM {dem.get('fabdem_version', 'V1-2')} tiles from "
                                 f"{dem.get('fabdem_dir', 'data/local/fabdem')}"}
        doc.rows([("Relief", f"{dem.get('source')}: "
                             + relief_what.get(dem.get("source"),
                                               "Copernicus DEM GLO-30 tiles (AWS open data)")),
                  ("Relief files", f"{len(_list(maps.get('relief', {}).get('sources')))} file(s)")]
                 + (_origin_rows(dem.get("origin")) if dem.get("source") != "copernicus" else []))
        rv = maps.get("rivers")
        if rv:
            doc.para("Rivers", size=BODY)
            doc.rows(_origin_rows(rv.get("origin")) + [
                ("Local file", rv.get("file")), ("File SHA-256", rv.get("sha256")),
                ("Lines drawn", f"{rv.get('lines', 0):,} draining at least "
                                f"{rv.get('min_upland_km2', 0):g} km²")])
        lo = maps.get("locator")
        if lo:
            doc.para("Boundaries (locator map)", size=BODY)
            doc.rows(_origin_rows(lo.get("boundaries_origin")) + [
                ("Local file", lo.get("boundaries_file")),
                ("File SHA-256", lo.get("boundaries_sha256"))])
        dp = maps.get("depth")
        if dp:
            for ev in _list(dp.get("events")):
                ev = _dict(ev)
                for f in _list(ev.get("outline_files")) + _list(ev.get("aoi_files")):
                    f = _dict(f)
                    doc.para(f"Flood outline, {ev.get('label') or ev.get('id')}: {f.get('file')}",
                             size=BODY)
                    doc.rows(_origin_rows(f.get("origin")) + [
                        ("Read", ", ".join(_list(f.get("read")))),
                        ("Filter", f.get("where") or "none"),
                        ("File SHA-256", "; ".join(f"{k}: {v}" for k, v in f["sha256"].items())
                         if isinstance(f.get("sha256"), dict) else f.get("sha256"))])
        tk = maps.get("tanaka")
        if tk:
            doc.para("Terrain layer (Tanaka, viewer)", size=BODY)
            doc.rows(_origin_rows(tk.get("origin")) + [
                ("Local file", tk.get("file")), ("File SHA-256", tk.get("sha256"))])
        rows = []
        if "ndvi" in maps:
            n = c.get("ndvi", {})
            rows.append(("Vegetation", f"Sentinel-2 L2A ({n.get('source')}), "
                                       f"{n.get('stac_url', '') if n.get('source') == 'planetary_computer' else n.get('local_dir', '')}"))
        if "rain" in maps:
            rows.append(("Monthly rain", c.get("rain", {}).get("url_template")
                         if c.get("rain", {}).get("source") != "local"
                         else f"local files in {c['rain'].get('local_dir')}"))
        if "temperature" in maps:
            tc = c.get("temperature", {})
            rows.append(("Temperature", f"{tc.get('dataset')} ({tc.get('variable')}), Copernicus "
                                        f"Climate Data Store" if tc.get("source") != "local"
                         else f"local files in {tc.get('local_dir')}"))
        if "storm" in maps:
            rows.append(("Daily rain", c.get("storm", {}).get("url_template")))
        if "image" in maps:
            stac = (c.get("sentinel2") or c.get("ndvi") or {}).get("stac_url", "")
            rows.append(("Satellite", f"Sentinel-2 L2A, {stac}"))
        doc.rows(rows)

        doc.heading("Settings")
        rows = []
        e, h, r, s, i = (maps.get(k) for k in ("elevation", "hand", "rain", "storm", "image"))
        v, t = maps.get("ndvi"), maps.get("temperature")
        if e:
            rows.append((TITLES["elevation"], f"{e.get('resolution_m')} m grid; classes "
                         f"{', '.join(f'{v:g}' for v in e.get('class_edges_m', []))} m; slope "
                         f"classes {', '.join(f'{v:g}' for v in e.get('slope_edges_pct', []))} %"))
        if h:
            rows.append((TITLES["hand"], f"{h.get('resolution_m')} m grid; streams from "
                         f"{h.get('stream_threshold_km2')} km²; rivers burned {h.get('burn_m')} m "
                         f"({h.get('burned_cells', 0):,} cells); {h.get('method', '')}"))
        if v:
            sel = _dict(v.get("scene_selection"))
            yrs = v.get("normal_years_used") or []
            rows.append((TITLES["ndvi"], f"{_months(v.get('months'))} {v.get('target_year')} vs "
                         + (f"{yrs[0]}–{yrs[-1]} ({len(yrs)} years)" if yrs else "the normal")
                         + (f"; up to {sel['max_cloud_pct']}% cloud per scene, "
                            f"{sel.get('max_items_per_year')} scenes a year"
                            if sel.get("max_cloud_pct") is not None else "")))
        if r:
            rows.append((TITLES["rain"], f"{_months(r.get('months_used'))} {r.get('target_year')} "
                         f"vs {r['normal_years'][0]}–{r['normal_years'][1]} "
                         f"({r.get('normal_years_complete')} complete years; left out of the "
                         f"normal: {', '.join(map(str, r.get('normal_years_excluded') or [])) or 'none'})"))
        if t:
            rows.append((TITLES["temperature"], f"{_months(t.get('months_used'))} "
                         f"{t.get('target_year')} vs {t['normal_years'][0]}–{t['normal_years'][1]} "
                         f"({t.get('normal_years_complete')} complete years)"))
        if s:
            evs = "; ".join(f"{ev.get('name')} {ev.get('start')} to {ev.get('end')}"
                            for ev in _list(s.get("events")))
            rows.append((TITLES["storm"], f"{evs}; days missing: "
                         f"{len(s.get('storm_days_missing') or [])}"))
        dp = maps.get("depth")
        if dp:
            rows.append((TITLES["depth"], f"{dp.get('method', '')}; shore smoothing "
                         f"{dp.get('smooth_px')} cells; patches under {dp.get('min_patch_km2')} "
                         f"km² dropped, dry islands under {dp.get('fill_islands_km2')} km² filled; "
                         f"shores within {dp.get('edge_buffer_px')} cells of the mapped edge "
                         f"left out; classes "
                         f"{', '.join(f'{v:g}' for v in dp.get('class_edges_m', []))} m"))
        fl = maps.get("floor")
        if fl:
            rows.append((TITLES["floor"], f"freeboard {fl.get('freeboard_m')} m; low-land rule "
                         f"{fl.get('hand_rule')}; classes "
                         f"{', '.join(f'{v:g}' for v in fl.get('class_edges_m', []))} m; "
                         f"{fl.get('method', '')}"))
        if i:
            sel = _dict(i.get("scene_selection"))
            rows.append((TITLES["image"], f"{i.get('resolution_m')} m; up to "
                         f"{sel.get('max_cloud_pct')}% cloud per scene; "
                         + (f"{len(i['dates'])} date(s)" if i.get("dates")
                            else f"{i.get('n_scenes', 0)} scene(s)")))
        doc.rows(rows, key_w=2.4, width=66)

        doc.heading("Reproduce this run")
        only = ",".join(k for k in TITLES if k in maps)   # comma list works in every version
        doc.rows([("Command", f"python scripts/run.py --config {record['config_path']} --only {only}"),
                  ("Config SHA-256", record["config_sha256"]),
                  ("Git commit", record.get("git_commit") or "not a git checkout"),
                  ("Python / OS", f"{record['python']} / {record['platform']}"),
                  ("Packages", ", ".join(f"{k} {v}" for k, v in record["packages"].items() if v))])
        doc.para("The full configuration, every source file and its hash are in provenance.json "
                 "in the same folder.", size=SMALL)

        doc.heading("Credits and licences")
        credits = [_credit(cfg, k) for k in ("elevation", "hand", "ndvi", "rain", "temperature",
                                             "storm") if k in maps]
        if "image" in maps:
            credits.append(_credit(cfg, "imagery"))
        if "depth" in maps:
            credits.append((cfg.get("depth") or {}).get("credit") or
                           "Water depth: estimated from the flood outline and the DEM (FwDET "
                           "method, Cohen et al. 2018, 2019).")
            for ev in _list(maps["depth"].get("events")):
                for f in _list(_dict(ev).get("outline_files")):
                    og = _dict(_dict(f).get("origin"))
                    if og:
                        credits.append((og.get("credit") or f"Flood outline: {og.get('name', '')}")
                                       .rstrip(".") + (f", {og['license']}" if og.get("license")
                                                       else "") + ".")
        credits.append(f"Relief: {_credit(cfg, 'dem')}")
        if rv:
            credits.append(_credit(cfg, "rivers"))
        if tk:
            og = tk.get("origin") or {}
            credits.append(f"Terrain (viewer): {og.get('credit') or og.get('name', '')}.")
        if lo:
            bo = lo.get("boundaries_origin") or {}
            b = bo.get("credit") or f"Boundaries: {bo.get('name', '')}"
            credits.append(b.rstrip(".") + (f", {bo['license']}" if bo.get("license") else "") + ".")
        for line in dict.fromkeys(c.strip() for c in credits if c):   # once each, in order
            doc.para(line, size=SMALL)
        doc.para(f"Maps and data from this run: © {year} {author}, licensed under "
                 f"{rcfg['map_license']}. Keep the data credits above when you reuse them.")

        doc.heading("How to cite")
        if cit:
            doc.para(cit["text"] + (f" https://doi.org/{cit['doi']}" if cit.get("doi") else ""))
        else:
            doc.para("Add a CITATION.cff to the repository to fill this in.", size=SMALL)

        if rcfg["include_posters"]:
            for p in posters:
                path = root / p
                if path.exists():
                    key = Path(p).stem.split("_")[0]
                    doc.image_page(path, TITLES.get(key, "False colour view"
                                                    if key == "falsecolor" else key.title()))
        doc.close()
    return str(out)
