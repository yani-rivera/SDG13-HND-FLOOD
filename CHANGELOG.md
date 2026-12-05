# Changelog







## 0.8.2

Fixed
- Viewer: rivers are cut at the map frame (no lines over the title or past the edges).
- Viewer: the signature sits on a small panel, like the scale bar, with a larger logo (30 px),
  so it reads on busy terrain on desktop and phone.

## 0.8.1

Changed
- Run report: every page signed (render.signature text and logo, page number); the same
  report.py now serves the drought series too.

## 0.8.0

Added
- `report`: a run report, `report_<area>.pdf`, next to the outputs, like the Tanaka
  pipeline's: what the run found (key numbers of each map), what was made, the area, where
  every input came from (origins and file hashes), the settings, how to reproduce the run,
  credits and licences, how to cite, then every poster as a full page. Built from
  provenance.json, so both always agree. See config/new_blocks_0.8.0.yaml (optional block;
  the report is made with defaults without it).

## 0.7.4

Fixed
- `--only` takes the map names with spaces, commas or both (`--only elevation hand`,
  `--only elevation,hand`, `--only elevation, hand`).

## 0.7.3

Changed
- Elevation colours: one clear colour per height class (greens on the floor, ochres on the
  foothills, browns on the mountains) and lighter hillshade (0.45), so height reads from the
  colour. See config/new_blocks_0.7.3.yaml.

Fixed
- Locator: department names go in a strip under the country, two per line, so a long list
  (e.g. Colón · Atlántida · Yoro · Olancho) no longer runs out of the inset.
- Place names under the north star are written to the left of their dot.

## 0.7.2

Fixed
- A missing `credit:` line in a config block (rivers, dem, rain, storm, imagery…) no longer
  stops the run; the standard credit for that source is used instead.

## 0.7.1 (2026-12-05)

- `render.signature.logo_tint`: `auto` gives a one-colour logo the poster's text colour
  (cream on dark posters, ink on light ones), or set a colour; `none` keeps a colour logo
  as it is. The viewer's mark follows the same setting.

## 0.7.0 (2026-12-05)

- `render.signature`: a signature on every poster (a line in the footer and a mark inside the
  map corner, so it survives a cropped screenshot) and in the viewer's map corner. Text
  defaults to "Map: <author> · ORCID <id>" from CITATION.cff; optional PNG logo; corner,
  opacity and size in the config. Same `signature.py` as SDG13-HND-DROUGHT and SDG11-TANAKA-STYLE.
- `config/new_blocks.yaml` lists every block added since the config was last shipped.

## 0.6.0 (2026-12-05)

- `CITATION.cff` (new): title, version, author with ORCID, licence, keywords; GitHub shows a
  "Cite this repository" button and Zenodo reads it. Add the concept DOI once archived.
- The viewer shows **How to cite**, written from `CITATION.cff`, with a link to the DOI
  (only a well-formed DOI becomes a link). Same in SDG13-HND-DROUGHT and SDG11-TANAKA-STYLE.

## 0.5.1 (2026-12-05)

Security and mobile check of the viewer (7 screen sizes from a 320 px phone to a 1920 px
desktop, touch, keyboard, and a page built from hostile names).
- Fixed: the Content-Security-Policy hashes are taken from the page template before the
  data goes in, and every `<`, `>` and `&` in the embedded data is written as a `\u` escape.
  Before, a title or place name containing `<script>` made the policy block the page's own
  script (blank viewer; nothing injected ever ran).
- File links accept plain file names only and point to `./name`, never to a URL.
- Toggles: 44 px touch targets, larger checkboxes; credits at 12 px.

## 0.5.0 (2026-12-05)

- Graphs in the viewer: each map shows its graph in the side panel, drawn as SVG (sharp on
  any screen; hover or long-press a box, bar or dot for its numbers). Rain: per month, a box of the normal years with the target year as a dot. Storm: daily bars with the storm days coloured. Height above the river and slope: share of the valley floor per class.
- Viewer module and page synced between the drought and flood series (box plots added).

## 0.4.0 (2026-12-05)

- Cache record `data/raw/cache_manifest.csv` written after every run, and
  `scripts/cache.py list | clean [--yes]` to see which cached files are in use, stale
  (old scene settings) or partial, and to move them to `data/raw/_to_delete/`.
  Same module as SDG13-HND-DROUGHT 0.5.0.
- Viewer module synced with the drought series (prescaled and first-layer options).
- New config blocks are in `config/new_blocks.yaml` to copy into your own config;
  `config/config.yaml` is no longer shipped in updates.

## 0.3.0 (2026-12-05)

- Interactive viewer `flood_<area>.html`, one self-contained page per run: every map as a
  layer (height above sea, height above the river, rain, storm rain, satellite views),
  valley and region views, tap to read values (two per map, e.g. HAND and height above
  sea), opacity, rivers, places and relief toggles, legend, summary, locator, file links.
  No external resources; Content-Security-Policy with hashes; text set as plain text;
  desktop, phone and keyboard. WebP map images (`viewer.image_format`). New `viewer:`
  config block. The same `web.py` and page go into SDG13-HND-DROUGHT 0.4.0.

## 0.2.0 (2026-12-05)

- `elevation`: height above sea level of the valley (land colours as in the Tanaka maps,
  classes that open up the lowlands: 0, 5, 10, 20, 50 m ...) with the valley floor's
  slope as a bar chart; GeoTIFF with `elevation_m` and `slope_pct`, slope classes CSV.
  HAND says how far above the river; elevation and slope say how low and how flat.
- `locator`: context map of Honduras and its departments (local boundary file, e.g.
  OCHA COD-AB; origin required, file hash recorded) as an inset on the elevation, HAND,
  rain, storm and satellite posters, and as `locator_<area>.png`. Same module as
  SDG11-TANAKA-STYLE 1.4.0, plus `highlight: overlap` (every department holding at least
  `overlap_min_share` of the land in the frame), so a valley across two departments
  fills both. The boundary credit is added to the posters.
- Offline test writes invented departments too.

## 0.1.0 (2026-12-05)

First version, built from SDG13-HND-DROUGHT 0.3.0 (same frame, grid, rain, imagery,
provenance and output format; see OUTPUTS.md).
- `hand`: height above the nearest river from Copernicus GLO-30 — priority-flood fill,
  D8 flow directions (flats drained along the flood path, no artificial slopes),
  accumulation and HAND, in pure Python with numba. Optional stream burning with
  HydroRIVERS. Sea masked. Poster with classes, valley-floor bar chart, 5-band GeoTIFF,
  classes CSV.
- `rivers`: a local HydroRIVERS file (origin required) drawn on every map, width by the
  land each river drains, and written to `flood_<area>.gpkg`.
- `rain`: the drought series' rain map unchanged in files and columns; a target year
  inside the normal (e.g. 2020 in 1991–2020) is left out of the normal and recorded.
- `storm`: total rain of storm events from CHIRPS v3 daily (window reads, cached per day),
  as mm and as % of a normal month; daily bars for the valley floor with the storm days
  marked. Events live in `catalogs/events.csv` (Eta, Iota, Mitch).
- `image`: the drought series' satellite view, with a date window (`imagery.dates`) for
  the weeks after a storm; false-colour key reworded for water and mud.
- Catalogs for the Aguán and Sula valleys and their basins; offline synthetic test.
