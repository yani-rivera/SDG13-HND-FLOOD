"""Look after the download cache:  python scripts/cache.py list | clean [--yes]

  list    every cached file with its status (in use / stale / partial / kept), size and the
          date of the last run that used it, then totals per status
  clean   move stale and partial files to data/raw/_to_delete/ to check and delete yourself;
          with --yes they are deleted right away

Status is judged against the config you pass (default config/config.yaml): a satellite
composite made with other scene settings than the config's is stale.
"""

import argparse
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

PKG = next(p.name for p in SCRIPTS.iterdir() if p.is_dir() and (p / "cache.py").exists())
config = __import__(f"{PKG}.config", fromlist=["load_config", "cache_folders", "manifest_path"])
cache = __import__(f"{PKG}.cache", fromlist=["inventory", "clean"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["list", "clean"])
    ap.add_argument("--config", default=str(PROJECT_ROOT / "config" / "config.yaml"))
    ap.add_argument("--yes", action="store_true", help="clean: delete instead of moving to _to_delete")
    args = ap.parse_args()
    try:
        cfg = config.load_config(args.config)
    except (ValueError, KeyError, FileNotFoundError) as e:
        sys.exit(f"Config problem: {e}")
    folders, manifest = config.cache_folders(cfg), config.manifest_path(cfg)
    if args.action == "list":
        rows = cache.inventory(cfg, folders, manifest)
        if not rows:
            print("The cache is empty.")
            return
        width = max(len(r["file"]) for r in rows)
        for ds in sorted({r["dataset"] for r in rows}):
            print(f"\n{ds}")
            for r in (x for x in rows if x["dataset"] == ds):
                print(f"  {r['status']:<8} {r['size_mb']:>8.1f} MB  {r['last_used'] or '-':<10}  "
                      f"{r['file']:<{width}}")
        print("\nTotals:")
        for st in ("in use", "kept", "stale", "partial"):
            sel = [r for r in rows if r["status"] == st]
            if sel:
                print(f"  {st:<8} {len(sel):>4} file(s) {sum(r['size_mb'] for r in sel):>9.1f} MB")
        if any(r["status"] in ("stale", "partial") for r in rows):
            print("\n'python scripts/cache.py clean' moves the stale and partial files to "
                  "data/raw/_to_delete/.")
    else:
        done = cache.clean(cfg, folders, manifest, delete=args.yes)
        if not done:
            print("Nothing to clean: no stale or partial files.")
            return
        verb = "Deleted" if args.yes else "Moved to data/raw/_to_delete/"
        print(f"{verb}: {len(done)} file(s), {sum(r['size_mb'] for r in done):.1f} MB")
        for r in done:
            print(f"  {r['status']:<8} {r['file']}")
        if not args.yes:
            print("Check them, then delete the _to_delete folder yourself.")


if __name__ == "__main__":
    main()
