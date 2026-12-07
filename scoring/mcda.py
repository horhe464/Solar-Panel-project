from collections.abc import Mapping, Sequence
from pathlib import Path
import numpy as np
import pandas as pd
import rioxarray
import xarray as xr

from .grid_utils import _np_to_darray, load_reference_grid
from .layer_score import SCORES_DIR, compute_all_scores

# RENewLand Report (December 2025) - Table 2 (p. 8): AHP Weights - Solar Photovoltaic Energy
SOLAR_AHP_WEIGHTS: dict[str, float] = {
    "power_grid": 0.135,
    "roads": 0.048,
    "ghi": 0.104,
    "slope": 0.073,
    "vegetation": 0.210,
    "protected_areas": 0.249,
    "land_use": 0.117,
    "uat_economic": 0.065,
}

CRITERIA_LABELS_RO: dict[str, str] = {
    "power_grid": "Rețea electrică (stații & linii)",
    "roads": "Accesibilitate drumuri",
    "ghi": "Radiație solară (GHI)",
    "slope": "Pantă teren",
    "vegetation": "Distanță vegetație valoroasă",
    "protected_areas": "Distanță arii protejate",
    "land_use": "Utilizarea terenului (CLC)",
    "uat_economic": "Indicator economic UAT",
}

# Saaty Random Consistency Index (RI) for pairwise comparison matrices of size n = 1..15
_SAATY_RI: dict[int, float] = {
    1: 0.00,
    2: 0.00,
    3: 0.58,
    4: 0.90,
    5: 1.12,
    6: 1.24,
    7: 1.32,
    8: 1.41,
    9: 1.45,
    10: 1.49,
    11: 1.51,
    12: 1.48,
    13: 1.56,
    14: 1.57,
    15: 1.59,
}


def default_ahp_matrix(weights: Mapping[str, float] = SOLAR_AHP_WEIGHTS) -> np.ndarray:
    """Build a consistent pairwise comparison matrix (a_ij = w_i / w_j) from weights."""
    w_vec = np.array(list(weights.values()), dtype="float64")
    return w_vec[:, None] / w_vec[None, :]


def evaluate_ahp_matrix(
    matrix: np.ndarray,
    criteria_names: Sequence[str],
) -> tuple[dict[str, float], float, float]:
    """Compute normalized AHP criterion weights, Consistency Ratio (CR), and lambda_max.

    Validates structural matrix properties (square, positive, 1s on diagonal, reciprocal),
    but does NOT raise when CR >= 0.10 so interactive UIs can display live warnings.
    """
    mat = np.asarray(matrix, dtype="float64")
    if mat.ndim != 2 or mat.shape[0] < 1 or mat.shape[0] != mat.shape[1]:
        raise ValueError("AHP matrix must be a non-empty square 2D array (n x n).")

    n = mat.shape[0]
    if len(criteria_names) != n:
        raise ValueError(
            f"Length of 'criteria_names' ({len(criteria_names)}) must match matrix size ({n})."
        )
    if n not in _SAATY_RI:
        raise ValueError(
            f"Unsupported AHP matrix size n={n}. Supported range is 1..{max(_SAATY_RI)}."
        )
    if not np.all(np.isfinite(mat)) or np.any(mat <= 0):
        raise ValueError("AHP matrix entries must be finite and strictly positive.")
    if not np.allclose(np.diag(mat), 1.0, atol=1e-6) or not np.allclose(
        mat * mat.T, 1.0, rtol=1e-2, atol=1e-2
    ):
        raise ValueError(
            "AHP matrix must have 1s on the diagonal and be reciprocal (a_ij = 1 / a_ji)."
        )

    eigvals, eigvecs = np.linalg.eig(mat)
    max_idx = int(np.argmax(eigvals.real))
    lambda_max = float(eigvals[max_idx].real)

    raw_weights = np.abs(eigvecs[:, max_idx].real)
    weights = raw_weights / raw_weights.sum()

    ci = 0.0 if n <= 2 else max(0.0, (lambda_max - n) / (n - 1))
    ri = _SAATY_RI[n]
    cr = 0.0 if ri == 0.0 else float(ci / ri)

    return {name: round(float(w), 6) for name, w in zip(criteria_names, weights)}, cr, lambda_max


def compute_ahp_weights(
    matrix: np.ndarray,
    criteria_names: Sequence[str],
    max_cr: float = 0.10,
) -> tuple[dict[str, float], float]:
    """Compute normalized AHP criterion weights and Consistency Ratio (CR).

    Raises ValueError if CR >= max_cr.
    """
    weights, cr, _ = evaluate_ahp_matrix(matrix, criteria_names)
    if cr >= max_cr:
        raise ValueError(
            f"AHP matrix is inconsistent: CR = {cr:.3f} >= {max_cr:.2f}."
        )
    return weights, cr


def load_saved_scores(
    scores_dir: Path = SCORES_DIR,
    criteria: Sequence[str] | None = None,
    ref_grid: xr.DataArray | None = None,
) -> dict[str, xr.DataArray] | None:
    """Load precomputed criterion score rasters and exclusion mask from disk.

    Returns None if any required GeoTIFF is missing or does not match the
    spatial shape and bounds of the current reference grid (e.g., after
    switching to a new county), allowing callers to recompute all layers.
    """
    names = list(criteria) if criteria is not None else list(SOLAR_AHP_WEIGHTS.keys())
    excl_path = scores_dir / "exclusion_mask.tif"
    if not excl_path.exists():
        return None

    if ref_grid is None:
        ref_grid, _ = load_reference_grid()
    ref_shape = ref_grid.shape
    ref_bounds = ref_grid.rio.bounds()

    loaded: dict[str, xr.DataArray] = {}
    paths_by_key = {name: scores_dir / f"{name}_score.tif" for name in names}
    paths_by_key["exclusion_mask"] = excl_path

    for key, tif_path in paths_by_key.items():
        if not tif_path.exists():
            for opened in loaded.values():
                opened.close()
            return None
        da = rioxarray.open_rasterio(tif_path, masked=True).squeeze("band", drop=True)
        if da.shape != ref_shape or not np.allclose(
            da.rio.bounds(), ref_bounds, atol=1e-2
        ):
            da.close()
            for opened in loaded.values():
                opened.close()
            return None
        loaded[key] = da

    return loaded


def compute_suitability(
    layers: Mapping[str, xr.DataArray] | None = None,
    weights: Mapping[str, float] | None = None,
    raa_min_score: float = 5.0,
    save: bool = True,
    scores_dir: Path = SCORES_DIR,
) -> tuple[xr.DataArray, xr.DataArray]:
    """Compute MCDA solar suitability and Renewable Acceleration Areas (RAA).

    Combines normalized criterion score rasters via Weighted Linear Combination
    (WLC), removes pixels outside the county or inside the exclusion mask, and
    extracts RAA zones where suitability >= raa_min_score.
    """
    active_weights = SOLAR_AHP_WEIGHTS if weights is None else weights
    if not active_weights:
        raise ValueError("Weights mapping must not be empty.")
    if any(w < 0 for w in active_weights.values()):
        raise ValueError("All criterion weights must be non-negative.")

    weight_sum = float(sum(active_weights.values()))
    if weight_sum <= 0.0:
        raise ValueError("Sum of criterion weights must be strictly positive.")

    ref_grid, county_mask = load_reference_grid()
    crs = ref_grid.rio.crs

    if layers is None:
        layers = load_saved_scores(
            scores_dir=scores_dir,
            criteria=list(active_weights.keys()),
            ref_grid=ref_grid,
        )
    if layers is None:
        layers = compute_all_scores(save=save, scores_dir=scores_dir)

    required_keys = [*active_weights.keys(), "exclusion_mask"]
    missing = [key for key in required_keys if key not in layers]
    if missing:
        raise KeyError(f"Missing required score layers: {missing}.")

    for key in required_keys:
        if layers[key].shape != ref_grid.shape:
            raise ValueError(
                f"Layer '{key}' shape {layers[key].shape} does not match "
                f"reference grid shape {ref_grid.shape}."
            )

    norm_weights = {k: w / weight_sum for k, w in active_weights.items()}

    # Weighted Linear Combination (WLC): any NaN (NoData) in a criterion invalidates that pixel
    wlc_vals = np.zeros(ref_grid.shape, dtype="float32")
    for name, w in norm_weights.items():
        wlc_vals += np.asarray(layers[name].values, dtype="float32") * np.float32(w)

    excl_vals = np.asarray(layers["exclusion_mask"].values)
    valid_mask = county_mask.values & (excl_vals == 0) & np.isfinite(wlc_vals)

    suit_vals = np.where(valid_mask, wlc_vals, np.nan).astype("float32")
    suitability = _np_to_darray(suit_vals, ref_grid).rio.write_nodata(np.nan)

    raa_vals = np.where(suit_vals >= raa_min_score, suit_vals, np.nan).astype("float32")
    raa_zones = _np_to_darray(raa_vals, ref_grid).rio.write_nodata(np.nan)

    if save:
        scores_dir.mkdir(parents=True, exist_ok=True)
        suitability.rio.write_crs(crs).rio.write_nodata(np.nan).rio.to_raster(
            scores_dir / "suitability_score.tif", compress="deflate"
        )
        raa_zones.rio.write_crs(crs).rio.write_nodata(np.nan).rio.to_raster(
            scores_dir / "raa_zones.tif", compress="deflate"
        )

    return suitability, raa_zones


def suitability_summary(
    suitability: xr.DataArray,
    county_mask: xr.DataArray | None = None,
    raa_min_score: float = 5.0,
    mw_per_ha: float = 0.5,
    economic_factor: float = 0.10,
) -> pd.DataFrame:
    """Summarize area and solar PV capacity potential by discrete suitability class.

    Uses floor-based class intervals ([k, k+1)) so integer classes align
    consistently with the continuous RAA threshold (suitability >= raa_min_score),
    and computes the TOTAL RAA row directly from exact RAA pixel counts.
    """
    if county_mask is None:
        _, county_mask = load_reference_grid()

    res_x, res_y = suitability.rio.resolution()
    pixel_ha = abs(res_x * res_y) / 10_000.0
    total_county_ha = float(county_mask.values.sum()) * pixel_ha
    if total_county_ha <= 0.0:
        raise ValueError("County mask contains no valid pixels.")

    threshold_label = f"{raa_min_score:g}"
    econ_pct_label = f"{economic_factor * 100:g}%"

    col_class = "Suitability Class"
    col_raa = f"RAA Eligible (>={threshold_label})"
    col_area_ha = "Area [ha]"
    col_area_pct = "County Share [%]"
    col_tech_mw = "Technical Potential [MW]"
    col_econ_mw = f"Economic Potential ({econ_pct_label}) [MW]"
    columns = [
        col_class,
        col_raa,
        col_area_ha,
        col_area_pct,
        col_tech_mw,
        col_econ_mw,
    ]

    valid_scores = suitability.values[np.isfinite(suitability.values)]
    if valid_scores.size == 0:
        return pd.DataFrame(columns=columns)

    score_classes = np.floor(valid_scores).astype(int)
    unique_classes, counts = np.unique(score_classes, return_counts=True)

    rows = []
    for cls, px_count in zip(unique_classes, counts):
        area_ha = int(px_count) * pixel_ha
        pct_county = (area_ha / total_county_ha) * 100.0
        tech_mw = area_ha * mw_per_ha
        econ_mw = tech_mw * economic_factor
        rows.append(
            {
                col_class: str(int(cls)),
                col_raa: bool(cls >= raa_min_score),
                col_area_ha: round(area_ha, 1),
                col_area_pct: round(pct_county, 2),
                col_tech_mw: round(tech_mw, 1),
                col_econ_mw: round(econ_mw, 2),
            }
        )

    raa_px_count = int((valid_scores >= raa_min_score).sum())
    raa_area_ha = raa_px_count * pixel_ha
    raa_pct_county = (raa_area_ha / total_county_ha) * 100.0
    raa_tech_mw = raa_area_ha * mw_per_ha
    raa_econ_mw = raa_tech_mw * economic_factor

    rows.append(
        {
            col_class: f"TOTAL RAA (>={threshold_label})",
            col_raa: True,
            col_area_ha: round(raa_area_ha, 1),
            col_area_pct: round(raa_pct_county, 2),
            col_tech_mw: round(raa_tech_mw, 1),
            col_econ_mw: round(raa_econ_mw, 2),
        }
    )

    return pd.DataFrame(rows, columns=columns)
