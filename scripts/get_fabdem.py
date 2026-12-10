"""Download FABDEM V1-2 tiles from the Hugging Face mirror into data/local/fabdem/.

Use when the University of Bristol server (the original source) does not respond.
Finds each tile by name in the mirror, so it does not depend on the mirror's folder layout,
and writes a download record (where, when, size, SHA-256) next to the tiles for provenance.

    pip install huggingface_hub
    python scripts/get_fabdem.py                      # the four Sula tiles
    python scripts/get_fabdem.py N15W087 N16W087      # any tiles, by name

Licence of the data: CC BY-NC-SA 4.0 (Hawker et al. 2022). Works on Windows, macOS, Linux.
"""

import csv
import hashlib
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = "pavelzaitsau/fabdem-v12"
VERSION = "V1-2"
SULA = ["N14W089", "N14W088", "N15W089", "N15W088"]   # Sula valley and its region
OUT = Path(__file__).resolve().parent.parent / "data" / "local" / "fabdem"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def find(files, tile):
    name = f"{tile}_FABDEM_{VERSION}.tif"
    hits = [f for f in files if f.rsplit("/", 1)[-1] == name]
    return hits[0] if hits else None


def main(tiles):
    from huggingface_hub import hf_hub_download, list_repo_files
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"Listing {REPO} ...")
    files = list_repo_files(REPO, repo_type="dataset")
    rows = []
    for tile in tiles:
        remote = find(files, tile)
        if not remote:
            print(f"  {tile}: not in the mirror (an all-sea tile has none)")
            continue
        dest = OUT / remote.rsplit("/", 1)[-1]
        if dest.exists():
            print(f"  {tile}: already here")
        else:
            print(f"  {tile}: downloading")
            cached = hf_hub_download(REPO, remote, repo_type="dataset")
            shutil.copyfile(cached, dest)
        rows.append([dest.name, f"https://huggingface.co/datasets/{REPO}/blob/main/{remote}",
                     datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                     dest.stat().st_size, sha256(dest)])
    log = OUT / "download_record.csv"
    new = not log.exists()
    with open(log, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["file", "source_url", "downloaded", "bytes", "sha256"])
        w.writerows(rows)
    print(f"Done: {len(rows)} tile(s) in {OUT}; record in {log.name}")


if __name__ == "__main__":
    main(sys.argv[1:] or SULA)
