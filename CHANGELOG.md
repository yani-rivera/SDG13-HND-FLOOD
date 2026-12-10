# Changelog







## 0.18.1

Added
- `release.py --product flood | floor | both | all`: two packs and Zenodo records per valley,
  the flood profile and "Above the water" (default both); each takes the newest run with its
  maps. One licence per file in the README and manifest: OpenStreetMap place tables stay ODbL.

## 0.18.0

Added
- Palettes: the palettes module of SDG11-TANAKA-STYLE (scientific colour maps, CARTO,
  ColorBrewer, Tol, Okabe-Ito, your saved palettes in `catalogs/palettes_custom.yaml`,
  colour-blind and greyscale checks) with `scripts/palettes_cli.py`. Every map's colours take a
  palette spec (`crameri:oslo`, `custom:arrecife`, `{spec, ramp_range, reverse}`); lists and
  matplotlib names still work; palettes that ask to be cited are credited on the poster.
- Themes: `render.theme` night | paper | dark, own themes in `config/themes.yaml`,
  `render.theme_overrides`. A theme sets the frame, the map ground, the relief (light
  highlights on dark maps), sea, rivers, and dry / not-mapped land.
- Buildings by municipality (`buildings.by_area`): `buildings_<area>_by_area.csv` with the share
  of each municipality's buildings that need a higher floor and its share of the valley's
  total; the buildings poster graph shows one bar per municipality.
- Percentages: buildings poster heading and bars ("788 · 53%"), floor poster bars (share of
  the area); "almost all" is never rounded up to 100% (">99%").

Changed
- Palettes on the floor map colour the classes to raise; "no raise" is the theme's dry land.

## 0.17.1

Changed
- Buildings poster: places the outlines mapped and found dry are flat plates (not left out),
  so "we looked, no water" differs from "never mapped"; the colour is the raise of the deepest
  quarter of the buildings that need one (cream hexagons next to tall ones no longer happen);
  reported places are filled dots where a storm put them under water and rings where the raise
  comes only from the low-land (HAND) rule.

## 0.17.0

Changed
- Buildings poster: each hexagon's height is now a ratio, so cities and villages compare fairly.
  Default `chance`: storms that left its buildings under water / storms whose outline covered
  them; also `mean_raise` (raise per building), `share`, or `count` (the old height). Colour is
  the raise of the deepest quarter (75th percentile) instead of the median, so deep homes do
  not vanish behind shallow ones. `min_buildings` defaults to 10. Hexagons no outline covered
  are left out under `chance`.

Added
- `depth.events[].storm`: outlines of the same storm (e.g. Sara on two dates) count once.
- Per building: `storms_under_water` and `storms_mapped` (GeoPackage), and
  `storms_under_water_of_mapped` in the reported places CSV.

## 0.16.2

Fixed
- Long graph headings were cut off at both sides (the Sula buildings poster): they now break
  at " · " and wrap, with smaller type past two lines, and the graph gets shorter to make room.
- Reported places on the buildings poster have a dark ring, so they show on light hexagons;
  the place types in the heading go from most to fewest.

## 0.16.1

Changed
- `buildings.estimate` also reads an OpenStreetMap `.osm.pbf` (every `building=*`), so the
  count and the reported places can both come from the Geofabrik extract; the template uses it.

Added
- `osm_extract.py`: reads the date of the data from the `.pbf` header (no extra package). Each
  run prints it, writes it into the credits and records it in the provenance with the SHA-256,
  so a newer extract under the same name is picked up and recorded.

## 0.16.0

Added
- Buildings on the floor map (`buildings:` block, optional): estimate footprints (Google Open
  Buildings v3, CSV or any vector file, confidence filter) are counted by floor class and per
  storm; reported places from OpenStreetMap (.osm.pbf or .gpkg; schools, health, emergency,
  worship, market, community) are listed one by one, read at the worst cell of their footprint.
  Outputs `buildings_<area>_counts.csv`, `buildings_<area>_reported.csv`, `buildings_<area>.gpkg`
  and the poster `buildings_<area>.png`: 3D hexagons over the relief, reported places as named
  dots. Both sources need an `origin`; the config check stops early without one.
- `render_poster(..., overlay=)`: a drawing step over the rivers and under the place names.

## 0.15.0

Added
- `scripts/release.py`: one data pack per area from its newest finished run (or given run
  folders): outputs, README (file descriptions from OUTPUTS.md, inputs with origin and
  SHA-256, licence, how to cite, how to rebuild), manifest.csv with SHA-256, a dataset
  CITATION.cff, the settings used, and Zenodo metadata next to each zip. Inputs are referenced,
  not copied. `--compact` for scaled 16-bit GeoTIFFs with overviews.

## 0.14.0

Added
- `floor` map, "Above the water: how high to build the floor": deepest water estimated across
  the storms plus a freeboard, or a minimum from HAND for low land where no water was seen;
  poster, GeoTIFF, CSV, viewer layer, report line, and `floor_<area>.html`, an interactive page
  (freeboard slider, low-land rule on/off, tap or keyboard to read a place; self-contained,
  CSP with hashes, mobile layout, signature and How to cite).
- `scripts/floor_pages.py`: joins the floor pages of several runs into one page with a map
  selector; the freeboard and low-land choice carry over between maps.

Changed
- Each storm's outline and depth are computed once per run and shared by the depth, compare
  and floor maps.

Fixed
- Depth: an outline with water in the box but no real shore crashed the run; it now gives
  no depth for that water.

## 0.13.0

Added
- `hand.buffer_km`: HAND is routed on the area grown by this many km on every side, then cut
  back to the area, so land that drains out of a small box (a close-up such as Choloma) is
  measured against the rivers just outside instead of left blank. 0 = off (as before). The
  extra DEM tiles go to provenance.

## 0.12.1

Fixed
- Comparison map: event labels are used whole ("Water only during Sara", "Water both
  times", "Water only after Sara"); before, "after" was cut out and "during" labels read
  wrong. Areas under 10 km² are shown with one decimal.
- Posters: the footer grows with the credits and the colour key, so a long credit block no
  longer reaches the graph labels or runs into the key.
- Locator inset: nearly opaque (`locator.opacity`, default 0.96), so river lines no longer
  show through it.

## 0.12.0

Added
- `scripts/new_area.py`: adds an area to catalogs/areas.csv with its box taken from a vector
  layer (e.g. an EMS area of interest) plus a margin, and its UTM zone; for close-ups such as
  Choloma. Never overwrites an existing id; checks accents.

## 0.11.1

Added
- Depth events: `footprint:` (the mapped area is limited to the satellite image footprint,
  e.g. EMS `imageFootprintA`) and `exclude:` (areas subtracted from the mapped area, e.g.
  polygons marked "not analysed", with a `where:` filter). Both recorded in provenance.

## 0.11.0

Added
- `depth.compare: [FIRST, SECOND]`: map of the water after two events (first only, both,
  second only, dry), only where both outlines were mapped; poster with key and graph,
  GeoTIFF, CSV, viewer layer, and a line in the report.

## 0.10.2

Fixed
- Depth poster: the line explaining the grey (outside the outline's area) was missing from
  the poster credits (it was only in the viewer).
- Poster footer: a long credit block uses longer lines, so it stays clear of the graph.

## 0.10.1

Fixed
- Depth: an unzipped package (a folder) as the outline path stopped the map ("Is a
  directory"). Folders work: one SHA-256 per file actually read goes to provenance.

## 0.10.0

Added
- `depth` map: estimated water depth after a storm, from a downloaded flood outline (Copernicus
  EMS, UNOSAT, any polygon or raster; read from .zip packages too, with a layer pattern and
  attribute filter) and the DEM, by the FwDET method with the waterline taken halfway between
  wet and dry cells. Optional area of interest: land outside it is grey, not dry. Outputs a
  poster per event, GeoTIFF, depth classes and observed water against HAND (CSV), a viewer
  layer, and the outline files with their origin and SHA-256 in provenance and the report.
- Posters and viewer: `mask_color` takes a list of masks (dry, not mapped, water).

Changed
- HAND is computed once per run and shared by the hand and depth maps.

## 0.9.4

Added
- `config/template.yaml` and `scripts/new_config.py`: a config per valley in one command
  (`python scripts/new_config.py SULA`, `--dem copernicus`, `--events`, `--year`,
  `--image-dates`). Reads the valley and region from catalogs/areas.csv, lists the FABDEM
  tiles, fills `dem.origin` from the download record, and checks the result as a run would.
- `scripts/get_fabdem.py`: FABDEM tiles from the Hugging Face mirror, with a download record.

## 0.9.3

Added
- Config guard: a key repeated in the same block (e.g. two `report:` blocks) stops the run
  and names both lines, instead of YAML silently keeping only the last one.

## 0.9.2

Changed
- North star in the title band, right end (`render.north_star.placement: header`, the new
  default), so it never hides coast or water. `placement: map` puts it back in the map corner.

## 0.9.1

Fixed
- Poster footer: credits sit just above the signature line and grow upward, so a longer
  block (a note, the FABDEM credit) no longer runs over the signature.
- North star: its box keeps the star's shape in inches, so on tall maps it sits at the
  top-right corner instead of lower down.

## 0.9.0

Added
- `dem.source: fabdem`: FABDEM V1-2 (bare earth) from the downloaded zip or tiles, with
  `dem.origin` required. The run stops unless `report.map_license` keeps FABDEM's
  CC BY-NC-SA terms and the dem/elevation/hand credits name FABDEM.
- Lakes and lagoons: flat water in the DEM (`hand.water`) is painted as water, used as an
  outlet for routing and kept out of the valley-floor graphs; `lake_km2` in provenance.
- `hand_note` column in areas.csv: a one-line note first in the HAND credits (e.g. levees).
- `locator.names_catalog` (catalogs/admin_names.csv): names to show when the boundary file
  has lost its accents.
- Encoding guard: garbled accents in the config or any catalog stop the run, naming the row.

Fixed
- HAND: land draining off the map edge before a river read 0 m (blue ticks along the frame);
  it is now left blank (`off_map` band in the GeoTIFF, `off_map_cells` in provenance).
- Scale bar: the length label ("10 km") no longer hangs past the box.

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
