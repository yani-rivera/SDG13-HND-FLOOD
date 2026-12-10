"""Custom palette library: your own palettes, saved by name in a YAML catalog."""
from __future__ import annotations

import os
import re
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .model import KINDS, Palette, validate_hex

LIBRARY_HEADER = (
    "# Custom palette library.\n"
    "# Edit by hand or with: python scripts/palettes_cli.py create ...\n"
    "# Names keep accents and Ñ (cañada and canada are different names).\n"
)


def normalize_name(name: str) -> str:
    """Safe palette name: NFC, lowercase, spaces to '_', keeps accents and ñ."""
    name = unicodedata.normalize("NFC", name).strip().lower()
    name = re.sub(r"\s+", "_", name)
    name = re.sub(r"[^\w\-]", "", name)       # \w is Unicode-aware: keeps ñ, á, ü
    if not name:
        raise ValueError("Palette name is empty after cleaning")
    return name


def load_library(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data.get("palettes", {}) or {}


def save_library(path: Path, palettes: dict) -> None:
    """Write atomically (temp file + replace) so a crash never corrupts the library."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump({"palettes": palettes}, allow_unicode=True, sort_keys=True, width=120)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(LIBRARY_HEADER + body)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def entry_to_palette(name: str, entry: dict) -> Palette:
    return Palette(
        name=name,
        source="custom",
        colors=validate_hex(entry["colors"]),
        kind=entry.get("kind", "sequential"),
        light=entry.get("light"),
        shadow=entry.get("shadow"),
        citation=entry.get("citation", ""),
        source_version=f"custom (created {entry.get('created', 'unknown')})",
        description=entry.get("description", ""),
    )


def add_palette(path: Path, name: str, colors: list[str], kind: str = "sequential",
                light: str | None = None, shadow: str | None = None, description: str = "",
                author: str = "", derived_from: str = "", check: dict | None = None,
                force: bool = False) -> str:
    """Save a palette under a name. Refuses to overwrite unless force=True."""
    key = normalize_name(name)
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    colors = validate_hex(colors)
    if len(colors) < 2:
        raise ValueError("A palette needs at least 2 colours")
    if kind == "tanaka" and not (light and shadow):
        raise ValueError("A tanaka palette needs light and shadow colours")
    lib = load_library(path)
    if key in lib and not force:
        raise FileExistsError(f"Palette '{key}' already exists. Use --force to replace it.")
    entry = {
        "colors": colors,
        "kind": kind,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    if light:
        entry["light"] = validate_hex([light])[0]
    if shadow:
        entry["shadow"] = validate_hex([shadow])[0]
    if description:
        entry["description"] = description
    if author:
        entry["author"] = author
    if derived_from:
        entry["derived_from"] = derived_from
    if check:
        entry["check"] = check
    lib[key] = entry
    save_library(path, lib)
    return key
