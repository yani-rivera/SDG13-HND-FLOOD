"""Run the flood series:  python scripts/run.py --config config/config.yaml

Makes the maps listed in the config (or --only elevation,hand,rain,storm,image), each as a
poster, a GeoTIFF and a CSV, plus provenance.json and (optionally) a locator map:
  elevation  height above sea level and the slope of the valley floor (valley)
  hand   height above the nearest river, from the DEM (valley)
  rain   rain of the period months vs the normal (region), as in SDG13-HND-DROUGHT
  storm  rain of the storm event(s) from daily data (region)
  image  satellite view of the valley after the storms
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

from flood_pipeline.config import MAPS, load_area, load_config, load_places, resolve  # noqa: E402
from flood_pipeline.dem import get_dem, hillshade                                     # noqa: E402
from flood_pipeline.grid import area_grid                                             # noqa: E402
from flood_pipeline.provenance import append_run_log, file_sha256, write_provenance   # noqa: E402
from flood_pipeline.rivers import load_rivers                                         # noqa: E402
from flood_pipeline import locator as loc                                             # noqa: E402
from flood_pipeline import web                                                        # noqa: E402
from flood_pipeline import cache                                                      # noqa: E402
from flood_pipeline.config import cache_folders, manifest_path                        # noqa: E402
from flood_pipeline.series import MAKERS                                              # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=str(PROJECT_ROOT / "config" / "config.yaml"))
    ap.add_argument("--only", nargs="+", metavar="MAP",
                    help="maps to make, with spaces or commas: elevation hand rain storm image depth floor "
                         "(overrides maps:)")
    ap.add_argument("--refresh", action="store_true", help="download again, ignore caches")
    args = ap.parse_args()

    try:
        cfg = load_config(args.config)
        maps = ([m.strip().lower() for part in args.only for m in part.split(",") if m.strip()]
                if args.only else list(cfg.get("maps", MAPS)))
        bad = [m for m in maps if m not in MAPS]
        if bad:
            raise ValueError(f"--only: unknown {bad}; choose from {list(MAPS)}")
        cfg["maps"] = maps
        from flood_pipeline.config import check_config
        check_config(cfg)
        from flood_pipeline import signature
        signature.configure(cfg)
        area = load_area(cfg, cfg["area_id"])
        region = load_area(cfg, cfg["region_id"])
    except (ValueError, KeyError, FileNotFoundError) as e:
        sys.exit(f"Config problem (nothing was processed): {e}")

    run_id = f"{area['area_id']}_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    run_dir = resolve(cfg, cfg["output"]["dir"]) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    rcfg = cfg["render"]
    ctx = {"area": area, "region": region,
           "places": load_places(cfg, area["area_id"]),
           "rplaces": load_places(cfg, region["area_id"])}

    print(f"[1/3] Relief ({cfg['dem']['source']}) and rivers")
    dem_sources = []
    crs = f"EPSG:{area['utm_epsg']}"
    try:
        ctx["rivers"] = load_rivers(cfg, region, crs)
    except (ValueError, OSError) as e:
        sys.exit(f"rivers: {e}")
    if ctx["rivers"] is not None:
        print(f"      rivers: {len(ctx['rivers']['geoms']):,} line(s) from "
              f"{Path(ctx['rivers']['path']).name}")
    try:
        lcfg = loc.locator_config(cfg)
        if lcfg["_on"]:
            ctx["locator"] = {"bnd": loc.load_boundaries(lcfg, crs), "lc": lcfg}
    except (ValueError, OSError) as e:
        sys.exit(f"locator: {e}")
    if {"hand", "elevation", "depth", "floor"} & set(maps):
        ctx["grid"] = area_grid(area, cfg["hand"]["resolution_m"])
        ctx["elev"], src, _ = get_dem(cfg, area, ctx["grid"], args.refresh)
        ctx["hill"] = hillshade(ctx["elev"], ctx["grid"].cell_m, rcfg["light_azimuth_deg"],
                               rcfg.get("light_altitude_deg", 45))
        dem_sources += src
    if {"rain", "storm"} & set(maps):
        ctx["rgrid"] = area_grid(region, cfg["dem"]["region_resolution_m"])
        ctx["relev"], src, _ = get_dem(cfg, region, ctx["rgrid"], args.refresh)
        ctx["rhill"] = hillshade(ctx["relev"], ctx["rgrid"].cell_m, rcfg["light_azimuth_deg"],
                                rcfg.get("light_altitude_deg", 45))
        dem_sources += src

    web.start(ctx, cfg)
    print(f"[2/3] Maps: {', '.join(maps)}")
    outputs, records, failed = [], {}, []
    for name in maps:
        print(f"  - {name}")
        try:
            outs, rec = MAKERS[name](cfg, ctx, run_dir, args.refresh)
        except (RuntimeError, ImportError, OSError) as e:
            print(f"    could not make the {name} map: {e}")
            failed.append(name)
            continue
        outputs += outs
        records[name] = rec

    if ctx.get("locator") and ctx["locator"]["lc"]["standalone"]:
        from rasterio.warp import transform_bounds
        l, b, r, t = transform_bounds("EPSG:4326", crs, area["west"], area["south"],
                                      area["east"], area["north"])
        paths, info = loc.standalone(ctx["locator"]["bnd"], ctx["locator"]["lc"], (l, r, b, t),
                                     area, rcfg, run_dir / f"locator_{area['area_id']}")
        outputs += paths
        ctx["locator"]["info"] = info
        print(f"  - locator: {', '.join(info['highlight']) or 'no unit highlighted'}")

    if ctx.get("web"):
        locpng = next((o for o in outputs if Path(o).name.startswith("locator_")
                       and str(o).endswith(".png")), None)
        page = web.build(cfg, ctx, run_dir, outputs, area["title"],
                         f"{area['subtitle']} · flood series", "flood", locpng)
        if page:
            outputs.append(page)
            print(f"  - viewer: {Path(page).name} ({Path(page).stat().st_size / 1e6:.1f} MB)")

    print("[3/3] Provenance")
    records["relief"] = {"sources": sorted(set(dem_sources + ctx.get("_extra_dem_sources", [])))}
    if ctx["rivers"] is not None:
        r = ctx["rivers"]
        records["rivers"] = {"file": Path(r["path"]).name, "sha256": file_sha256(r["path"]),
                             "origin": r["origin"], "lines": int(len(r["geoms"])),
                             "min_upland_km2": float(cfg["rivers"].get("min_upland_km2", 50)),
                             "sources": []}
    if ctx.get("locator"):
        lc = ctx["locator"]["lc"]
        records["locator"] = {
            "inset": bool(lc["show"]), "corner": lc["corner"] if lc["show"] else None,
            "standalone": bool(lc["standalone"]), "highlight_mode": lc.get("highlight"),
            "highlight_valley": ctx["locator"].get("info", {}).get("highlight", []),
            "boundaries_file": Path(lc["_path"]).name,
            "boundaries_sha256": file_sha256(lc["_path"]),
            "boundaries_layer": lc["boundaries"].get("layer"),
            "name_field": ctx["locator"]["bnd"]["name_field"],
            "boundaries_origin": {k: str(v) for k, v in lc["boundaries"]["origin"].items()
                                  if v is not None},
            "sources": []}
    record = write_provenance(cfg, run_id, run_dir, {"area": area, "region": region},
                              records, outputs)
    append_run_log(resolve(cfg, cfg["output"]["run_log"]), record)
    from flood_pipeline.report import build_report
    try:
        rep = build_report(record, cfg, run_dir)
    except (OSError, ValueError, KeyError) as e:      # the maps are made; say so and go on
        rep = None
        print(f"    could not write the run report: {e}")
    if rep:
        outputs.append(rep)
    cache.write_manifest(cfg, cache_folders(cfg), run_id, manifest_path(cfg))
    print("Done:", *outputs, sep="\n  ")
    if failed:
        sys.exit(f"Not made: {', '.join(failed)} (see messages above)")


if __name__ == "__main__":
    main()
