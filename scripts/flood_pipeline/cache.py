"""Cache record and housekeeping, the same module in SDG13-HND-DROUGHT and SDG13-HND-FLOOD.

Every download is kept in a cache folder (data/raw/...) so the next run can reuse it.
This module keeps a record of those files and tells which ones are still useful:

  touch(path)          called by the readers each time a cache file is used or written
  write_manifest(...)  at the end of a run: data/raw/cache_manifest.csv (utf-8-sig), one row
                       per cache file with dataset, year, settings, size, when it was made,
                       when it was last used and by which run
  inventory(...)       every file in the cache folders with its status:
                         in use  - matches the current settings
                         stale   - a satellite composite made with other settings, or with the
                                   names used before the settings were part of them; never read
                                   again with this config, safe to delete
                         partial - a download that was interrupted (*.part.*)
                         kept    - other cached data (relief, rain, temperature windows);
                                   reused whenever the same area and months are asked for
  clean(...)           moves stale and partial files to data/raw/_to_delete/ (or deletes them);
                       do not clean while a run is downloading: its .part file would move

Which folders exist, and the current settings tag of the satellite composites, come from
each pipeline's `cache_folders(cfg)` in config.py, so this file stays identical in both.
"""

import csv
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ["file", "dataset", "year", "settings", "size_mb", "created", "last_used",
          "used_by_run", "times_used"]
TAG_RE = re.compile(r"_((?:pt|all)\d+-c\d+-b\d+-u[01])(?=[_.])")
YEAR_RE = re.compile(r"_((?:19|20)\d{2})(?=[_.])")
USED = set()                     # paths used in this run


def touch(path):
    if path:
        USED.add(Path(path).resolve())


def _rel(path, root):
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).name


def _info(path, folders):
    """(dataset, year, settings tag, current tag or None) for a cache file."""
    p = Path(path).resolve()
    for f in folders:
        if Path(f["dir"]).resolve() in p.parents:
            tag = TAG_RE.search(p.name)
            year = YEAR_RE.search(p.name)
            return (f["dataset"], year.group(1) if year else "", tag.group(1) if tag else "",
                    f.get("tag"))
    return ("other", "", "", None)


def status(path, folders):
    name = Path(path).name
    if ".part." in name or name.endswith(".part"):
        return "partial"
    dataset, _, tag, current = _info(path, folders)
    if current is None:
        return "kept"
    return "in use" if tag == current else "stale"


def _read(manifest):
    if not Path(manifest).exists():
        return {}
    with open(manifest, encoding="utf-8-sig", newline="") as f:
        return {r["file"]: r for r in csv.DictReader(f)}


def write_manifest(cfg, folders, run_id, manifest):
    """Add or update a row for every cache file used in this run."""
    root = cfg["_project_root"]
    rows = _read(manifest)
    today = datetime.now(timezone.utc).date().isoformat()
    for p in sorted(USED):
        if not p.exists() or not any(Path(f["dir"]).resolve() in p.parents for f in folders):
            continue
        if ".part." in p.name:
            continue
        key = _rel(p, root)
        dataset, year, tag, _ = _info(p, folders)
        old = rows.get(key, {})
        rows[key] = {"file": key, "dataset": dataset, "year": year, "settings": tag,
                     "size_mb": f"{p.stat().st_size / 1e6:.2f}",
                     "created": old.get("created") or datetime.fromtimestamp(
                         p.stat().st_mtime, timezone.utc).date().isoformat(),
                     "last_used": today, "used_by_run": run_id,
                     "times_used": str(int(old.get("times_used") or 0) + 1)}
    for key in [k for k in rows if not (Path(root) / k).exists()]:
        del rows[key]                                 # deleted since: drop the row
    Path(manifest).parent.mkdir(parents=True, exist_ok=True)
    with open(manifest, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for key in sorted(rows):
            w.writerow({k: rows[key].get(k, "") for k in FIELDS})
    return str(manifest)


def inventory(cfg, folders, manifest):
    """Every file in the cache folders: dict rows with status and manifest details."""
    root = cfg["_project_root"]
    known = _read(manifest)
    out = []
    for f in folders:
        d = Path(f["dir"])
        if not d.exists():
            continue
        for p in sorted(x for x in d.rglob("*") if x.is_file()):
            key = _rel(p, root)
            dataset, year, tag, _ = _info(p, folders)
            m = known.get(key, {})
            out.append({"file": key, "dataset": dataset, "year": year, "settings": tag,
                        "status": status(p, folders), "size_mb": p.stat().st_size / 1e6,
                        "last_used": m.get("last_used", ""), "path": p})
    return out


def clean(cfg, folders, manifest, delete=False, statuses=("stale", "partial")):
    """Move (or delete) files with these statuses. Returns the list of rows handled."""
    root = Path(cfg["_project_root"])
    bin_dir = root / "data" / "raw" / "_to_delete"
    done = []
    for r in inventory(cfg, folders, manifest):
        if r["status"] not in statuses:
            continue
        p = r["path"]
        if delete:
            p.unlink()
        else:
            target = bin_dir / r["dataset"] / p.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target = target.with_name(f"{target.stem}_{datetime.now():%Y%m%d%H%M%S}{target.suffix}")
            shutil.move(str(p), str(target))
        done.append(r)
    return done
