"""The map grid (UTM, metres) for an area, and reprojection of any raster onto it."""

from dataclasses import dataclass

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform_bounds

RESAMPLING = {"bilinear": Resampling.bilinear, "nearest": Resampling.nearest,
              "cubic": Resampling.cubic, "average": Resampling.average}


@dataclass
class Grid:
    crs: str
    transform: object
    width: int
    height: int

    @property
    def shape(self):
        return (self.height, self.width)

    @property
    def extent(self):
        """(left, right, bottom, top) in map units, for matplotlib."""
        left, top = self.transform.c, self.transform.f
        return (left, left + self.width * self.transform.a,
                top + self.height * self.transform.e, top)

    @property
    def cell_m(self):
        return abs(self.transform.a)


def area_grid(area, resolution_m):
    crs = f"EPSG:{area['utm_epsg']}"
    left, bottom, right, top = transform_bounds("EPSG:4326", crs, area["west"], area["south"],
                                                area["east"], area["north"])
    width = int(np.ceil((right - left) / resolution_m))
    height = int(np.ceil((top - bottom) / resolution_m))
    return Grid(crs, from_origin(left, top, resolution_m, resolution_m), width, height)


def to_grid(path_or_array, grid, resampling="bilinear", src_transform=None, src_crs=None,
            src_nodata=None, band=1):
    """Reproject a GeoTIFF path (one band, default 1) or an array onto the grid.
    NaN where no data."""
    out = np.full(grid.shape, np.nan, dtype="float32")
    method = RESAMPLING[resampling]
    if isinstance(path_or_array, np.ndarray):
        reproject(path_or_array.astype("float32"), out, src_transform=src_transform,
                  src_crs=src_crs, src_nodata=src_nodata, dst_transform=grid.transform,
                  dst_crs=grid.crs, dst_nodata=np.nan, resampling=method)
        return out
    with rasterio.open(path_or_array) as src:
        reproject(rasterio.band(src, band), out, src_transform=src.transform, src_crs=src.crs,
                  src_nodata=src.nodata, dst_transform=grid.transform, dst_crs=grid.crs,
                  dst_nodata=np.nan, resampling=method)
    return out


def area_mask(grid, area):
    """True inside another area's bbox (e.g. the valley box on the region grid)."""
    left, bottom, right, top = transform_bounds("EPSG:4326", grid.crs, area["west"],
                                                area["south"], area["east"], area["north"])
    l, r, b, t = grid.extent
    xs = np.linspace(l + grid.cell_m / 2, r - grid.cell_m / 2, grid.width)
    ys = np.linspace(t - grid.cell_m / 2, b + grid.cell_m / 2, grid.height)
    X, Y = np.meshgrid(xs, ys)
    return (X >= left) & (X <= right) & (Y >= bottom) & (Y <= top), (left, right, bottom, top)


def lonlat_to_grid(grid, lon, lat):
    from rasterio.warp import transform as warp_transform
    xs, ys = warp_transform("EPSG:4326", grid.crs, [lon], [lat])
    return xs[0], ys[0]
