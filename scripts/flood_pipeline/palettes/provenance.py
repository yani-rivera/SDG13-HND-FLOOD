"""Provenance sidecars and the CSV catalog (utf-8-sig)."""
from __future__ import annotations

import csv
import json
import platform
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__

TRACKED = ("cmcrameri", "cmocean", "colorcet", "palettable", "colorspacious", "matplotlib", "numpy", "PyYAML")


def package_versions() -> dict:
    out = {}
    for p in TRACKED:
        try:
            out[p] = version(p)
        except PackageNotFoundError:
            out[p] = None
    return out


def provenance(action: str, payload: dict, config_path: str | None = None) -> dict:
    return {
        "tool": "SDG11-TANAKA-STYLE palettes",
        "script_version": __version__,
        "action": action,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": config_path,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "packages": package_versions(),
        **payload,
    }


def write_json(path: Path, data: dict) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_csv(path: Path, rows: list[dict]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else ["source", "name", "kind", "spec", "citation"]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return path
