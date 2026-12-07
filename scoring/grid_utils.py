from pathlib import Path
import geopandas as gpd
import numpy as np
import xarray as xr
import rioxarray
from rasterio import features
from scipy.ndimage import distance_transform_edt

PROJECT_ROOT = Path(__file__).resolve().parent.parent  # type: ignore
DATA_DIR = PROJECT_ROOT / "data"


def _np_to_darray(arr: np.ndarray, ref_grid: xr.DataArray) -> xr.DataArray:
    return xr.DataArray(
        arr,
        coords={"y": ref_grid.y, "x": ref_grid.x},
        dims=("y", "x"),
    ).rio.write_crs(ref_grid.rio.crs)


def load_reference_grid(
    ref_grid_path: Path = DATA_DIR / "slope.tif",
    county_path: Path = DATA_DIR / "county_boundary.gpkg",
) -> tuple[xr.DataArray, xr.DataArray]:
    ref_grid = rioxarray.open_rasterio(ref_grid_path, masked=True).squeeze("band", drop=True)  # type: ignore
    county_boundary = gpd.read_file(county_path).to_crs(ref_grid.rio.crs)
    county_mask = ref_grid.rio.clip(county_boundary.geometry, drop=False).notnull()
    return ref_grid, county_mask  # type: ignore


def rasterize_attribute(
    gdf: gpd.GeoDataFrame,
    column: str,
    ref_grid: xr.DataArray,
    fill_value: float,
) -> xr.DataArray:
    if gdf.crs != ref_grid.rio.crs:
        gdf = gdf.to_crs(ref_grid.rio.crs)
    gdf_to_np = features.rasterize(
        shapes=zip(gdf.geometry, gdf[column]),
        out_shape=ref_grid.rio.shape,
        transform=ref_grid.rio.transform(),
        fill=fill_value,  # type: ignore
        all_touched=False,
        dtype="float32",
    )
    return _np_to_darray(gdf_to_np, ref_grid)


def rasterize_mask(
    gdf: gpd.GeoDataFrame,
    ref_grid: xr.DataArray,
    buffer_m: float = 0.0,
) -> xr.DataArray:
    if gdf.empty:
        mask_np = np.zeros(ref_grid.shape, dtype="uint8")
    else:
        if gdf.crs != ref_grid.rio.crs:
            gdf = gdf.to_crs(ref_grid.rio.crs)
        if buffer_m > 0:
            geoms = gdf.geometry.buffer(buffer_m)
        else:
            geoms = gdf.geometry
        mask_np = features.rasterize(
            shapes=[(geom, 1) for geom in geoms],
            transform=ref_grid.rio.transform(),
            out_shape=ref_grid.rio.shape,
            fill=0,
            all_touched=True,
            dtype="uint8",
        )
    return _np_to_darray(mask_np, ref_grid)


def distance_grid(gdf: gpd.GeoDataFrame, ref_grid: xr.DataArray) -> xr.DataArray:
    masked_gdf = rasterize_mask(gdf, ref_grid)
    if np.any(masked_gdf.values):
        res_x, res_y = ref_grid.rio.resolution()
        dist = distance_transform_edt(
            masked_gdf.values == 0,
            sampling=(abs(res_y), abs(res_x)),
        ).astype("float32")
        return _np_to_darray(dist, ref_grid)
    else:
        return _np_to_darray(
            np.full(masked_gdf.rio.shape, np.inf, dtype="float32"), ref_grid
        )
