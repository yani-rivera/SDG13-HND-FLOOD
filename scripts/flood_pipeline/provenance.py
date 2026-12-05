"""Record provenance for every run: script version, config, sources, packages, outputs."""

import csv
import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__

PACKAGES = ["numpy", "scipy", "numba", "rasterio", "matplotlib", "PyYAML", "shapely",
            "pyogrio", "pystac-client", "planetary-computer"]


def _git_commit(root):
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                              text=True, timeout=5).stdout.strip() or None
    except Exception:
        return None


def _pkg_versions():
    out = {}
    for p in PACKAGES:
        try:
            out[p] = version(p)
        except PackageNotFoundError:
            out[p] = None
    return out


def _rel(path, root):
    """Path relative to the project root, so provenance never exposes local user paths."""
    s = str(path)
    if s.startswith(("https://", "CDS:", "cache:")) or "/" not in s and "\\" not in s:
        return s
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return Path(path).name


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_provenance(cfg, run_id, run_dir, areas, maps, outputs):
    root = cfg["_project_root"]
    config_text = Path(cfg["_config_path"]).read_bytes()
    for m in maps.values():
        m["sources"] = [_rel(s, root) for s in m.get("sources", [])]
    record = {
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pipeline": "flood_pipeline",
        "script_version": __version__,
        "git_commit": _git_commit(root),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
        "packages": _pkg_versions(),
        "config_path": _rel(cfg["_config_path"], root),
        "config_sha256": hashlib.sha256(config_text).hexdigest(),
        "config": {k: v for k, v in cfg.items() if not k.startswith("_")},
        "areas": areas,
        "maps": maps,
        "outputs": [_rel(o, root) for o in outputs],
    }
    with open(Path(run_dir) / "provenance.json", "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False, default=str)
    return record


def append_run_log(log_path, record):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "run_id": record["run_id"],
        "timestamp_utc": record["timestamp_utc"],
        "script_version": record["script_version"],
        "git_commit": record["git_commit"] or "",
        "area_id": record["areas"]["area"]["area_id"],
        "region_id": record["areas"]["region"]["area_id"],
        "config_sha256": record["config_sha256"],
        "maps": ";".join(record["maps"]),
        "outputs": ";".join(record["outputs"]),
    }
    new = not log_path.exists()
    with log_path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
