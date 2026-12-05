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
  floor_max_m` (valley floor = ground at or below this, used for the graphs and CSVs).
  The region should include the upstream basin, since the rain that floods the valley
  falls there too.
- `catalogs/places.csv`: labelled points (`area_ids` separated by `;`). **Check the
  coordinates before publishing**; they were typed in, not taken from a gazetteer.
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
- **Stream burning** lowers the DEM by `burn_m` along HydroRIVERS lines before routing,
  so the routing follows the known channels on the flat valley floor. HAND is then
  measured on the original DEM.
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

## Methods cited

- Barnes, R., Lehman, C., Mulla, D. (2014). Priority-flood. Computers & Geosciences 62,
  117-127. doi:10.1016/j.cageo.2013.04.024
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
