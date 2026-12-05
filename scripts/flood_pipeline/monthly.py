"""Shared handling of monthly climate rasters (rain, temperature).

Every source ends up as one small GeoTIFF per month in a cache folder, clipped to the
region, in its own CRS (lon/lat). Those files are then reprojected onto the map grid.
A `local` source reads the same kind of files from a folder you fill yourself
(e.g. downloads from another portal), named {prefix}_{year}_{month:02d}.tif.
"""

from pathlib import Path

import numpy as np

from .grid import to_grid


def bbox_tag(area, margin_deg):
    return (f"{area['west'] - margin_deg:.3f}_{area['south'] - margin_deg:.3f}_"
            f"{area['east'] + margin_deg:.3f}_{area['north'] + margin_deg:.3f}")


def month_path(folder, prefix, year, month, tag=None):
    name = f"{prefix}_{year}_{month:02d}" + (f"_{tag}" if tag else "") + ".tif"
    return Path(folder) / name


def year_months(years, months):
    return [(y, m) for y in years for m in months]


def load_on_grid(paths, grid, resampling):
    """{(year, month): array on the grid} for the files that exist."""
    out = {}
    for ym, path in paths.items():
        if path is not None and Path(path).exists():
            out[ym] = to_grid(path, grid, resampling)
    return out


def season(values, target_year, months, normal_years, how, exclude=()):
    """Combine months into a season, for the target year and for the normal.

    how = "sum" (rain) or "mean" (temperature). Only months present in the target year
    are used for the normal too, so both sides cover the same calendar months.
    exclude: years left out of the normal (e.g. the target year when the standard normal
    1991-2020 contains it). Returns (target, normal, months_used, n_normal_years).
    """
    used = [m for m in months if (target_year, m) in values]
    if not used:
        raise RuntimeError(f"no data for any of months {months} in {target_year}")
    agg = np.sum if how == "sum" else np.mean
    target = agg(np.stack([values[(target_year, m)] for m in used]), axis=0)
    per_year = []
    for y in range(normal_years[0], normal_years[1] + 1):
        if y in exclude:
            continue
        if all((y, m) in values for m in used):
            per_year.append(agg(np.stack([values[(y, m)] for m in used]), axis=0))
    if not per_year:
        raise RuntimeError("no complete normal years for the months used")
    normal = np.mean(np.stack(per_year), axis=0)
    return target, normal, used, len(per_year)


def monthly_series(values, mask, target_year, months_used, normal_years, exclude=()):
    """Mean over the mask, per month: target value and normal (mean of years)."""
    rows = []
    for m in months_used:
        t = float(np.nanmean(values[(target_year, m)][mask]))
        yrs = [values[(y, m)] for y in range(normal_years[0], normal_years[1] + 1)
               if (y, m) in values and y not in exclude]
        n = float(np.nanmean(np.stack(yrs)[:, mask])) if yrs else float("nan")
        rows.append({"month": m, "target": t, "normal": n})
    return rows
