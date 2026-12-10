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
| `hand_<area>.tif` | bands `elevation_m`, `hand_m`, `upstream_area_km2`, `stream` (1/0), `sea` (1/0), `lake` (1/0), `off_map` (1/0: drains off the map, no HAND) |
| `hand_<area>_classes.csv` | `hand_min_m, hand_max_m, area_km2, share_of_floor_pct` (valley floor; empty max = open top class) |
| `depth_<area>_<event>.png` | poster: estimated water depth after the event, from an observed flood outline |
| `depth_<area>_<event>.tif` | bands `depth_m`, `water_level_m`, `flood_observed` (1/0), `shore` (1/0: shore cells used), `mapped` (1/0: inside the outline's area of interest), `hand_m` |
| `depth_<area>_<event>_classes.csv` | `depth_min_m, depth_max_m, area_km2, share_of_flooded_pct` |
| `depth_<area>_<event>_by_hand.csv` | `hand_min_m, hand_max_m, land_km2, flooded_km2, flooded_share_pct` (observed water against HAND, mapped land only) |
| `compare_<area>_<first>_<second>.png` | poster: water after two events compared (first only, both, second only), where both outlines were mapped |
| `compare_<area>_<first>_<second>.tif` | band `class_0dry_1first_2both_3second` (NaN = not mapped both times, or permanent water) |
| `compare_<area>_<first>_<second>.csv` | `class, event_ids, area_km2` (`first_only`, `both`, `second_only`, `dry`, `not_compared`) |
| `floor_<area>.png` | poster: how high to raise the floor (deepest water seen + freeboard, or a low-land minimum from HAND) |
| `floor_<area>.tif` | bands `raise_m`, `max_observed_depth_m`, `deepest_event_1based`, `source_0none_1water_2lowland`, `hand_m` |
| `floor_<area>_classes.csv` | `class, area_km2, from_observed_water_km2, from_low_land_km2` |
| `floor_<area>.html` | interactive page: freeboard slider, low-land rule on/off, tap to read; several joined with `scripts/floor_pages.py` |
| `buildings_<area>.png` | poster: 3D hexagons, height = a ratio (default: storms that left its buildings under water / storms whose outline covered them), colour = raise of the deepest quarter; reported places as named dots |
| `buildings_<area>_counts.csv` | `source, measure, item, buildings`: per source (`estimate`, `reported`) the count by floor class, under water / not mapped per storm, and reported places by category |
| `buildings_<area>_reported.csv` | one row per reported place (OpenStreetMap): `name, category, osm_tag, osm_id, lon, lat, raise_m, floor_class, max_depth_m, deepest_event, under_water_<event>…, storms_under_water_of_mapped, hand_m, read_at`. ODbL 1.0, © OpenStreetMap contributors |
| `buildings_<area>_by_area.csv` | per municipality (part inside the box): `area, buildings_in_box, need_higher_floor, pct_of_area_buildings, pct_of_all_that_need_it, under_water_in_any_storm, pct_under_water, chance_pct_storms_under_water_of_mapped, reported_places, reported_need_higher_floor, reported_under_water` |
| `buildings_<area>.gpkg` | layers `reported` (as the CSV; ODbL) and `estimate` (one point per building centre with its values, including `storms_under_water` and `storms_mapped`; ODbL for OpenStreetMap, CC BY 4.0 for Google) |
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
