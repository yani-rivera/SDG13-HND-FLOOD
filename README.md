# Flood series: where the river reaches first, and the rain that brings it

A pure-Python pipeline for the flood side of a valley — the twin of SDG13-HND-DROUGHT.
Same poster frame (shared with SDG11-TANAKA-STYLE), same grid, same rain normal and the
same output format (see `OUTPUTS.md`), so the two series can be analysed together.

| Map | What it shows | Data | Grid |
|---|---|---|---|
| `elevation` | Height above sea level, with a graph of how flat the valley floor is | Copernicus DEM GLO-30 | valley, 30 m |
| `hand` | Height above the nearest river (HAND): how many metres the land sits above the stream its water drains to. Low = the river reaches it first. Rivers on top. | Copernicus DEM GLO-30, HydroRIVERS | valley, 30 m |
| `rain` | Rain of the period months as % of the normal (same as the drought series) | CHIRPS v3 monthly | region, ~5 km data |
| `storm` | Total rain of the storm event(s), and as % of a normal month; daily bars with the storm days marked | CHIRPS v3 daily (`rnl`) | region, ~5 km data |
| `image` | The valley in the weeks after the storms: true colour, plus a false-colour companion where water and wet ground show dark | Sentinel-2 L2A, Planetary Computer | valley, 20 m |

Every poster can carry a **locator map** (Honduras, its departments, the map frame), and
each run writes it on its own too (`locator_<area>.png`).

Why both `elevation` and `hand`: a valley floods because it is **low** (near the sea, the
river cannot drain fast and the sea can push back), **flat** (water spreads out and stays
instead of running off) and **close above its rivers** (HAND). Elevation shows the first,
its slope graph the second, HAND the third.

It runs the same on Windows, macOS and Linux: no OS-specific tools, no VM, no account.

## Interactive viewer

Every run also writes **one self-contained HTML page** (`flood_<area>.html`) with every
map of the run as a layer: switch between the valley and the region, switch maps, tap or
click to read the values under the finger (height above sea and slope, height above the nearest river, storm rain and % of a normal month, rain as % of normal), see each map's graph (box plots,
lollipops or bars) in the side panel, change the opacity, and turn rivers,
places and relief on and off. The legend, the summary line, the credits of the map shown,
the locator map and links to the run's files are in the side panel.

- **Self-contained and offline:** images and data are embedded; nothing is loaded from
  the internet (no tiles, fonts or scripts), so it opens from a USB stick or GitHub Pages.
- **Secure:** a Content-Security-Policy with hashes allows only the page's own script
  and style; every text is set as plain text, never parsed as HTML.
- **Desktop and phone:** drag to move, pinch or scroll to zoom; the panel moves under the
  map on a phone; keyboard: arrows, + and -, 0 resets, Enter reads the centre.
- **Size:** about 5 MB on the test data. Map images are WebP (`viewer.image_format: png`
  for lossless, larger files); `viewer.max_px` and `viewer.value_px` set the detail.
- Same viewer module and page as SDG13-HND-DROUGHT, so the two series look and work alike.

## The download cache

Downloads are kept in `data/raw/` and reused. After every run, `data/raw/cache_manifest.csv`
(utf-8-sig) records each cache file the run used: dataset, year, scene settings, size, when
it was made, when it was last used and by which run. To look after the cache:

```bash
python scripts/cache.py list      # every cached file: in use / stale / partial / kept
python scripts/cache.py clean     # moves stale and partial files to data/raw/_to_delete/
python scripts/cache.py clean --yes   # deletes them instead
```

- **in use**: matches your current settings. **stale**: a satellite composite made with
  other scene settings, or with the older names without settings; never read again with
  this config. **partial**: an interrupted download. **kept**: relief, monthly and daily
  rain windows, reused whenever the same area and months come up.
- `clean` only touches stale and partial files; check `_to_delete/` and delete it yourself.
- Don't run `clean` while a run is downloading (its `.part` file would be moved).
- Status is judged against `config/config.yaml` (or `--config`): if you switch between
  configs with different scene settings, a file stale for one may be in use for the other.

## Install

```bash
conda env create -f environment.yml
conda activate flood
```

or `pip install -r requirements.txt` in a virtual environment. The first `hand` run
compiles the routing code (numba), which takes a few seconds once.

### HydroRIVERS (local file)

Download HydroRIVERS v1.0 for North and Central America from HydroSHEDS, unzip it, set
`rivers.path` to the `.shp` (or `.gdb` with `rivers.layer`), and fill in `rivers.origin`
(at least `name` and `url`). The run stops before any download if the origin is missing.
Only the lines inside the region are read. `rivers.source: none` turns rivers off.

### FABDEM (local files, optional)

`dem.source: fabdem` uses FABDEM V1-2, Copernicus GLO-30 with forests and buildings
removed (bare earth), which suits HAND on farmed and built-up valley floors. Download the
10x10 degree zip from the University of Bristol
(https://data.bris.ac.uk/data/dataset/s5hqmjcdj8yo2ibzi9b4ew3sn); Honduras is in
`N10W090-N20W080_FABDEM_V1-2.zip`. Put the zip (or its unzipped `.tif` tiles) in
`dem.fabdem_dir`; the pipeline reads only the tiles it needs, straight from the zip.
Fill in `dem.origin` (at least `name` and `url`).

**Licence:** FABDEM is CC BY-NC-SA 4.0, so maps and data made from it must be shared under
the same terms and not for commercial use. The run stops unless `report.map_license` keeps
them (e.g. `CC BY-NC-SA 4.0`), and unless the `dem`, `elevation` and `hand` credit lines
name FABDEM. Copernicus (`dem.source: copernicus`) keeps the maps under CC BY 4.0.

## Run

```bash
python scripts/run.py                         # all maps in config/config.yaml
python scripts/run.py --only hand             # one map
python scripts/run.py --only storm,rain
python scripts/run.py --config config/sula.yaml
python scripts/run.py --refresh               # download again, ignore caches
```

Every run writes to `output/<area_id>_<time>/` (all files in `OUTPUTS.md`):

| File | Content |
|---|---|
| `hand_<area>.png` / `.tif` / `_classes.csv` | HAND poster; GeoTIFF with `elevation_m`, `hand_m`, `upstream_area_km2`, `stream`, `sea`; area per class |
| `flood_<area>.gpkg` | the rivers (layer `rivers`), with HydroRIVERS fields |
| `rain_<region>.png` / `.tif`, `rain_<area>_monthly.csv` | as in the drought series |
| `storm_<region>.png` / `.tif`, `storm_<area>_daily.csv` | storm total, normal month, % of normal; valley-floor rain per day |
| `image_<area>.png`, `falsecolor_<area>.png`, `image_<area>.tif`, `image_<area>_scenes.csv` | satellite view and its scenes |
| `flood_<area>.html` | the interactive viewer (all maps as layers) |
| `provenance.json` | script version, git commit, packages, config and its hash, sources, the HydroRIVERS origin and file hash, settings of every map |

### Boundaries for the locator map (local file)

Download the OCHA COD-AB administrative boundaries of Honduras from HDX, keep the
department level (admin 1), set `locator.boundaries.path` (and `layer` if the file has
several), `name_field: ADM1_ES`, and fill in `locator.boundaries.origin`. `highlight:
overlap` fills every department holding at least 10 % of the land in the frame (Colón and
Yoro for Aguán, if the box reaches that far); `auto` fills only the one at the centre;
or name them. Names match exactly, accents and Ñ included. Set `show` and `standalone`
to false (or delete the block) to switch it off.

### Offline test

```bash
python tests/make_synthetic.py
python scripts/run.py --config tests/config_synthetic.yaml     # writes to output/tests/
```

Invented valley, rivers, rain and image; the posters say so in their credits.

## Water depth (optional map)

`depth` estimates how deep the water was after a storm, from a flood outline you download
and the DEM (FwDET method, Cohen et al. 2018, 2019). Good outlines for Eta and Iota:

- **Copernicus EMS Rapid Mapping**: EMSR481 (Eta) and EMSR482 (Iota), "Delineation"
  products, Vector Package (.zip) - https://mapping.emergency.copernicus.eu
  The flood is the `observedEventA` layer; give the `areaOfInterestA` layer as `aoi`.
- **Copernicus EMS Risk and Recovery** EMSN084 (La Lima): includes *maximum water depth*
  maps for Eta and Iota, a check for this estimate.
- **UNOSAT** satellite-detected water (Sentinel-1, 18 Nov 2020, Cortés and Yoro), on HDX.

First Estimate products (FEP) also carry `imageFootprintA` (what the image covered): give it
as `footprint:` so land outside the image is "not mapped", not dry. Areas EMS marks as not
analysed go under `exclude:` (with a `where:` filter if they are a class of a layer).

Put the files in `data/local/flood/`, add `depth` to `maps:` and an entry per event under
`depth.events` (see `new_blocks.yaml`). Each file needs its `origin`. Without an `aoi`, land
outside the outline counts as dry; with it, land outside is grey ("not mapped") and the
edge of the mapped area is not taken as a shoreline.

**Two storms compared:** with `depth.compare: [ETA, IOTA]` the run also makes a map of where
the water was after the first only, after both, and after the second only, counted only
where both outlines were mapped. Land under water both times is where water stays or comes
back; it may also be water from the first storm that had not drained yet.

How it works: the water level at the shore is the ground height halfway between the last
wet cell and the dry land next to it; dry specks inside the flood are filled, shores near
the end of the mapped area are left out, the levels are smoothed along the shore, and every
flooded cell takes the level of its nearest shore cell; depth = level - ground. On invented
data with a known level it recovers the depth within 0.14 m in 95% of cells. On real data
it is only as good as the DEM and the outline: radar misses water under trees and between
buildings, and the outline shows one moment, not always the peak.

## Above the water: how high to build (optional map)

`floor` turns the flood maps into guidance: for each cell, how high to raise the floor so it
stays dry in floods like the ones observed. The recommendation is the larger of
- the deepest water estimated there across the storms (the depth map) plus a **freeboard**,
  the "just in case" height that covers DEM error and a storm a little bigger than these; and
- a minimum from the height above the nearest river (`hand_rule`) for low land where no water
  was seen (radar misses water between buildings and under trees).

It is guidance from these storms, not a building code; the poster and the page say so. The
run writes a poster, a GeoTIFF, a CSV, a viewer layer and `floor_<area>.html`, an interactive
page where people move the freeboard and switch the low-land rule and see the map, the areas
and the reading under the finger change. Join the pages of several valleys into one, with a
map selector:

```bash
python scripts/floor_pages.py "output/SULA_*/floor_SULA.html" "output/CHOLOMA_*/floor_CHOLOMA.html" \
    "output/AGUAN_*/floor_AGUAN.html" --out docs/floor.html
```

The page uses coarser cells than the poster and keeps the deepest water and the lowest land of
each, so its areas are on the safe side.

## Buildings: how many, and which ones we know of (optional, with floor)

Add a `buildings:` block (see `config/template.yaml`) and the floor map also counts buildings.
Both parts can come from the Geofabrik extract (`honduras-latest.osm.pbf`):

- **estimate**: the buildings to count, every OSM way or relation tagged `building=*`, read at
  its centre. OpenStreetMap has only what people have mapped, so the count is a lower bound.
  Google Open Buildings v3 (HDX `.csv.gz`, CC BY 4.0, detected from imagery in May 2023) can be
  used instead, with a confidence filter.
- **reported**: places people mapped with a type: schools, health centres, shelters, churches,
  markets, community buildings. Each one is listed by name, read at its worst cell (deepest
  water, highest raise).

The run writes `buildings_<area>.png`, a counts CSV, a CSV of the reported places and a
GeoPackage. On the poster each hexagon's **height is a ratio**, so a city and a village compare
fairly: by default the **chance**, the storms that left its buildings under water out of the
storms whose outline covered them (`poster.height`: also `mean_raise`, `share`, `count`). Its
**colour** is how high to build for the deepest quarter of its buildings that need it. Places
the outlines mapped and found dry lie flat ("we looked, no water came"); places no outline
covered are left out (no record). Reported places are filled dots where a storm put them under
water, and rings where the raise comes only from the height above the nearest river. Outlines of the same storm count
once: give them the same `storm:` in `depth.events` (e.g. Sara on 16 and 22 November). The
chance is a record of these storms, not a probability of the next one.

**Updating**: download a newer extract over the old file, change `origin.obtained`, re-run.
Each run reads the date of the data from inside the `.pbf` (Geofabrik's replication
timestamp), prints it, puts it in the credits ("OpenStreetMap data as of …") and records it with
the file's SHA-256 in the provenance, so every output says which version it used. Files with no
date inside (a CSV, a GeoPackage) record the file's modified date and say so.

Licences: the list of reported places is a database made from OpenStreetMap, so it stays under
the ODbL with "© OpenStreetMap contributors"; counts and maps carry the credit.

### Buildings by municipality

Municipalities set the building rules, so the buildings are also counted by municipality
(`buildings.by_area`, a local boundary file such as OCHA COD-AB Honduras admin level 2, with
its origin). `buildings_<area>_by_area.csv` gives, for the part of each municipality inside
the map box, two percentages: **of its own buildings** (of every 100 buildings in La Lima, how
many need a higher floor: compares big and small towns fairly) and **of all that need it in
the valley** (where the problem is concentrated), plus under water in any storm, the chance,
and the reported places. The poster graph shows one bar per municipality (the first
percentage). Municipalities with few buildings in the box are grouped as "Other areas".

## Colours: themes and palettes

`render.theme` turns the posters light or dark with one word: `night` (dark frame, light map,
the look so far), `paper` (light, for print) or `dark` (dark frame and map, relief lit from the
north-west). Add your own in `config/themes.yaml`; change single colours in
`render.theme_overrides`.

Every map's colours take a palette spec, from the same palettes module as SDG11-TANAKA-STYLE:
scientific colour maps (`crameri:oslo`, `cmocean:deep`, `colorcet:...`), CARTOColors,
ColorBrewer, Tol, Okabe-Ito, matplotlib, and your own saved palettes
(`custom:arrecife`, in `catalogs/palettes_custom.yaml`). Lists of hex colours and matplotlib
names keep working. A palette that asks to be cited (Crameri, cmocean...) is credited on the
poster by itself. On the floor and buildings posters the palette colours the classes to raise;
"no raise" is the theme's dry land.

```bash
python scripts/palettes_cli.py list --source crameri     # what is there
python scripts/palettes_cli.py show crameri:oslo --n 5   # proof sheet + colour-blind check
python scripts/palettes_cli.py create --name "mi paleta" --colors "#2f4a3a" "#7d9471" "#cfc6a4"
python scripts/palettes_cli.py poster output/SULA_*/buildings_SULA.png   # check a finished poster
```

On a dark map, keep the strongest class the lightest (no `reverse`), or it fades into the
ground. The interactive pages keep their own colours for now.

## Sharing the data: one pack per area

Two products per valley, each its own pack and Zenodo record:

```bash
python scripts/release.py SULA                    # both: ..._SULA_flood_v<version>.zip and ..._SULA_floor_v<version>.zip
python scripts/release.py SULA --product flood    # only the flood profile (as for the Aguán)
python scripts/release.py SULA --product floor    # only "Above the water" (floor, buildings, municipalities)
```

Each pack takes the newest finished run that has its maps. Every file has its own licence in
the README and `manifest.csv`: the maps carry `report.map_license` (CC BY-NC-SA 4.0 with
FABDEM); the tables of OpenStreetMap places (`buildings_*_reported.csv`, `buildings_*.gpkg`)
stay under the ODbL 1.0, as that licence asks. Upload each zip with its `zenodo_*.json`.


```bash
python scripts/release.py SULA CHOLOMA AGUAN            # newest finished run of each
python scripts/release.py SULA --compact                # smaller GeoTIFFs
```

Writes `release/SDG13-HND-FLOOD_<AREA>_v<version>.zip` and `release/zenodo_<AREA>.json`
(metadata to paste into a Zenodo upload; add the community there). Each pack holds the run's
outputs plus a README (files, inputs with where they came from and SHA-256, licence, how to
cite, how to rebuild), `manifest.csv` with every file's SHA-256, a dataset `CITATION.cff` and
the settings used. Inputs (FABDEM, outlines, HydroRIVERS, CHIRPS) are referenced, not copied.
`--compact` stores heights and depths as scaled 16-bit integers (1 cm steps) in tiled
GeoTIFFs with overviews: about a third smaller, finer than the DEM's accuracy.

## A config for a new valley

Shared settings live in `config/template.yaml`; change them there. To make a config for a
valley, first add its two rows (valley and `<ID>_REGION`) to `catalogs/areas.csv` in a UTF-8
editor, then:

```bash
python scripts/new_config.py SULA                    # FABDEM (default)
python scripts/new_config.py AGUAN --dem copernicus  # Copernicus, maps under CC BY 4.0
```

For a close-up (e.g. one town an EMS product mapped), add its box from the product's area
of interest, then make its config with the region of the valley around it:

```bash
python scripts/new_area.py CHOLOMA --title "CHOLOMA" --subtitle "Cortés" \
    --from data/local/flood/EMSR778_AOI10_DEL_PRODUCT_v1 --match "*areaOfInterestA*.shp" --floor-max 100
python scripts/new_config.py CHOLOMA --region SULA_REGION
```

`new_config.py` writes `config/<id>.yaml` (never over an existing one without `--force`), prints the FABDEM
tiles to fetch with `python scripts/get_fabdem.py <tiles>`, and fills in `dem.origin` from
`data/local/fabdem/download_record.csv` once they are downloaded (run it again with `--force`).

## Change the config

| I want to… | Change |
|---|---|
| another valley | `area_id` / `region_id` (AGUAN, SULA in the catalog; add rows for more) |
| other storms | `storm.event_ids` (rows of `catalogs/events.csv`) |
| CHIRPS daily from IMERG instead of ERA5 | `rnl` → `sat` in `storm.url_template` (twice) |
| other rain months | `period.target_year`, `period.months` |
| a denser or sparser stream network | `hand.stream_threshold_km2` (smaller = more streams = lower HAND) |
| no stream burning | `hand.burn_m: 0` |
| other HAND classes | `hand.class_edges_m` |
| other height classes or slope classes | `elevation.class_edges_m`, `elevation.slope_edges_pct` |
| locator corner, size or departments | `locator.corner`, `locator.size`, `locator.highlight` |
| other weeks for the satellite view | `imagery.dates` |
| colours | `render.hand.colormap`, `render.storm.colormap`, `render.river_color`, `render.sea_color` |

## Catalogs

Names, boxes, points and storm dates live only here.

- `catalogs/areas.csv`: `area_id, title, subtitle, west, south, east, north, utm_epsg,
  floor_max_m` (valley floor = ground at or below this, used for the graphs and CSVs),
  and an optional `hand_note`: one sentence shown first in the HAND map's credits, e.g.
  levees the 30 m DEM cannot see.
  The region should include the upstream basin, since the rain that floods the valley
  falls there too.
- `catalogs/places.csv`: labelled points (`area_ids` separated by `;`). **Check the
  coordinates before publishing**; they were typed in, not taken from a gazetteer.
- `catalogs/admin_names.csv` (optional, `locator.names_catalog`): `name_in_file,
  name_shown`, for boundary files whose names lost their accents ("Cortes" shown as
  "Cortés"). `locator.highlight` matches either name.
- **Encoding:** every catalog and the config are checked for garbled accents ("Cort√©s",
  "CortÃ©s"), which appear when a UTF-8 file is opened and saved by a program that read it
  as another encoding (often Excel on a Mac, with CSVs that have no BOM). The run stops and
  names the row. Edit catalogs in a UTF-8 editor; save CSVs as UTF-8 with BOM.
- `catalogs/events.csv`: `event_id, name, start, end, note`. Windows are the days of rain
  over Honduras, a day wider each side; the note says where they come from.

## Data notes

- **HAND** follows Rennó et al. (2008) and Nobre et al. (2011): every cell is measured
  against the stream cell its water first reaches, along the flow path (not the nearest
  river in a straight line). Depressions are filled with priority-flood (Barnes et al.
  2014); on flats each cell drains back along the path the flood came from, so no
  artificial slope is added. Negative values from pits in the DEM are set to 0.
- **Copernicus GLO-30 is a surface model**, not bare ground: buildings and tree canopy
  raise it, so HAND reads too high in towns and forests, and lines of trees can hide
  small channels. Read the low classes on open farmland with the most confidence.
- **Lakes and lagoons:** GLO-30 (and FABDEM) set each water body to one flat height. Flat
  patches of at least `hand.water.min_km2` are treated as water: painted like the sea,
  used as outlets for the routing (land around a lagoon is measured against the lagoon),
  and kept out of the valley-floor graphs. Recorded in provenance (`lake_km2`).
- **Land that drains off the map** before reaching a river has no known HAND (its river is
  outside the box), so it is left blank instead of reading 0 m at the edge. Widen the box
  if blank areas reach into the valley.
- **Close-ups:** in a small box much of the land drains out of the box before it reaches a
  river. Set `hand.buffer_km` (e.g. 5) to route on a larger area and cut back to the box.
- **Stream burning** lowers the DEM by `burn_m` along HydroRIVERS lines before routing,
  so the routing follows the known channels on the flat valley floor. HAND is then
  measured on the original DEM. HydroRIVERS is drawn from ~500 m data, so on a meandering
  floor its lines can sit off the real channel; there the burned path, not the real one,
  becomes the drainage. Compare with `burn_m: 0` on such valleys.
- **The stream threshold** sets what counts as "a river". 5 km² keeps small creeks; a
  larger value maps height above the main rivers only.
- **Storm rain** is the sum of the storm days present; missing days are listed in the run
  messages and in provenance. The "normal month" is the 1991–2020 mean of the month(s) the
  storms fell in, without the storm year.
- **CHIRPS is land only**: sea and no-data areas of the rain maps show in the sea colour.
- **The satellite view after a storm** is a median of the clear pixels in the window, so
  short-lived water may not show; standing water and fresh mud do. Clouds are masked
  per pixel; gaps that stayed cloudy show as flat grey.

## Layout

```
config/config.yaml        all settings
catalogs/                 areas, places, events
scripts/run.py            runs the series
scripts/flood_pipeline/
  config.py               config and catalogs, early checks
  grid.py                 map grid (UTM) and reprojection          (as drought)
  dem.py                  Copernicus GLO-30 window, hillshade       (as drought)
  hydro.py                fill, flow directions, accumulation, HAND (numba)
  locator.py              locator map (same module as SDG11-TANAKA-STYLE)
  web.py                  interactive viewer (same module as the drought series)
  cache.py                cache record and housekeeping (same module as the drought series)
scripts/cache.py          list / clean the download cache
  viewer_template.html    the viewer page
  rivers.py               HydroRIVERS: read, draw, burn, GeoPackage layer
  monthly.py              monthly handling, normal without the target year
  rain.py                 CHIRPS v3 monthly                         (as drought)
  daily.py                CHIRPS v3 daily for the storm map
  sentinel2.py            scene search, with an optional date window
  imagery.py              satellite composite                       (as drought)
  series.py               the five maps
  render.py, legend.py    poster frame, rivers, sea, colour scale
  chart.py                monthly lollipops, daily storm bars, HAND classes
  outputs.py              GeoTIFF, CSV and GeoPackage writers
  provenance.py           provenance.json and run log
tests/                    synthetic data and its config
OUTPUTS.md                the shared output contract (same file in the drought repo)
```

## Data credits

- Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH
  2014-2018, provided under COPERNICUS by the European Union and ESA.
- Lehner, B., Grill, G. (2013). Global river hydrography and network routing: baseline
  data and new approaches to study the world's large river systems. Hydrological
  Processes 27(15), 2171-2186. HydroRIVERS, www.hydrosheds.org.
- Locator boundaries: the credit and licence of the file you use (OCHA COD-AB from HDX
  for Honduras), set in `locator.boundaries.origin`.
- Funk, C. et al. CHIRPS v3, Climate Hazards Center, UC Santa Barbara.
- Copernicus Sentinel-2 L2A data (ESA), accessed through Microsoft Planetary Computer.

- Optional relief: Hawker, L. et al. (2022). A 30 m global map of elevation with forests
  and buildings removed. Environmental Research Letters 17, 024016.
  doi:10.1088/1748-9326/ac4d4f. FABDEM V1-2, University of Bristol and Fathom, CC BY-NC-SA 4.0.

- Buildings (optional): © OpenStreetMap contributors, ODbL 1.0, extract by Geofabrik; or
  Google Open Buildings v3, Sirko, W. et al. (2021), arXiv:2107.12283, CC BY 4.0.

## Methods cited

- Barnes, R., Lehman, C., Mulla, D. (2014). Priority-flood. Computers & Geosciences 62,
  117-127. doi:10.1016/j.cageo.2013.04.024
- Cohen, S. et al. (2018). Estimating floodwater depths from flood inundation maps and
  topography. JAWRA 54(4), 847-858. doi:10.1111/1752-1688.12609
- Cohen, S. et al. (2019). The Floodwater Depth Estimation Tool (FwDET v2.0). NHESS 19,
  2053-2065. doi:10.5194/nhess-19-2053-2019
- Rennó, C.D. et al. (2008). HAND, a new terrain descriptor using SRTM-DEM. Remote
  Sensing of Environment 112, 3469-3481. doi:10.1016/j.rse.2008.03.018
- Nobre, A.D. et al. (2011). Height Above the Nearest Drainage. Journal of Hydrology
  404, 13-29. doi:10.1016/j.jhydrol.2011.03.051

## Cite

See `CITATION.cff` (GitHub shows a "Cite this repository" button); every viewer page also
carries its own "How to cite" line with the DOI. After the first Zenodo release, put the
concept DOI ("Cite all versions") in `CITATION.cff` so the viewers and the citation point
to every version.

## Licence

MIT (code). Data keep their own licences.
