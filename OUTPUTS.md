# Outputs: the shared contract of the SDG13-HND series

SDG13-HND-FLOOD and SDG13-HND-DROUGHT write their results in one shared format, so the
two can be read together later (e.g. valleys that live through both drought and flood,
or the same CHIRPS series read from its dry tail and from its wet tail).
**Keep this file the same in both repositories.** A change here is a change in both.

## Shared rules

| Rule | Value |
|---|---|
| Join keys | `area_id` / `region_id` from `catalogs/areas.csv` (same codes in both repos) and `date` (ISO `YYYY-MM-DD`) or `month` (1-12) |
| Run folder | `output/<area_id>_<YYYYMMDDTHHMMSSZ>/` |
| Map grid | UTM of the area (`utm_epsg` in the catalog; 32616 for most of Honduras), metres |
| GeoTIFF | float32, NaN = no data, deflate, band names stored as band descriptions |
| CSV | UTF-8 with BOM (`utf-8-sig`), comma separated, header row, numbers with `.` |
| GeoPackage | in the map's UTM CRS; shared layer names below |
| Rain normal | CHIRPS v3 monthly, `rain.normal_years: [1991, 2020]`; a target or storm year inside it is left out of the normal and recorded as `normal_years_excluded` |
| Units in names | `_mm`, `_pct`, `_c` (°C), `_m`, `_km2` |
| Provenance | `provenance.json` per run, keys below; one row per run in `output/run_log.csv` |

## Files written by both series (identical format)

| File | Content |
|---|---|
| `rain_<region>.png` | poster: rain of the period months as % of normal |
| `rain_<region>.tif` | bands `rain_target_mm`, `rain_normal_mm`, `rain_pct_of_normal`, `rain_diff_mm` |
| `rain_<area>_monthly.csv` | `month, target_mm, normal_mm, pct_of_normal` (valley floor) |
| `image_<area>.png`, `falsecolor_<area>.png` | satellite view: true colour and false colour (NIR, red, green) |
| `image_<area>.tif` | bands `red_reflectance`, `green_reflectance`, `blue_reflectance`, `nir_reflectance` (0-1) |
| `image_<area>_scenes.csv` | `scene_id, mgrs_tile, date, cloud_cover_pct, processing_baseline` |
| `<series>_<area>.html` | interactive viewer (`flood_` or `drought_`), same page in both series |
| `provenance.json` | see below |
| `report_<area>.pdf` | run report: key numbers, files, data origins, settings, how to reproduce and cite, posters (flood from 0.8.0, drought from 0.9.0) |

## Files of the drought series only

| File | Content |
|---|---|
| `ndvi_<area>.png` / `.tif` | bands `ndvi_target`, `ndvi_normal`, `ndvi_change` |
| `ndvi_<area>_summary.csv` | `zone, median_change, median_target, median_normal, n_pixels` |
| `temperature_<region>.png` / `.tif` | bands `t2m_target_c`, `t2m_normal_c`, `t2m_diff_c` |
| `temperature_<area>_monthly.csv` | `month, target_c, normal_c, diff_c` |

## Files of the flood series only

| File | Content |
|---|---|
| `elevation_<area>.png` | poster: height above sea level, valley-floor slope graph |
| `elevation_<area>.tif` | bands `elevation_m`, `slope_pct` |
| `elevation_<area>_slope.csv` | `slope_min_pct, slope_max_pct, area_km2, share_of_floor_pct` (valley floor) |
| `hand_<area>.png` | poster: height above the nearest river |
| `hand_<area>.tif` | bands `elevation_m`, `hand_m`, `upstream_area_km2`, `stream` (1/0), `sea` (1/0) |
| `hand_<area>_classes.csv` | `hand_min_m, hand_max_m, area_km2, share_of_floor_pct` (valley floor; empty max = open top class) |
| `storm_<region>.png` | poster: total rain of the storm event(s) |
| `storm_<region>.tif` | bands `storm_total_mm`, `normal_month_mm`, `storm_pct_of_normal_month` |
| `storm_<area>_daily.csv` | `date, rain_mm, event_id` (valley floor; empty `event_id` = not a storm day) |
| `flood_<area>.gpkg` | layer `rivers` (HydroRIVERS fields `HYRIV_ID, MAIN_RIV, UPLAND_SKM, ORD_FLOW, ORD_STRA, DIS_AV_CMS`) |

Locator map (both series, when on): `locator_<area>.<formats>`; provenance record
`locator` with `boundaries_file, boundaries_sha256, boundaries_origin, highlight_valley`.

Shared GeoPackage layer names, for when the drought series writes one too: `rivers`
(HydroRIVERS fields as above), `extent` (the map frame: `area_id, title, area_km2`).

## provenance.json (both series)

Top-level keys: `run_id, timestamp_utc, pipeline, script_version, git_commit, python,
platform, packages, config_path, config_sha256, config, areas {area, region}, maps, outputs`.
`maps` holds one record per map (keyed by map name) with at least `sources`; the rain
record has `target_year, months_requested, months_used, months_missing, normal_years,
normal_years_complete, resampling, valley_pct_of_normal` (flood also
`normal_years_excluded`). Local inputs record their origin (`name, url`, recommended
`obtained, license`) and the file's SHA-256.

`output/run_log.csv`: `run_id, timestamp_utc, script_version, git_commit, area_id,
region_id, config_sha256, maps, outputs`.
