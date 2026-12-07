from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.crs import CRS
from rasterio.io import MemoryFile
from rasterio.transform import Affine

from .mcda import SOLAR_AHP_WEIGHTS

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PRECOMPUTED_DIR = PROJECT_ROOT / "data" / "precomputed"
NATIONAL_DIR = PRECOMPUTED_DIR / "national_100m"
COUNTIES_30M_DIR = PRECOMPUTED_DIR / "counties_30m"
BOUNDARIES_DIR = PRECOMPUTED_DIR / "boundaries"

CRITERIA_KEYS: tuple[str, ...] = tuple(SOLAR_AHP_WEIGHTS.keys())


@dataclass
class PrecomputedBundle:
    scope: str  # "national" or county mnemonic (e.g. "BH")
    scores_u8: dict[str, np.ndarray]
    exclusion_u8: np.ndarray
    county_id: np.ndarray | None
    uat_id: np.ndarray
    transform: Affine
    crs: CRS
    bounds_3844: tuple[float, float, float, float]
    pixel_ha: float
    inside_pixel_count: int


def list_available_counties(counties_dir: Path = COUNTIES_30M_DIR) -> list[str]:
    if not counties_dir.exists():
        return []
    return sorted(
        d.name
        for d in counties_dir.iterdir()
        if d.is_dir() and (d / "exclusion_mask.tif").exists()
    )


def load_bundle(
    scope: str = "national",
    precomputed_dir: Path = PRECOMPUTED_DIR,
) -> PrecomputedBundle:
    """Load compact uint8/uint16 precomputed rasters for national 100m or a 30m county."""
    if scope == "national":
        base_dir = precomputed_dir / "national_100m"
    else:
        base_dir = precomputed_dir / "counties_30m" / scope

    excl_path = base_dir / "exclusion_mask.tif"
    if not excl_path.exists():
        raise FileNotFoundError(f"Precomputed bundle not found at {base_dir}")

    with rasterio.open(excl_path) as src:
        exclusion_u8 = src.read(1)
        transform = src.transform
        crs = src.crs
        bounds = (src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top)
        res_x, res_y = src.res
        pixel_ha = abs(res_x * res_y) / 10_000.0

    scores_u8: dict[str, np.ndarray] = {}
    for key in CRITERIA_KEYS:
        with rasterio.open(base_dir / f"{key}_score.tif") as src:
            scores_u8[key] = src.read(1)

    county_id: np.ndarray | None = None
    county_id_path = base_dir / "county_id.tif"
    if county_id_path.exists():
        with rasterio.open(county_id_path) as src:
            county_id = src.read(1)

    with rasterio.open(base_dir / "uat_id.tif") as src:
        uat_id = src.read(1)

    inside_pixel_count = int(np.count_nonzero(exclusion_u8 != 255))

    return PrecomputedBundle(
        scope=scope,
        scores_u8=scores_u8,
        exclusion_u8=exclusion_u8,
        county_id=county_id,
        uat_id=uat_id,
        transform=transform,
        crs=crs,
        bounds_3844=bounds,
        pixel_ha=pixel_ha,
        inside_pixel_count=inside_pixel_count,
    )


def compute_wlc_fast(
    bundle: PrecomputedBundle,
    weights: Mapping[str, float] | None = None,
) -> np.ndarray:
    """Compute float32 WLC suitability directly from compact uint8 score layers.

    Uses a single float32 accumulator and boolean valid mask for minimal memory footprint
    (suitable for Streamlit Community Cloud 1 GB RAM limit even on the 38M-pixel national grid).
    """
    active_weights = SOLAR_AHP_WEIGHTS if weights is None else weights
    if not active_weights:
        raise ValueError("Weights mapping must not be empty.")
    if any(w < 0 for w in active_weights.values()):
        raise ValueError("All criterion weights must be non-negative.")

    weight_sum = float(sum(active_weights.values()))
    if weight_sum <= 0.0:
        raise ValueError("Sum of criterion weights must be strictly positive.")

    norm_weights = {k: float(w) / weight_sum for k, w in active_weights.items()}

    shape = bundle.exclusion_u8.shape
    h = shape[0]
    wlc = np.full(shape, np.nan, dtype=np.float32)
    chunk_rows = 512

    for r0 in range(0, h, chunk_rows):
        r1 = min(h, r0 + chunk_rows)
        valid_c = bundle.exclusion_u8[r0:r1] == 0
        acc_c = np.zeros(valid_c.shape, dtype=np.float32)
        for key in CRITERIA_KEYS:
            layer_c = bundle.scores_u8[key][r0:r1]
            valid_c &= layer_c > 0
            w = norm_weights.get(key, 0.0)
            if w > 0.0:
                acc_c += layer_c * np.float32(w)
        wlc_slice = wlc[r0:r1]
        wlc_slice[valid_c] = acc_c[valid_c]

    return wlc


def summarize_classes_fast(
    suitability_vals: np.ndarray,
    inside_pixel_count: int,
    pixel_ha: float,
    raa_min_score: float = 5.0,
    mw_per_ha: float = 0.5,
    economic_factor: float = 0.10,
    area_share_label: str = "Pondere Teritoriu [%]",
) -> pd.DataFrame:
    """Fast numpy summary of area and solar PV potential by discrete suitability class."""
    total_area_ha = float(inside_pixel_count) * pixel_ha
    if total_area_ha <= 0.0:
        return pd.DataFrame()

    threshold_label = f"{raa_min_score:g}"
    econ_pct_label = f"{economic_factor * 100:g}%"

    col_class = "Clasă Pretabilitate"
    col_raa = f"Eligibil RAA (>={threshold_label})"
    col_area_ha = "Suprafață [ha]"
    col_area_pct = area_share_label
    col_tech_mw = "Potențial Tehnic [MW]"
    col_econ_mw = f"Potențial Economic ({econ_pct_label}) [MW]"
    columns = [
        col_class,
        col_raa,
        col_area_ha,
        col_area_pct,
        col_tech_mw,
        col_econ_mw,
    ]

    valid_scores = suitability_vals[np.isfinite(suitability_vals)]
    if valid_scores.size == 0:
        return pd.DataFrame(columns=columns)

    score_classes = np.floor(valid_scores).astype(np.int32)
    counts = np.bincount(np.clip(score_classes, 0, 10), minlength=11)

    rows = []
    for cls in range(1, 11):
        px_count = int(counts[cls])
        if px_count == 0:
            continue
        area_ha = px_count * pixel_ha
        pct = (area_ha / total_area_ha) * 100.0
        tech_mw = area_ha * mw_per_ha
        econ_mw = tech_mw * economic_factor
        rows.append(
            {
                col_class: str(cls),
                col_raa: bool(cls >= raa_min_score),
                col_area_ha: round(area_ha, 1),
                col_area_pct: round(pct, 2),
                col_tech_mw: round(tech_mw, 1),
                col_econ_mw: round(econ_mw, 2),
            }
        )

    raa_px_count = int(np.count_nonzero(valid_scores >= raa_min_score))
    raa_area_ha = raa_px_count * pixel_ha
    raa_pct = (raa_area_ha / total_area_ha) * 100.0
    raa_tech_mw = raa_area_ha * mw_per_ha
    raa_econ_mw = raa_tech_mw * economic_factor

    rows.append(
        {
            col_class: f"TOTAL RAA (>={threshold_label})",
            col_raa: True,
            col_area_ha: round(raa_area_ha, 1),
            col_area_pct: round(raa_pct, 2),
            col_tech_mw: round(raa_tech_mw, 1),
            col_econ_mw: round(raa_econ_mw, 2),
        }
    )

    return pd.DataFrame(rows, columns=columns)


def summarize_by_zone_fast(
    suitability_vals: np.ndarray,
    exclusion_u8: np.ndarray,
    zone_id_arr: np.ndarray,
    zone_meta_df: pd.DataFrame,
    id_col: str,
    pixel_ha: float,
    raa_min_score: float = 5.0,
    mw_per_ha: float = 0.5,
    economic_factor: float = 0.10,
) -> pd.DataFrame:
    """Vectorized chunked zonal solar PV potential aggregation via np.bincount (<20 MB peak overhead)."""
    h = zone_id_arr.shape[0]
    max_id = int(zone_meta_df[id_col].max())
    minlen = max_id + 1
    chunk_rows = 512

    total_px = np.zeros(minlen, dtype=np.int64)
    excl_px = np.zeros(minlen, dtype=np.int64)
    valid_px = np.zeros(minlen, dtype=np.int64)
    raa_px = np.zeros(minlen, dtype=np.int64)
    score_sum = np.zeros(minlen, dtype=np.float64)

    for r0 in range(0, h, chunk_rows):
        r1 = min(h, r0 + chunk_rows)
        z_c = zone_id_arr[r0:r1].ravel()
        inside = z_c > 0
        if not np.any(inside):
            continue
        z_in = z_c[inside]
        e_in = exclusion_u8[r0:r1].ravel()[inside]
        s_in = suitability_vals[r0:r1].ravel()[inside]

        total_px += np.bincount(z_in, minlength=minlen)
        excl_px += np.bincount(z_in[e_in == 1], minlength=minlen)

        valid_s = np.isfinite(s_in)
        if np.any(valid_s):
            z_v = z_in[valid_s]
            s_v = s_in[valid_s]
            valid_px += np.bincount(z_v, minlength=minlen)
            score_sum += np.bincount(z_v, weights=s_v, minlength=minlen)
            raa_m = s_v >= raa_min_score
            if np.any(raa_m):
                raa_px += np.bincount(z_v[raa_m], minlength=minlen)

    ids = zone_meta_df[id_col].to_numpy(dtype=np.int64)
    tot_ha = total_px[ids] * pixel_ha
    excl_ha = excl_px[ids] * pixel_ha
    raa_ha = raa_px[ids] * pixel_ha
    v_px = valid_px[ids]
    mean_score = np.where(v_px > 0, score_sum[ids] / np.maximum(v_px, 1), np.nan)

    tech_mw = raa_ha * mw_per_ha
    econ_mw = tech_mw * economic_factor
    raa_share = np.where(tot_ha > 0, (raa_ha / np.maximum(tot_ha, 1e-9)) * 100.0, 0.0)
    excl_share = np.where(tot_ha > 0, (excl_ha / np.maximum(tot_ha, 1e-9)) * 100.0, 0.0)

    out = zone_meta_df.copy()
    out["Suprafață Totală [ha]"] = np.round(tot_ha, 1)
    out["Exclus [%]"] = np.round(excl_share, 2)
    out["Suprafață RAA [ha]"] = np.round(raa_ha, 1)
    out["Pondere RAA [%]"] = np.round(raa_share, 2)
    out["Scor Mediu"] = np.round(mean_score, 2)
    out["Potențial Tehnic [MW]"] = np.round(tech_mw, 1)
    out["Potențial Economic [MW]"] = np.round(econ_mw, 2)

    return out.sort_values("Potențial Economic [MW]", ascending=False).reset_index(drop=True)


def export_geotiff_bytes(
    arr: np.ndarray,
    transform: Affine,
    crs: CRS,
    nodata: float = np.nan,
) -> bytes:
    """Encode a 2D float32 array as a DEFLATE-compressed GeoTIFF in memory."""
    arr_f32 = np.asarray(arr, dtype=np.float32)
    profile = {
        "driver": "GTiff",
        "height": arr_f32.shape[0],
        "width": arr_f32.shape[1],
        "count": 1,
        "dtype": "float32",
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
        "compress": "deflate",
        "predictor": 2,
        "tiled": True,
        "blockxsize": 256,
        "blockysize": 256,
    }
    with MemoryFile() as memfile:
        with memfile.open(**profile) as dst:
            dst.write(arr_f32, 1)
        return memfile.read()
