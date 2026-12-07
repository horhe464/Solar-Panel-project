from pathlib import Path
import geopandas as gpd
import numpy as np
import rioxarray
import xarray as xr
from .grid_utils import (
    _np_to_darray,
    distance_grid,
    load_reference_grid,
    rasterize_attribute,
    rasterize_mask,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
SCORES_DIR = PROJECT_ROOT / "data" / "scores"

EXCLUSION_BUFFERS: dict[str, float] = {
    "roads.gpkg": 50.0,
    "railways.gpkg": 50.0,
    "water_bodies.gpkg": 500.0,
    "rivers.gpkg": 500.0,
    "wetlands.gpkg": 500.0,
    "valuable_vegetation.gpkg": 250.0,
    "protected_areas.gpkg": 500.0,
    "settlements.gpkg": 0.0,
    "settlements_clc.gpkg": 0.0,
    "built_up_clc.gpkg": 0.0,
}

GHI_BINS = [1100, 1150, 1200, 1250, 1300, 1350, 1400, 1450, 1500]
GHI_SCORES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

SLOPE_BINS = [5, 9, 11, 13, 15]
SLOPE_SCORES = [10, 8, 6, 4, 2, 0]

GRID_BINS = [1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 10000]
GRID_SCORES = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

ROADS_BINS = [1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 10000]
ROADS_SCORES = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

VEGETATION_BINS = [250, 300, 350, 400, 450]
VEGETATION_SCORES = [0, 2, 4, 6, 8, 10]

PROTECTED_BINS = [500, 600, 700, 800, 900, 1000, 1100, 1200, 1300, 1400]
PROTECTED_SCORES = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

def _distance_from_path(path: Path, ref_grid: xr.DataArray):
    if path.exists():
        gdf = gpd.read_file(path)
        return distance_grid(gdf, ref_grid)
    else:
        return distance_grid(gpd.GeoDataFrame(), ref_grid)


def _score_bins(
    arr: xr.DataArray,
    bins: list[int],
    scores: list[int],
    ref_grid: xr.DataArray,
    zero_as_nodata: bool = True,
) -> xr.DataArray:
    if len(scores) == len(bins) + 1:
        nan_mask = np.asarray(arr, dtype="float32")
        nan_mask = np.isnan(nan_mask)
        arr_indx = np.digitize(arr, bins=bins, right=True)
        scores_arr = np.asarray(scores, dtype="float32")
        result = scores_arr[arr_indx]
        result[nan_mask] = np.nan
        if zero_as_nodata:
            result[result == 0] = np.nan
        return _np_to_darray(result, ref_grid)
    else:
        raise ValueError(
            "The number of scores must be n + 1 (one greater than the number of bin thresholds)."
        )


def _score_distance_bins(
    path: Path,
    bins: list[int],
    scores: list[int],
    ref_grid: xr.DataArray,
) -> xr.DataArray:
    arr_distance = _distance_from_path(path, ref_grid)
    return _score_bins(arr_distance, bins, scores, ref_grid)


def score_slope(
    ref_grid: xr.DataArray, arr_path: Path = DATA_DIR / "slope.tif"
) -> xr.DataArray:
    slope = rioxarray.open_rasterio(arr_path, masked=True).squeeze("band", drop=True)
    return _score_bins(slope, SLOPE_BINS, SLOPE_SCORES, ref_grid)


def score_ghi(
    ref_grid: xr.DataArray, ghi_path: Path = DATA_DIR / "ghi.tif"
) -> xr.DataArray:
    ghi = rioxarray.open_rasterio(ghi_path, masked=True).squeeze("band", drop=True)
    if ghi.shape != ref_grid.rio.shape:
        ghi = ghi.rio.reproject_match(ref_grid)
    return _score_bins(ghi, GHI_BINS, GHI_SCORES, ref_grid)


def score_roads(
    ref_grid: xr.DataArray, path: Path = DATA_DIR / "roads.gpkg"
) -> xr.DataArray:
    return _score_distance_bins(path, ROADS_BINS, ROADS_SCORES, ref_grid)


def score_vegetation(
    ref_grid: xr.DataArray, path: Path = DATA_DIR / "valuable_vegetation.gpkg"
) -> xr.DataArray:
    return _score_distance_bins(path, VEGETATION_BINS, VEGETATION_SCORES, ref_grid)


def score_protected_areas(
    ref_grid: xr.DataArray, path: Path = DATA_DIR / "protected_areas.gpkg"
) -> xr.DataArray:
    return _score_distance_bins(path, PROTECTED_BINS, PROTECTED_SCORES, ref_grid)


def score_power_grid(
    ref_grid: xr.DataArray,
    stations_path: Path = DATA_DIR / "substations.gpkg",
    lines_path: Path = DATA_DIR / "power_lines.gpkg",
) -> xr.DataArray:
    compare_min_arr = np.minimum(
        _distance_from_path(stations_path, ref_grid),
        _distance_from_path(lines_path, ref_grid),
    )
    return _score_bins(compare_min_arr, GRID_BINS, GRID_SCORES, ref_grid)


def score_uat_economic(
    ref_grid: xr.DataArray, path: Path = DATA_DIR / "uat_economic.gpkg"
):
    uat_eco = gpd.read_file(path)
    return rasterize_attribute(uat_eco, "score", ref_grid, 1.0)


def score_land_use(
    ref_grid: xr.DataArray, path: Path = DATA_DIR / "land_use.gpkg"
):
    land_use = gpd.read_file(path)
    result = rasterize_attribute(land_use, "score", ref_grid, np.nan)
    return result.where(result != 0)


def build_exclusion_mask(
    ref_grid: xr.DataArray, exclusion_buffers: dict = EXCLUSION_BUFFERS
) -> xr.DataArray:
    mask = np.zeros(ref_grid.rio.shape, dtype="uint8")
    for filename, buffer_m in exclusion_buffers.items():
        if (DATA_DIR / filename).exists():
            gdf = gpd.read_file(DATA_DIR / filename)
            arr = rasterize_mask(gdf, ref_grid, buffer_m)
            mask = np.maximum(mask, arr.values)
    slope_mask = rioxarray.open_rasterio(
        DATA_DIR / "slope.tif", masked=True
    ).squeeze("band", drop=True)
    slope_mask = (slope_mask > 15).astype("uint8")
    mask = np.maximum(mask, slope_mask.values)
    return _np_to_darray(mask, ref_grid)


def compute_all_scores(
    save: bool = True,
    scores_dir: Path = SCORES_DIR,
) -> dict[str, xr.DataArray]:
    ref_grid, county_mask = load_reference_grid()
    crs = ref_grid.rio.crs

    layers: dict[str, xr.DataArray] = {
        "slope": score_slope(ref_grid),
        "ghi": score_ghi(ref_grid),
        "roads": score_roads(ref_grid),
        "vegetation": score_vegetation(ref_grid),
        "protected_areas": score_protected_areas(ref_grid),
        "power_grid": score_power_grid(ref_grid),
        "uat_economic": score_uat_economic(ref_grid),
        "land_use": score_land_use(ref_grid),
    }
    exclusion = build_exclusion_mask(ref_grid)

    if save:
        scores_dir.mkdir(parents=True, exist_ok=True)
        for name, arr in layers.items():
            out_arr = (
                arr.where(county_mask, np.nan)
                .astype("float32")
                .rio.write_crs(crs)
                .rio.write_nodata(np.nan)
            )
            out_arr.rio.to_raster(
                scores_dir / f"{name}_score.tif", compress="deflate"
            )

        excl_out = (
            exclusion.where(county_mask, 255)
            .astype("uint8")
            .rio.write_crs(crs)
            .rio.write_nodata(255)
        )
        excl_out.rio.to_raster(
            scores_dir / "exclusion_mask.tif", compress="deflate"
        )

    layers["exclusion_mask"] = exclusion.where(county_mask)
    return {
        filename: arr.where(county_mask).rio.write_crs(crs)
        for filename, arr in layers.items()
    }
