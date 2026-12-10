"""Join floor-height pages of several runs into one page with a map selector.

    python scripts/floor_pages.py output/SULA_*/floor_SULA.html \\
        output/CHOLOMA_*/floor_CHOLOMA.html output/AGUAN_*/floor_AGUAN.html \\
        --out docs/floor.html

The maps appear in the menu in the order given (the newest run when a pattern matches
several). Each keeps its own storms, credits and defaults; the freeboard and the low-land
choice carry over when people switch, so the valleys can be compared at the same settings.
The page is self-contained and safe like the others. Works on Windows, macOS and Linux.
"""

import argparse
import glob
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from flood_pipeline.floor_web import read_page, write_page  # noqa: E402


def newest(pattern):
    hits = sorted(glob.glob(pattern), key=lambda p: Path(p).stat().st_mtime)
    if not hits:
        raise SystemExit(f"no file matches {pattern}")
    return hits[-1]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pages", nargs="+", help="floor_<area>.html files (patterns allowed)")
    ap.add_argument("--out", required=True, help="the joined page, e.g. docs/floor.html")
    a = ap.parse_args()
    paths = [newest(p) for p in a.pages]
    areas, first, seen = [], None, set()
    for p in paths:
        data = read_page(p)
        first = first or data
        for ar in data["areas"]:
            if ar["id"] in seen:
                raise SystemExit(f"{ar['id']} appears twice (from {Path(p).name}); give each area once")
            seen.add(ar["id"])
            areas.append(ar)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    joined = {**first, "areas": areas}       # citation, signature and colours from the first page
    write_page(joined, out)
    mb = out.stat().st_size / 1e6
    print(f"Wrote {out} ({mb:.1f} MB): " + ", ".join(f"{ar['title']} ({ar['id']})" for ar in areas))
    for p in paths:
        print(f"  from {p}")


if __name__ == "__main__":
    main()
