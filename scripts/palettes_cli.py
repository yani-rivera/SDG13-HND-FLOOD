"""SDG13-HND-FLOOD palettes (the same module as SDG11-TANAKA-STYLE): browse, check and create palettes; check finished posters.

Run from the project root:
  python scripts/palettes_cli.py list [--source crameri]
  python scripts/palettes_cli.py show crameri:oleron [--n 9] [--range 0.15 0.8] [--reverse] [--tanaka]
  python scripts/palettes_cli.py check custom:pinar_amanecer
  python scripts/palettes_cli.py create --name "mi paleta" --colors "#2f4a3a" "#7d9471" "#cfc6a4"
  python scripts/palettes_cli.py poster output/my_map.png [--save-each]
  python scripts/palettes_cli.py create --name oleron_tegus --from crameri:oleron --range 0.2 0.8 --n 7 --kind tanaka
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from flood_pipeline import __version__  # noqa: E402
from flood_pipeline.palettes.accessibility import check_palette  # noqa: E402
from flood_pipeline.palettes.library import add_palette, normalize_name  # noqa: E402
from flood_pipeline.palettes.model import Palette, validate_hex  # noqa: E402
from flood_pipeline.palettes.proof import proof_sheet  # noqa: E402
from flood_pipeline.palettes.provenance import provenance, write_csv, write_json  # noqa: E402
from flood_pipeline.palettes.registry import catalog_rows, get_palette  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str) -> dict:
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    with p.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    cfg["_path"] = str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)
    return cfg


def resolve(cfg: dict, key: str) -> Path:
    return ROOT / cfg[key]


def safe_file_stem(spec_id: str) -> str:
    return normalize_name(spec_id.replace(":", "__"))


def resolve_palette(args, cfg) -> Palette:
    d = cfg.get("defaults", {})
    t = d.get("tanaka", {})
    is_custom = args.spec.strip().lower().startswith("custom:")
    if args.range:
        rr = tuple(args.range)
    elif is_custom:
        rr = (0.0, 1.0)          # custom palettes are used as saved unless you trim them
    else:
        rr = tuple(t["ramp_range"] if args.tanaka else d.get("ramp_range", [0, 1]))
    pal = get_palette(args.spec, library_path=resolve(cfg, "library"), n=args.n,
                      ramp_range=rr, reverse=args.reverse,
                      light=t.get("light") if args.tanaka else None,
                      shadow=t.get("shadow") if args.tanaka else None)
    if args.tanaka and pal.kind not in ("categorical",):
        pal.kind = "tanaka" if pal.kind == "sequential" else pal.kind
    return pal


def cmd_list(args, cfg):
    rows = catalog_rows(resolve(cfg, "library"), only=args.source)
    out = write_csv(resolve(cfg, "output_dir") / "palette_catalog.csv", rows)
    by_src = {}
    for r in rows:
        by_src.setdefault(r["source"], []).append(r["name"])
    for src, names in by_src.items():
        print(f"\n{src} ({len(names)})")
        print("  " + ", ".join(n for n in names if n)[:2000])
    print(f"\nCatalog written: {out}")


def cmd_show(args, cfg, check_only=False):
    pal = resolve_palette(args, cfg)
    res = check_palette(pal, cfg.get("checks", {}))
    print(f"{pal.spec_id}  [{pal.kind}]  {len(pal.colors)} colours")
    print("  " + " ".join(pal.colors))
    if pal.light or pal.shadow:
        print(f"  light {pal.light}  shadow {pal.shadow}")
    print("  check: " + ("PASSED" if res["passed"] else "; ".join(res["warnings"])))
    if check_only:
        return
    stem = safe_file_stem(pal.spec_id)
    out_dir = resolve(cfg, "output_dir")
    png = proof_sheet(pal, out_dir / f"{stem}_proof.png", res)
    meta = write_json(out_dir / f"{stem}_proof.json",
                      provenance("show", {"palette": pal.to_dict(), "check": res}, cfg["_path"]))
    print(f"  proof sheet: {png}\n  provenance:  {meta}")


def cmd_create(args, cfg):
    if bool(args.colors) == bool(getattr(args, "from_spec", None)):
        sys.exit("Give either --colors or --from (not both).")
    d = cfg.get("defaults", {})
    derived = ""
    if args.colors:
        colors = validate_hex(args.colors)
        kind = args.kind or "sequential"
    else:
        rr = tuple(args.range) if args.range else tuple(
            d.get("tanaka", {}).get("ramp_range", [0, 1]) if args.kind == "tanaka" else d.get("ramp_range", [0, 1]))
        base = get_palette(args.from_spec, library_path=resolve(cfg, "library"),
                           n=args.n, ramp_range=rr, reverse=args.reverse)
        colors = base.colors
        kind = args.kind or base.kind
        derived = f"{base.spec_id} range={list(rr)} reverse={args.reverse} n={len(colors)} ({base.source_version})"
    light, shadow = args.light, args.shadow
    if kind == "tanaka":
        light = light or d.get("tanaka", {}).get("light")
        shadow = shadow or d.get("tanaka", {}).get("shadow")
    trial = Palette(normalize_name(args.name), "custom", colors, kind, light, shadow)
    res = check_palette(trial, cfg.get("checks", {}))
    key = add_palette(resolve(cfg, "library"), args.name, colors, kind, light, shadow,
                      description=args.description or "", author=args.author or "",
                      derived_from=derived, check={"passed": res["passed"], "warnings": res["warnings"]},
                      force=args.force)
    print(f"Saved custom:{key}  ({len(colors)} colours, {kind})")
    print("  check: " + ("PASSED" if res["passed"] else "; ".join(res["warnings"])))
    if derived:
        print("  derived from " + derived + " (cite the original source when you publish)")


def cmd_poster(args, cfg):
    from flood_pipeline.palettes.poster_check import poster_sheet
    src = Path(args.image)
    if not src.is_file():
        raise ValueError(f"Image not found: {src}")
    out_dir = resolve(cfg, "output_dir") / "poster_checks"
    files = poster_sheet(src, out_dir, max_side=args.max_side, save_each=args.save_each)
    meta = write_json(out_dir / f"{src.stem}_poster_check.json",
                      provenance("poster", {"image": str(src), "outputs": files,
                                            "views": ["normal", "deuteranopia", "protanopia",
                                                      "tritanopia", "greyscale", "phone_390px"],
                                            "cvd_model": "Machado et al. 2009, severity 100 (colorspacious)"},
                                 cfg["_path"]))
    print(f"Poster check sheet: {files['sheet']}")
    print(f"Phone-size view:    {files['phone']}  (open at 100 %)")
    print(f"Provenance:         {meta}")


def build_parser():
    p = argparse.ArgumentParser(description=f"SDG13-HND-FLOOD palettes (the same module as SDG11-TANAKA-STYLE) v{__version__}")
    p.add_argument("--config", default="config/palettes.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("list", help="list palettes and write the CSV catalog")
    s.add_argument("--source")

    for name in ("show", "check"):
        s = sub.add_parser(name, help=f"{name} a palette (spec like crameri:oleron or custom:mi_paleta)")
        s.add_argument("spec")
        s.add_argument("--n", type=int)
        s.add_argument("--range", type=float, nargs=2, metavar=("LO", "HI"))
        s.add_argument("--reverse", action="store_true")
        s.add_argument("--tanaka", action="store_true", help="use Tanaka defaults (trimmed range, line colours)")

    s = sub.add_parser("poster", help="check a finished map image: colour blindness, greyscale, phone size")
    s.add_argument("image")
    s.add_argument("--max-side", type=int, default=1200, help="downscale for the simulation (pixels)")
    s.add_argument("--save-each", action="store_true", help="also save every view as its own PNG")

    s = sub.add_parser("create", help="create and save your own palette by name")
    s.add_argument("--name", required=True)
    s.add_argument("--colors", nargs="+", metavar="HEX")
    s.add_argument("--from", dest="from_spec", metavar="SPEC", help="sample an existing palette")
    s.add_argument("--n", type=int)
    s.add_argument("--range", type=float, nargs=2, metavar=("LO", "HI"))
    s.add_argument("--reverse", action="store_true")
    s.add_argument("--kind", choices=["sequential", "diverging", "multisequential", "cyclic", "categorical", "tanaka"])
    s.add_argument("--light")
    s.add_argument("--shadow")
    s.add_argument("--description")
    s.add_argument("--author")
    s.add_argument("--force", action="store_true", help="replace an existing palette with the same name")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    try:
        if args.cmd == "list":
            cmd_list(args, cfg)
        elif args.cmd == "show":
            cmd_show(args, cfg)
        elif args.cmd == "check":
            cmd_show(args, cfg, check_only=True)
        elif args.cmd == "create":
            cmd_create(args, cfg)
        elif args.cmd == "poster":
            cmd_poster(args, cfg)
    except (KeyError, ValueError, FileExistsError, ImportError) as exc:
        msg = exc.args[0] if exc.args else str(exc)
        sys.exit(f"Error: {msg}")


if __name__ == "__main__":
    main()
