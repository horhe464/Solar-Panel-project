import difflib
import re
import subprocess
import sys
import unicodedata
import urllib.request
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from zone_name import zone_name

RSCRIPT_PATH = Path(r"C:\Program Files\R\R-4.6.1\bin\Rscript.exe")

_ROMANIAN_LOWER_PARTICLES = {
    "de", "din", "la", "pe", "sub", "cel", "cea", "cei", "cele",
    "lui", "cu", "în", "și", "spre", "peste", "între", "lângă", "după",
    "al", "ai", "ale",
}


def format_romanian_uat_name(raw: str) -> str:
    """Fix broken title-casing after Romanian diacritics (e.g. 'FăLciu' -> 'Fălciu')."""
    s = str(raw).strip()
    s = s.replace("Ş", "Ș").replace("ş", "ș").replace("Ţ", "Ț").replace("ţ", "ț")
    s = re.sub(r"\s+", " ", s).lower()
    parts = re.split(r"([\s\-]+)", s)
    out: list[str] = []
    word_pos = 0
    for token in parts:
        if not token or re.fullmatch(r"[\s\-]+", token):
            out.append(token)
            continue
        if re.fullmatch(r"([a-zăâîșț]\.)+", token):
            out.append(token.upper())
        elif word_pos > 0 and re.fullmatch(r"(i|ii|iii|iv|v|vi)", token):
            out.append(token.upper())
        elif word_pos > 0 and token in _ROMANIAN_LOWER_PARTICLES:
            out.append(token)
        else:
            out.append(token[0].upper() + token[1:])
        word_pos += 1
    return "".join(out)


def canonical_uat_type_code(raw_level: str) -> str:
    """Map raw ANCPI natLevName strings to canonical type codes."""
    clean = _strip_diacritics(raw_level).strip().lower()
    if "sect" in clean:
        return "sector"
    if "resedinta" in clean and "altul" not in clean:
        return "municipiu_resedinta"
    if "municipiu" in clean:
        return "municipiu"
    if "oras" in clean:
        return "oras"
    return "comuna"


def _strip_diacritics(s: str) -> str:
    s = str(s).replace("Ş", "S").replace("ş", "s").replace("Ţ", "T").replace("ţ", "t")
    s = s.replace("Ș", "S").replace("ș", "s").replace("Ț", "T").replace("ț", "t")
    return "".join(
        c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
    )


def normalize_uat_name(s: str) -> str:
    s = _strip_diacritics(s)
    s = s.upper().replace("-", " ").replace(".", " ").strip()
    s = re.sub(r"^(MUNICIPIUL|MUNICIPIU|ORASUL|ORAS|COMUNA)\s+", "", s)
    return re.sub(r"\s+", " ", s)


def _extract_uat_level(s: str) -> str:
    clean = _strip_diacritics(s).upper().strip()
    if clean.startswith("MUNICIPIU"):
        return "M"
    if clean.startswith("ORAS"):
        return "O"
    if clean.startswith("COMUNA"):
        return "C"
    return ""


def _fold_romanian_vowels(s: str) -> str:
    return s.replace("A", "I")


def score_from_percentile(pct: float) -> int:
    if pct <= 25.0:
        return 10
    if pct <= 50.0:
        return 7
    if pct <= 80.0:
        return 4
    return 1


def _ensure_revenues_file(year: int = 2025) -> Path:
    revenues_path = PROJECT_ROOT / "raw_data" / "revenues_per_uat.xlsx"
    if not revenues_path.exists():
        url = f"http://www.dpfbl.mdrap.ro/venituri_si_cheltuieli_uat/Anexa24_{year}.xlsx"
        urllib.request.urlretrieve(url, revenues_path)
    return revenues_path


def _ensure_population_file(year: int = 2025) -> Path:
    pop_path = PROJECT_ROOT / "raw_data" / "population_per_uat.xlsx"
    if not pop_path.exists():
        r_script = PROJECT_ROOT / "transform_data" / "tempo_pop.r"
        subprocess.run(
            [str(RSCRIPT_PATH), str(r_script), str(year)],
            cwd=PROJECT_ROOT,
            check=True,
        )
    return pop_path


def parse_all_revenues(year: int = 2025) -> tuple[pd.DataFrame, float]:
    """Parse Anexa24 revenues Excel for all 42 Romanian counties in one pass.

    Returns
    -------
    revenues_df : pd.DataFrame
        Columns: ['county_norm', 'level', 'uat_norm', 'total_revenues', 'raw_label']
    bucuresti_total_rev : float
        Aggregate total revenues for Municipiul Bucuresti (TOTAL JUDET row).
    """
    revenues_path = _ensure_revenues_file(year)
    raw = pd.read_excel(revenues_path, sheet_name="Sheet2", usecols=[0, 1], header=None)

    records: list[dict] = []
    current_county: str | None = None
    bucuresti_total_rev: float = 0.0

    for label, val in zip(raw.iloc[:, 0], raw.iloc[:, 1]):
        if pd.isna(label):
            continue
        text = str(label).strip()
        text_norm = _strip_diacritics(text)
        text_upper = text_norm.upper()

        if text_upper.startswith("JUDETUL:"):
            county_raw = text.split(":", 1)[1].strip()
            current_county = normalize_uat_name(county_raw)
            continue

        if current_county is None:
            continue

        if current_county == "BUCURESTI" and "TOTAL JUDET" in text_upper:
            try:
                bucuresti_total_rev = float(val)
            except (TypeError, ValueError):
                pass
            continue

        if " - " in text or re.match(r"^\d+\s*-", text):
            parts = text.split("-", 1)
            if len(parts) < 2:
                continue
            uat_raw = parts[1].strip()
            try:
                rev_val = float(val)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(rev_val):
                continue
            records.append(
                {
                    "county_norm": current_county,
                    "level": _extract_uat_level(uat_raw),
                    "uat_norm": normalize_uat_name(uat_raw),
                    "total_revenues": round(rev_val, 2),
                    "raw_label": text,
                }
            )

    return pd.DataFrame(records), bucuresti_total_rev


def download_revenues(year: int = 2025, county_name: str | None = None) -> pd.DataFrame:
    """Return UAT revenues DataFrame for a single county (backward-compatible)."""
    target_county = normalize_uat_name(zone_name() if county_name is None else county_name)
    all_rev, _ = parse_all_revenues(year)
    county_rev = all_rev.loc[all_rev["county_norm"] == target_county].copy()
    county_rev = county_rev.rename(
        columns={
            "raw_label": "Fiscal Code - UAT",
            "total_revenues": "Total Revenues",
            "uat_norm": "UAT",
        }
    )
    return county_rev[["Fiscal Code - UAT", "Total Revenues", "UAT"]].reset_index(drop=True)


def tempo_pop(year: int = 2025, county_name: str | None = None) -> pd.DataFrame:
    """Return UAT population DataFrame for a single county (backward-compatible)."""
    pop_path = _ensure_population_file(year)
    pop = pd.read_excel(pop_path)
    pop = pop.rename(
        columns={
            "Judet": "County",
            "An": "Year",
            "Populatie": "Population",
            "SIRUTA_UAT": "SIRUTA UAT",
        }
    )
    target_county = normalize_uat_name(zone_name() if county_name is None else county_name)

    pop = pop[pop["County"].apply(normalize_uat_name) == target_county].copy().reset_index(drop=True)
    pop["Population"] = pop["Population"].astype(float)
    pop["SIRUTA"] = pop["SIRUTA"].astype(str).str.strip()
    pop["UAT"] = pop["UAT"].apply(normalize_uat_name)
    return pop[["SIRUTA UAT", "Population", "SIRUTA", "UAT"]]


def uat_economic(year: int = 2025) -> gpd.GeoDataFrame:
    """Single-county UAT economic score GeoDataFrame (backward-compatible with run_all.ipynb)."""
    county_revenues = download_revenues(year)
    pop = tempo_pop(year)

    revenue_pop = county_revenues.merge(pop, on="UAT", how="right")
    revenue_pop = revenue_pop[["UAT", "SIRUTA", "Total Revenues", "Population"]]
    revenue_pop["Revenue per capita"] = (revenue_pop["Total Revenues"] / revenue_pop["Population"]).round(2)
    revenue_pop["Economy Percentile"] = revenue_pop["Revenue per capita"].rank(pct=True) * 100
    revenue_pop["score"] = revenue_pop["Economy Percentile"].apply(score_from_percentile)

    uat_path = PROJECT_ROOT / "data" / "uat.gpkg"
    uat = gpd.read_file(uat_path)
    uat = uat.loc[:, ["natCode", "geometry"]].rename(columns={"natCode": "SIRUTA"})
    uat["SIRUTA"] = uat["SIRUTA"].astype(str)
    gdf_uat_economic = uat.merge(revenue_pop, on="SIRUTA", how="right")
    out_gpkg = PROJECT_ROOT / "data" / "uat_economic.gpkg"
    gdf_uat_economic.to_file(out_gpkg, driver="GPKG")

    return gdf_uat_economic


def build_national_uat_economic(
    year: int = 2025,
    save_path: Path | None = None,
) -> tuple[gpd.GeoDataFrame, dict[str, int | float]]:
    """Compute national UAT economic scores for all 3,186 Romanian UATs (including Bucuresti).

    Uses SIRUTA join for population and county-scoped exact + fuzzy matching for Anexa24
    revenues, then ranks Revenue per capita nationally across all Romanian UATs.
    """
    uat_path = PROJECT_ROOT / "raw_data" / "UAT.gpkg"
    uat_gdf = gpd.read_file(uat_path).to_crs("EPSG:3844")
    uat_gdf["SIRUTA"] = uat_gdf["natCode"].astype(str).str.strip()
    uat_gdf = uat_gdf.sort_values(["county", "name", "SIRUTA"]).reset_index(drop=True)
    uat_gdf["uat_idx"] = np.arange(1, len(uat_gdf) + 1, dtype=np.int32)
    uat_gdf["name"] = uat_gdf["name"].apply(format_romanian_uat_name)
    uat_gdf["uat_type"] = uat_gdf["natLevName"].apply(canonical_uat_type_code)
    uat_gdf["county_norm"] = uat_gdf["county"].apply(normalize_uat_name)
    uat_gdf["uat_norm"] = uat_gdf["name"].apply(normalize_uat_name)
    uat_gdf["level"] = uat_gdf["natLevName"].apply(_extract_uat_level)

    # Load national population
    pop_path = _ensure_population_file(year)
    pop_df = pd.read_excel(pop_path)
    pop_df = pop_df.rename(
        columns={
            "Judet": "County",
            "An": "Year",
            "Populatie": "Population",
            "SIRUTA_UAT": "SIRUTA UAT",
        }
    )
    pop_df["SIRUTA"] = pop_df["SIRUTA"].astype(str).str.strip()
    pop_df["Population"] = pd.to_numeric(pop_df["Population"], errors="coerce")
    pop_df["county_norm"] = pop_df["County"].apply(normalize_uat_name)
    pop_df["uat_norm"] = pop_df["UAT"].apply(normalize_uat_name)

    buc_pop_rows = pop_df.loc[
        (pop_df["SIRUTA"] == "179132") | (pop_df["county_norm"] == "BUCURESTI"),
        "Population",
    ].dropna()
    bucuresti_total_pop = float(buc_pop_rows.iloc[0]) if not buc_pop_rows.empty else 1_716_961.0

    pop_by_siruta = pop_df.dropna(subset=["Population"]).set_index("SIRUTA")["Population"].to_dict()
    pop_by_county_name = (
        pop_df.dropna(subset=["Population"])
        .groupby(["county_norm", "uat_norm"])["Population"]
        .first()
        .to_dict()
    )

    # Parse national revenues
    rev_df, bucuresti_total_rev = parse_all_revenues(year)
    rev_by_county_level_name: dict[tuple[str, str, str], float] = {}
    rev_by_county_name: dict[tuple[str, str], float] = {}
    rev_by_county_folded: dict[tuple[str, str], float] = {}
    rev_names_by_county: dict[str, list[str]] = {}

    for row in rev_df.itertuples(index=False):
        c_norm, lvl, u_norm, rev_val = row.county_norm, row.level, row.uat_norm, float(row.total_revenues)
        rev_by_county_level_name[(c_norm, lvl, u_norm)] = rev_val
        rev_by_county_name[(c_norm, u_norm)] = rev_val
        rev_by_county_folded[(c_norm, _fold_romanian_vowels(u_norm))] = rev_val
        rev_names_by_county.setdefault(c_norm, []).append(u_norm)

    revenues_out = np.full(len(uat_gdf), np.nan, dtype=np.float64)
    pop_out = np.full(len(uat_gdf), np.nan, dtype=np.float64)
    matched_exact = 0
    matched_fuzzy = 0
    unmatched = 0

    buc_mask = uat_gdf["county_norm"] == "BUCURESTI"
    n_buc_sectors = max(1, int(buc_mask.sum()))

    for idx, row in enumerate(uat_gdf.itertuples(index=False)):
        c_norm = row.county_norm
        u_norm = row.uat_norm
        lvl = row.level
        siruta = row.SIRUTA

        if c_norm == "BUCURESTI":
            revenues_out[idx] = bucuresti_total_rev / n_buc_sectors
            pop_out[idx] = bucuresti_total_pop / n_buc_sectors
            matched_exact += 1
            continue

        # Population
        p_val = pop_by_siruta.get(siruta)
        if p_val is None:
            p_val = pop_by_county_name.get((c_norm, u_norm))
        if p_val is not None and p_val > 0:
            pop_out[idx] = float(p_val)

        # Revenue matching cascade
        r_val = rev_by_county_level_name.get((c_norm, lvl, u_norm))
        if r_val is None:
            r_val = rev_by_county_name.get((c_norm, u_norm))
        if r_val is None:
            r_val = rev_by_county_folded.get((c_norm, _fold_romanian_vowels(u_norm)))
        if r_val is not None:
            revenues_out[idx] = r_val
            matched_exact += 1
        else:
            candidates = rev_names_by_county.get(c_norm, [])
            close = difflib.get_close_matches(u_norm, candidates, n=1, cutoff=0.80)
            if close:
                revenues_out[idx] = rev_by_county_name[(c_norm, close[0])]
                matched_fuzzy += 1
            else:
                unmatched += 1

    uat_gdf["Total Revenues"] = np.round(revenues_out, 2)
    uat_gdf["Population"] = np.round(pop_out, 0)
    uat_gdf["Revenue per capita"] = np.where(
        (uat_gdf["Population"] > 0) & np.isfinite(uat_gdf["Total Revenues"]),
        uat_gdf["Total Revenues"] / uat_gdf["Population"],
        np.nan,
    )

    # Fill any missing values with county median (or national median as ultimate fallback)
    county_medians = uat_gdf.groupby("county_norm")["Revenue per capita"].transform("median")
    national_median = float(uat_gdf["Revenue per capita"].median())
    uat_gdf["Revenue per capita"] = (
        uat_gdf["Revenue per capita"].fillna(county_medians).fillna(national_median).round(2)
    )
    uat_gdf["Population"] = uat_gdf["Population"].fillna(
        uat_gdf.groupby("county_norm")["Population"].transform("median")
    ).fillna(1000.0)
    uat_gdf["Total Revenues"] = uat_gdf["Total Revenues"].fillna(
        (uat_gdf["Revenue per capita"] * uat_gdf["Population"]).round(2)
    )

    # National percentile ranking across all 3,186 Romanian UATs
    uat_gdf["Economy Percentile"] = (uat_gdf["Revenue per capita"].rank(pct=True) * 100.0).round(2)
    uat_gdf["score"] = uat_gdf["Economy Percentile"].apply(score_from_percentile).astype(np.int32)

    assert uat_gdf["score"].isna().sum() == 0, "UAT economic score contains NaN values."

    keep_cols = [
        "uat_idx",
        "SIRUTA",
        "name",
        "uat_type",
        "natLevName",
        "county",
        "countyMn",
        "region",
        "Population",
        "Total Revenues",
        "Revenue per capita",
        "Economy Percentile",
        "score",
        "geometry",
    ]
    result = uat_gdf[keep_cols].copy()

    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        result.to_file(save_path, driver="GPKG")

    stats = {
        "total_uats": len(result),
        "matched_exact": matched_exact,
        "matched_fuzzy": matched_fuzzy,
        "unmatched_fallback": unmatched,
        "unmatched_pct": round((unmatched / max(1, len(result))) * 100.0, 2),
    }
    return result, stats
