"""National (100m) + Per-County (30m) preprocessing pipeline for Solar PV MCDA Romania.

Usage:
    python -m pipeline.build_romania_cache
    python -m pipeline.build_romania_cache --only-national
    python -m pipeline.build_romania_cache --counties BH CJ B
"""

from __future__ import annotations

import argparse
import gc
import math
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
import rasterio
from rasterio import features
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject
from scipy.ndimage import convolve, distance_transform_edt

from scoring.layer_score import (
    EXCLUSION_BUFFERS,
    GHI_BINS,
    GHI_SCORES,
    GRID_BINS,
    GRID_SCORES,
    PROTECTED_BINS,
    PROTECTED_SCORES,
    ROADS_BINS,
    ROADS_SCORES,
    SLOPE_BINS,
    SLOPE_SCORES,
    VEGETATION_BINS,
    VEGETATION_SCORES,
)
from scoring.mcda import SOLAR_AHP_WEIGHTS
from scoring.precomputed import (
    BOUNDARIES_DIR,
    COUNTIES_30M_DIR,
    NATIONAL_DIR,
    PRECOMPUTED_DIR,
    compute_wlc_fast,
    load_bundle,
)
from transform_data.land_use import (
    CLC_BUILT_UP_CODES,
    CLC_SETTLEMENT_CODES,
    CLC_VEGETATION_CODES,
    CLC_WATER_CODES,
    CLC_WETLAND_CODES,
    _assign_solar_score,
)
from transform_data.osm_data import MAIN_ROADS
from transform_data.xcel_data import build_national_uat_economic

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "raw_data"
CACHE_VEC_DIR = PROJECT_ROOT / "cache" / "national_vectors"

CRS_3844 = CRS.from_epsg(3844)
NATIONAL_BOUNDS_3844 = (134000.0, 235500.0, 870800.0, 753300.0)
COUNTY_BUFFER_M = 10_000.0

_HORN_KX = np.array([[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]], dtype=np.float32)
_HORN_KY = np.array([[-1, -2, -1], [0, 0, 0], [1, 2, 1]], dtype=np.float32)


def _log(msg: str) -> None:
    print(f"[pipeline] {msg}", flush=True)


def _write_geotiff(
    path: Path,
    arr: np.ndarray,
    transform,
    crs: CRS,
    nodata: int | float,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    h, w = arr.shape
    profile = {
        "driver": "GTiff",
        "height": h,
        "width": w,
        "count": 1,
        "dtype": str(arr.dtype),
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
        "compress": "deflate",
        "predictor": 2,
        "tiled": True,
        "blockxsize": min(256, max(16, (w // 16) * 16)),
        "blockysize": min(256, max(16, (h // 16) * 16)),
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr, 1)


def _horn_slope_deg(dem: np.ndarray, res: float) -> np.ndarray:
    """Compute terrain slope in degrees using Horn's 3x3 kernel (matches xrspatial.slope)."""
    nan_mask = ~np.isfinite(dem)
    if np.all(nan_mask):
        return np.full(dem.shape, np.nan, dtype=np.float32)
    if np.any(nan_mask):
        # Fill NaN pixels with nearest neighbor so valid border pixels get valid slopes
        indices = distance_transform_edt(nan_mask, return_distances=False, return_indices=True)
        dem_filled = dem[indices[0], indices[1]].astype(np.float32, copy=False)
    else:
        dem_filled = dem.astype(np.float32, copy=False)

    dz_dx = convolve(dem_filled, _HORN_KX, mode="nearest") / (8.0 * float(res))
    dz_dy = convolve(dem_filled, _HORN_KY, mode="nearest") / (8.0 * float(res))
    slope = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy))).astype(np.float32)
    if np.any(nan_mask):
        slope[nan_mask] = np.nan
    return slope


def _bin_to_uint8(
    arr: np.ndarray,
    bins: list[int],
    scores: list[int],
    zero_as_nodata: bool = True,
) -> np.ndarray:
    """Digitize continuous array into compact uint8 scores (1..10, 0=nodata)."""
    nan_mask = ~np.isfinite(arr)
    idx = np.digitize(arr, bins=bins, right=True)
    lut = np.asarray(scores, dtype=np.uint8)
    out = lut[idx]
    out[nan_mask] = 0
    if zero_as_nodata:
        # 0 is already the nodata sentinel in uint8
        pass
    return out


def _read_bbox(gpkg_path: Path, bbox: tuple[float, float, float, float]) -> gpd.GeoDataFrame:
    if not gpkg_path.exists():
        return gpd.GeoDataFrame(geometry=[], crs=CRS_3844)
    gdf = pyogrio.read_dataframe(gpkg_path, bbox=bbox)
    if gdf.empty:
        return gdf
    if gdf.crs is None:
        gdf = gdf.set_crs(CRS_3844)
    elif gdf.crs != CRS_3844:
        gdf = gdf.to_crs(CRS_3844)
    return gdf


def _rasterize_binary(gdf: gpd.GeoDataFrame, shape: tuple[int, int], transform) -> np.ndarray:
    if gdf.empty:
        return np.zeros(shape, dtype=np.uint8)
    valid_geoms = [g for g in gdf.geometry if g is not None and not g.is_empty]
    if not valid_geoms:
        return np.zeros(shape, dtype=np.uint8)
    return features.rasterize(
        shapes=((g, 1) for g in valid_geoms),
        out_shape=shape,
        transform=transform,
        fill=0,
        all_touched=True,
        dtype="uint8",
    )


def _distance_from_gpkg(
    gpkg_path: Path,
    bbox: tuple[float, float, float, float],
    shape: tuple[int, int],
    transform,
    res: float,
) -> np.ndarray:
    gdf = _read_bbox(gpkg_path, bbox)
    mask = _rasterize_binary(gdf, shape, transform)
    if np.any(mask):
        return distance_transform_edt(mask == 0, sampling=(res, res)).astype(np.float32)
    return np.full(shape, np.inf, dtype=np.float32)


def extract_national_vectors(force: bool = False) -> None:
    """Stage 1: Extract all national OSM, CLC, Protected Areas, County & UAT layers once."""
    CACHE_VEC_DIR.mkdir(parents=True, exist_ok=True)
    BOUNDARIES_DIR.mkdir(parents=True, exist_ok=True)

    # 1A. OSM extraction via GDAL C++ pyogrio driver
    osm_targets = [
        CACHE_VEC_DIR / "roads.gpkg",
        CACHE_VEC_DIR / "railways.gpkg",
        CACHE_VEC_DIR / "rivers.gpkg",
        CACHE_VEC_DIR / "power_lines.gpkg",
        CACHE_VEC_DIR / "settlements.gpkg",
        CACHE_VEC_DIR / "substations.gpkg",
    ]
    if force or not all(p.exists() for p in osm_targets):
        t0 = time.time()
        osm_pbf = RAW_DIR / "romania.osm.pbf"
        _log(f"Stage 1A: Extracting OSM lines from {osm_pbf.name} via pyogrio...")
        main_roads_sql = ",".join(f"'{r}'" for r in MAIN_ROADS)
        lines_where = (
            f"highway IN ({main_roads_sql}) "
            "OR railway = 'rail' "
            "OR waterway IN ('river','canal') "
            "OR other_tags LIKE '%\"power\"=>\"line\"%' "
            "OR other_tags LIKE '%\"railway\"=>\"rail\"%'"
        )
        lines_gdf = pyogrio.read_dataframe(
            osm_pbf,
            layer="lines",
            columns=["highway", "waterway", "railway", "other_tags"],
            where=lines_where,
        ).to_crs(CRS_3844)
        tags_str = lines_gdf["other_tags"].fillna("")

        roads_gdf = lines_gdf.loc[lines_gdf["highway"].isin(MAIN_ROADS), ["geometry"]].copy()
        railways_gdf = lines_gdf.loc[
            (lines_gdf["railway"] == "rail") | tags_str.str.contains('"railway"=>"rail"', regex=False),
            ["geometry"],
        ].copy()
        rivers_gdf = lines_gdf.loc[lines_gdf["waterway"].isin(["river", "canal"]), ["geometry"]].copy()
        power_lines_gdf = lines_gdf.loc[
            tags_str.str.contains('"power"=>"line"', regex=False), ["geometry"]
        ].copy()

        pyogrio.write_dataframe(roads_gdf, CACHE_VEC_DIR / "roads.gpkg", driver="GPKG")
        pyogrio.write_dataframe(railways_gdf, CACHE_VEC_DIR / "railways.gpkg", driver="GPKG")
        pyogrio.write_dataframe(rivers_gdf, CACHE_VEC_DIR / "rivers.gpkg", driver="GPKG")
        pyogrio.write_dataframe(power_lines_gdf, CACHE_VEC_DIR / "power_lines.gpkg", driver="GPKG")
        _log(
            f"  OSM lines done in {time.time() - t0:.1f}s "
            f"(roads={len(roads_gdf):,}, railways={len(railways_gdf):,}, "
            f"rivers={len(rivers_gdf):,}, power_lines={len(power_lines_gdf):,})"
        )
        del lines_gdf, roads_gdf, railways_gdf, rivers_gdf, power_lines_gdf
        gc.collect()

        t1 = time.time()
        _log("Stage 1A: Extracting OSM settlements & substations (multipolygons + points)...")
        mp_where = (
            "landuse = 'residential' "
            "OR place IN ('city','town','village','hamlet') "
            "OR other_tags LIKE '%\"power\"=>\"substation\"%'"
        )
        mp_gdf = pyogrio.read_dataframe(
            osm_pbf,
            layer="multipolygons",
            columns=["landuse", "place", "other_tags"],
            where=mp_where,
        ).to_crs(CRS_3844)
        mp_tags = mp_gdf["other_tags"].fillna("")

        settlements_gdf = mp_gdf.loc[
            (mp_gdf["landuse"] == "residential")
            | mp_gdf["place"].isin(["city", "town", "village", "hamlet"]),
            ["geometry"],
        ].copy()
        pyogrio.write_dataframe(settlements_gdf, CACHE_VEC_DIR / "settlements.gpkg", driver="GPKG")

        sub_mp = mp_gdf.loc[
            mp_tags.str.contains('"power"=>"substation"', regex=False), ["geometry"]
        ].copy()

        pts_gdf = pyogrio.read_dataframe(
            osm_pbf,
            layer="points",
            columns=["other_tags"],
            where="other_tags LIKE '%\"power\"=>\"substation\"%'",
        ).to_crs(CRS_3844)
        if not pts_gdf.empty:
            pts_gdf = gpd.GeoDataFrame(geometry=pts_gdf.geometry.buffer(5.0), crs=CRS_3844)

        substations_gdf = pd.concat([sub_mp, pts_gdf], ignore_index=True)
        substations_gdf = gpd.GeoDataFrame(substations_gdf, geometry="geometry", crs=CRS_3844)
        pyogrio.write_dataframe(substations_gdf, CACHE_VEC_DIR / "substations.gpkg", driver="GPKG")
        _log(
            f"  OSM polygons/points done in {time.time() - t1:.1f}s "
            f"(settlements={len(settlements_gdf):,}, substations={len(substations_gdf):,})"
        )
        del mp_gdf, settlements_gdf, sub_mp, pts_gdf, substations_gdf
        gc.collect()
    else:
        _log("Stage 1A: OSM national vectors already cached, skipping.")

    # 1B. Corine Land Cover 2018
    clc_targets = [
        CACHE_VEC_DIR / "land_use.gpkg",
        CACHE_VEC_DIR / "water_bodies.gpkg",
        CACHE_VEC_DIR / "wetlands.gpkg",
        CACHE_VEC_DIR / "valuable_vegetation.gpkg",
        CACHE_VEC_DIR / "settlements_clc.gpkg",
        CACHE_VEC_DIR / "built_up_clc.gpkg",
    ]
    if force or not all(p.exists() for p in clc_targets):
        t0 = time.time()
        clc_shp = RAW_DIR / "clc_2018(land use Romania)" / "Romania_18_st.shp"
        _log(f"Stage 1B: Extracting Corine Land Cover 2018 from {clc_shp.name}...")
        clc_gdf = pyogrio.read_dataframe(clc_shp, columns=["code_18"]).to_crs(CRS_3844)
        clc_gdf["code_18"] = clc_gdf["code_18"].astype(str).str.strip()
        clc_gdf["score"] = clc_gdf["code_18"].apply(_assign_solar_score).astype(np.int16)

        pyogrio.write_dataframe(
            clc_gdf[["code_18", "score", "geometry"]],
            CACHE_VEC_DIR / "land_use.gpkg",
            driver="GPKG",
        )
        sublayers = {
            "water_bodies.gpkg": CLC_WATER_CODES,
            "wetlands.gpkg": CLC_WETLAND_CODES,
            "valuable_vegetation.gpkg": CLC_VEGETATION_CODES,
            "settlements_clc.gpkg": CLC_SETTLEMENT_CODES,
            "built_up_clc.gpkg": CLC_BUILT_UP_CODES,
        }
        for fname, codes in sublayers.items():
            sub = clc_gdf.loc[clc_gdf["code_18"].isin(codes), ["geometry"]].copy()
            pyogrio.write_dataframe(sub, CACHE_VEC_DIR / fname, driver="GPKG")
        _log(f"  CLC 2018 done in {time.time() - t0:.1f}s ({len(clc_gdf):,} polygons)")
        del clc_gdf
        gc.collect()
    else:
        _log("Stage 1B: CLC national vectors already cached, skipping.")

    # 1C. Protected Areas
    prot_target = CACHE_VEC_DIR / "protected_areas.gpkg"
    if force or not prot_target.exists():
        t0 = time.time()
        prot_shp = RAW_DIR / "protected_areas_boundaries" / "protected_areas_epsg_3844.shp"
        _log(f"Stage 1C: Preparing Protected Areas from {prot_shp.name}...")
        prot_gdf = pyogrio.read_dataframe(prot_shp, columns=[]).to_crs(CRS_3844)
        prot_gdf["geometry"] = prot_gdf.geometry.make_valid()
        prot_gdf = prot_gdf.loc[prot_gdf.geometry.notna() & ~prot_gdf.geometry.is_empty, ["geometry"]].copy()
        pyogrio.write_dataframe(prot_gdf, prot_target, driver="GPKG")
        _log(f"  Protected areas done in {time.time() - t0:.1f}s ({len(prot_gdf):,} polygons)")
        del prot_gdf
        gc.collect()
    else:
        _log("Stage 1C: Protected areas already cached, skipping.")

    # 1D. Administrative Boundaries & National UAT Economic Scoring
    counties_3844_path = CACHE_VEC_DIR / "counties_3844.gpkg"
    counties_wgs84_path = BOUNDARIES_DIR / "counties_wgs84.gpkg"
    uat_econ_3844_path = CACHE_VEC_DIR / "uat_economic.gpkg"
    uat_wgs84_path = BOUNDARIES_DIR / "uat_wgs84.gpkg"

    if force or not all(
        p.exists() for p in [counties_3844_path, counties_wgs84_path, uat_econ_3844_path, uat_wgs84_path]
    ):
        t0 = time.time()
        _log("Stage 1D: Building County boundaries & National UAT economic dataset...")
        counties_gdf = gpd.read_file(RAW_DIR / "counties.gpkg").to_crs(CRS_3844)
        counties_gdf = counties_gdf.sort_values("name").reset_index(drop=True)
        counties_gdf["county_idx"] = np.arange(1, len(counties_gdf) + 1, dtype=np.int32)
        counties_gdf["area_ha"] = np.round(counties_gdf.geometry.area / 10_000.0, 1)
        keep_c = ["county_idx", "name", "mnemonic", "region", "area_ha", "geometry"]
        counties_gdf = counties_gdf[keep_c].copy()
        counties_gdf.to_file(counties_3844_path, driver="GPKG")

        counties_simp = counties_gdf.copy()
        counties_simp["geometry"] = counties_simp.geometry.simplify(150.0, preserve_topology=True)
        counties_simp.to_crs("EPSG:4326").to_file(counties_wgs84_path, driver="GPKG")

        uat_econ_gdf, stats = build_national_uat_economic(year=2025, save_path=uat_econ_3844_path)
        _log(f"  National UAT economic stats: {stats}")

        uat_simp = uat_econ_gdf.copy()
        uat_simp["geometry"] = uat_simp.geometry.simplify(80.0, preserve_topology=True)
        uat_simp.to_crs("EPSG:4326").to_file(uat_wgs84_path, driver="GPKG")
        _log(f"  Boundaries & UAT economic done in {time.time() - t0:.1f}s")
    else:
        _log("Stage 1D: Boundaries & UAT economic already cached, skipping.")


def _build_grid_bundle(
    out_dir: Path,
    buf_bounds: tuple[float, float, float, float],
    crop_bounds: tuple[float, float, float, float],
    res: float,
    boundary_geoms,
    uat_gdf: gpd.GeoDataFrame,
    counties_gdf: gpd.GeoDataFrame | None,
    dem_src: rasterio.DatasetReader,
    ghi_src: rasterio.DatasetReader,
) -> None:
    """Compute all 8 uint8 criterion scores, exclusion mask, and admin ID rasters for one grid."""
    bx0, by0, bx1, by1 = buf_bounds
    cx0, cy0, cx1, cy1 = crop_bounds

    buf_w = int(round((bx1 - bx0) / res))
    buf_h = int(round((by1 - by0) / res))
    buf_transform = from_origin(bx0, by1, res, res)
    buf_shape = (buf_h, buf_w)

    # Crop slice indices inside the buffered grid
    c0 = int(round((cx0 - bx0) / res))
    c1 = int(round((cx1 - bx0) / res))
    r0 = int(round((by1 - cy1) / res))
    r1 = int(round((by1 - cy0) / res))
    crop_transform = from_origin(cx0, cy1, res, res)
    crop_shape = (r1 - r0, c1 - c0)

    # Inside boundary mask on cropped grid
    inside_mask = features.rasterize(
        shapes=((g, 1) for g in boundary_geoms),
        out_shape=crop_shape,
        transform=crop_transform,
        fill=0,
        all_touched=False,
        dtype="uint8",
    ).astype(bool)

    # 1. DEM -> Slope (windowed warp in C++ directly from dem_src)
    dem_buf = np.full(buf_shape, np.nan, dtype=np.float32)
    reproject(
        source=rasterio.band(dem_src, 1),
        destination=dem_buf,
        src_transform=dem_src.transform,
        src_crs=dem_src.crs,
        dst_transform=buf_transform,
        dst_crs=CRS_3844,
        resampling=Resampling.bilinear,
        dst_nodata=np.nan,
    )
    slope_buf = _horn_slope_deg(dem_buf, res)
    del dem_buf
    slope_crop = slope_buf[r0:r1, c0:c1]
    del slope_buf
    slope_score = _bin_to_uint8(slope_crop, SLOPE_BINS, SLOPE_SCORES)
    slope_excl = (slope_crop > 15.0).astype(np.uint8)
    del slope_crop

    # 2. GHI (with coastal nearest-neighbor fill for coarse sea nodata pixels)
    ghi_crop = np.full(crop_shape, np.nan, dtype=np.float32)
    reproject(
        source=rasterio.band(ghi_src, 1),
        destination=ghi_crop,
        src_transform=ghi_src.transform,
        src_crs=ghi_src.crs,
        src_nodata=ghi_src.nodata,
        dst_transform=crop_transform,
        dst_crs=CRS_3844,
        resampling=Resampling.bilinear,
        dst_nodata=np.nan,
    )
    ghi_nan_inside = (~np.isfinite(ghi_crop)) & inside_mask
    if np.any(ghi_nan_inside) and np.any(np.isfinite(ghi_crop)):
        nn_idx = distance_transform_edt(~np.isfinite(ghi_crop), return_distances=False, return_indices=True)
        ghi_crop[ghi_nan_inside] = ghi_crop[nn_idx[0], nn_idx[1]][ghi_nan_inside]
    ghi_score = _bin_to_uint8(ghi_crop, GHI_BINS, GHI_SCORES)
    del ghi_crop

    # 3. Distance-based criteria (computed on buffered grid for zero border artifacts!)
    dist_roads = _distance_from_gpkg(CACHE_VEC_DIR / "roads.gpkg", buf_bounds, buf_shape, buf_transform, res)
    roads_score = _bin_to_uint8(dist_roads[r0:r1, c0:c1], ROADS_BINS, ROADS_SCORES)
    excl_mask = (dist_roads[r0:r1, c0:c1] <= EXCLUSION_BUFFERS["roads.gpkg"]).astype(np.uint8)
    del dist_roads

    dist_veg = _distance_from_gpkg(CACHE_VEC_DIR / "valuable_vegetation.gpkg", buf_bounds, buf_shape, buf_transform, res)
    vegetation_score = _bin_to_uint8(dist_veg[r0:r1, c0:c1], VEGETATION_BINS, VEGETATION_SCORES)
    excl_mask |= (dist_veg[r0:r1, c0:c1] <= EXCLUSION_BUFFERS["valuable_vegetation.gpkg"]).astype(np.uint8)
    del dist_veg

    dist_prot = _distance_from_gpkg(CACHE_VEC_DIR / "protected_areas.gpkg", buf_bounds, buf_shape, buf_transform, res)
    protected_score = _bin_to_uint8(dist_prot[r0:r1, c0:c1], PROTECTED_BINS, PROTECTED_SCORES)
    excl_mask |= (dist_prot[r0:r1, c0:c1] <= EXCLUSION_BUFFERS["protected_areas.gpkg"]).astype(np.uint8)
    del dist_prot

    dist_sub = _distance_from_gpkg(CACHE_VEC_DIR / "substations.gpkg", buf_bounds, buf_shape, buf_transform, res)
    dist_lines = _distance_from_gpkg(CACHE_VEC_DIR / "power_lines.gpkg", buf_bounds, buf_shape, buf_transform, res)
    dist_grid = np.minimum(dist_sub, dist_lines)
    del dist_sub, dist_lines
    power_grid_score = _bin_to_uint8(dist_grid[r0:r1, c0:c1], GRID_BINS, GRID_SCORES)
    del dist_grid

    # 4. Remaining exclusion layers
    excl_mask |= slope_excl
    del slope_excl

    for fname in ["railways.gpkg", "water_bodies.gpkg", "rivers.gpkg", "wetlands.gpkg"]:
        buf_m = EXCLUSION_BUFFERS[fname]
        d_arr = _distance_from_gpkg(CACHE_VEC_DIR / fname, buf_bounds, buf_shape, buf_transform, res)
        excl_mask |= (d_arr[r0:r1, c0:c1] <= buf_m).astype(np.uint8)
        del d_arr

    for fname in ["settlements.gpkg", "settlements_clc.gpkg", "built_up_clc.gpkg"]:
        gdf = _read_bbox(CACHE_VEC_DIR / fname, crop_bounds)
        excl_mask |= _rasterize_binary(gdf, crop_shape, crop_transform)

    # 5. Land use score (CLC 2018)
    lu_gdf = _read_bbox(CACHE_VEC_DIR / "land_use.gpkg", crop_bounds)
    if not lu_gdf.empty:
        land_use_score = features.rasterize(
            shapes=zip(lu_gdf.geometry, lu_gdf["score"].astype(np.uint8)),
            out_shape=crop_shape,
            transform=crop_transform,
            fill=0,
            all_touched=False,
            dtype="uint8",
        )
    else:
        land_use_score = np.zeros(crop_shape, dtype=np.uint8)
    del lu_gdf

    # 6. UAT economic score & UAT ID raster
    uat_local = uat_gdf.cx[cx0:cx1, cy0:cy1]
    if not uat_local.empty:
        uat_econ_score = features.rasterize(
            shapes=zip(uat_local.geometry, uat_local["score"].astype(np.uint8)),
            out_shape=crop_shape,
            transform=crop_transform,
            fill=1,
            all_touched=False,
            dtype="uint8",
        )
        uat_id_arr = features.rasterize(
            shapes=zip(uat_local.geometry, uat_local["uat_idx"].astype(np.uint16)),
            out_shape=crop_shape,
            transform=crop_transform,
            fill=0,
            all_touched=False,
            dtype="uint16",
        )
    else:
        uat_econ_score = np.ones(crop_shape, dtype=np.uint8)
        uat_id_arr = np.zeros(crop_shape, dtype=np.uint16)

    # Mask outside boundary and save all layers
    score_layers = {
        "power_grid": power_grid_score,
        "roads": roads_score,
        "ghi": ghi_score,
        "slope": slope_score,
        "vegetation": vegetation_score,
        "protected_areas": protected_score,
        "land_use": land_use_score,
        "uat_economic": uat_econ_score,
    }
    for name, arr in score_layers.items():
        arr[~inside_mask] = 0
        _write_geotiff(out_dir / f"{name}_score.tif", arr, crop_transform, CRS_3844, nodata=0)

    excl_out = np.where(inside_mask, excl_mask, 255).astype(np.uint8)
    _write_geotiff(out_dir / "exclusion_mask.tif", excl_out, crop_transform, CRS_3844, nodata=255)

    uat_id_arr[~inside_mask] = 0
    _write_geotiff(out_dir / "uat_id.tif", uat_id_arr, crop_transform, CRS_3844, nodata=0)

    if counties_gdf is not None:
        county_id_arr = features.rasterize(
            shapes=zip(counties_gdf.geometry, counties_gdf["county_idx"].astype(np.uint8)),
            out_shape=crop_shape,
            transform=crop_transform,
            fill=0,
            all_touched=False,
            dtype="uint8",
        )
        county_id_arr[~inside_mask] = 0
        _write_geotiff(out_dir / "county_id.tif", county_id_arr, crop_transform, CRS_3844, nodata=0)


def _snap_bounds(bounds: tuple[float, float, float, float], res: float) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = bounds
    return (
        math.floor(x0 / res) * res,
        math.floor(y0 / res) * res,
        math.ceil(x1 / res) * res,
        math.ceil(y1 / res) * res,
    )


def run_pipeline(
    skip_vectors: bool = False,
    only_national: bool = False,
    only_counties: list[str] | None = None,
    force: bool = False,
) -> None:
    t_start = time.time()
    if not skip_vectors:
        extract_national_vectors(force=force)

    counties_gdf = gpd.read_file(CACHE_VEC_DIR / "counties_3844.gpkg")
    uat_gdf = gpd.read_file(CACHE_VEC_DIR / "uat_economic.gpkg")

    with rasterio.open(RAW_DIR / "dem.tif") as dem_src, rasterio.open(RAW_DIR / "GHI.tif") as ghi_src:
        # Stage 2: National 100m overview
        if only_counties is None:
            nat_ready = (NATIONAL_DIR / "county_id.tif").exists() and (NATIONAL_DIR / "exclusion_mask.tif").exists()
            if force or not nat_ready:
                t0 = time.time()
                _log("Stage 2: Building National 100m precomputed grid...")
                _build_grid_bundle(
                    out_dir=NATIONAL_DIR,
                    buf_bounds=NATIONAL_BOUNDS_3844,
                    crop_bounds=NATIONAL_BOUNDS_3844,
                    res=100.0,
                    boundary_geoms=counties_gdf.geometry,
                    uat_gdf=uat_gdf,
                    counties_gdf=counties_gdf,
                    dem_src=dem_src,
                    ghi_src=ghi_src,
                )
                _log(f"  National 100m complete in {time.time() - t0:.1f}s")
            else:
                _log("Stage 2: National 100m already exists, skipping.")

        # Stage 3: All 42 counties at 30m
        if not only_national:
            target_counties = counties_gdf
            if only_counties:
                upper_set = {c.upper() for c in only_counties}
                target_counties = counties_gdf.loc[counties_gdf["mnemonic"].str.upper().isin(upper_set)]

            total = len(target_counties)
            _log(f"Stage 3: Building 30m grids for {total} counties...")
            for idx, row in enumerate(target_counties.itertuples(index=False), start=1):
                mn = str(row.mnemonic)
                out_dir = COUNTIES_30M_DIR / mn
                if not force and (out_dir / "exclusion_mask.tif").exists() and (out_dir / "uat_id.tif").exists():
                    continue
                t0 = time.time()
                crop_b = _snap_bounds(row.geometry.bounds, 30.0)
                buf_b = (
                    crop_b[0] - COUNTY_BUFFER_M,
                    crop_b[1] - COUNTY_BUFFER_M,
                    crop_b[2] + COUNTY_BUFFER_M,
                    crop_b[3] + COUNTY_BUFFER_M,
                )
                _build_grid_bundle(
                    out_dir=out_dir,
                    buf_bounds=buf_b,
                    crop_bounds=crop_b,
                    res=30.0,
                    boundary_geoms=[row.geometry],
                    uat_gdf=uat_gdf,
                    counties_gdf=None,
                    dem_src=dem_src,
                    ghi_src=ghi_src,
                )
                _log(f"  [{idx:02d}/{total}] {row.name} ({mn}) 30m done in {time.time() - t0:.1f}s")
                gc.collect()

            # Compute baseline 30m county summary CSV across all built counties
            _log("Stage 3B: Computing baseline 30m county summary table...")
            summary_rows = []
            for row in counties_gdf.itertuples(index=False):
                mn = str(row.mnemonic)
                if not (COUNTIES_30M_DIR / mn / "exclusion_mask.tif").exists():
                    continue
                bundle = load_bundle(mn)
                suit = compute_wlc_fast(bundle, SOLAR_AHP_WEIGHTS)
                valid_px = int(np.count_nonzero(np.isfinite(suit)))
                raa_px = int(np.count_nonzero(suit >= 5.0))
                total_ha = bundle.inside_pixel_count * bundle.pixel_ha
                raa_ha = raa_px * bundle.pixel_ha
                tech_mw = raa_ha * 0.5
                econ_mw = tech_mw * 0.10
                mean_score = float(np.nanmean(suit)) if valid_px > 0 else np.nan
                summary_rows.append(
                    {
                        "county_idx": int(row.county_idx),
                        "mnemonic": mn,
                        "name": row.name,
                        "region": row.region,
                        "area_ha_30m": round(total_ha, 1),
                        "raa_ha_30m": round(raa_ha, 1),
                        "raa_pct_30m": round((raa_ha / max(total_ha, 1e-9)) * 100.0, 2),
                        "mean_score_30m": round(mean_score, 2) if np.isfinite(mean_score) else np.nan,
                        "tech_mw_30m": round(tech_mw, 1),
                        "econ_mw_30m": round(econ_mw, 2),
                    }
                )
                del bundle, suit
            pd.DataFrame(summary_rows).to_csv(
                PRECOMPUTED_DIR / "baseline_30m_county_summary.csv", index=False
            )

    _log(f"Pipeline finished in {time.time() - t_start:.1f}s.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Romania 100m + 42-county 30m solar MCDA cache.")
    parser.add_argument("--skip-vectors", action="store_true", help="Skip Stage 1 vector extraction.")
    parser.add_argument("--only-national", action="store_true", help="Build only the national 100m grid.")
    parser.add_argument("--counties", nargs="+", help="Build only specific county mnemonics (e.g. BH CJ B).")
    parser.add_argument("--force", action="store_true", help="Overwrite existing cached files.")
    args = parser.parse_args()
    run_pipeline(
        skip_vectors=args.skip_vectors,
        only_national=args.only_national,
        only_counties=args.counties,
        force=args.force,
    )


if __name__ == "__main__":
    main()
