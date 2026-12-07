from __future__ import annotations

import pandas as pd

SUPPORTED_LANGS: dict[str, str] = {
    "ro": "RO · Română",
    "en": "EN · English",
}

THEME_LABELS: dict[str, dict[str, str]] = {
    "ro": {"light": "Luminos", "dark": "Întunecat"},
    "en": {"light": "Light", "dark": "Dark"},
}

CRITERIA_LABELS: dict[str, dict[str, str]] = {
    "ro": {
        "power_grid": "Rețea electrică",
        "roads": "Acces drumuri",
        "ghi": "Radiație solară (GHI)",
        "slope": "Pantă teren",
        "vegetation": "Vegetație valoroasă",
        "protected_areas": "Arii protejate",
        "land_use": "Utilizare teren (CLC)",
        "uat_economic": "Indicator economic UAT",
    },
    "en": {
        "power_grid": "Power Grid",
        "roads": "Road Access",
        "ghi": "Solar Irradiance (GHI)",
        "slope": "Terrain Slope",
        "vegetation": "Valuable Vegetation",
        "protected_areas": "Protected Areas",
        "land_use": "Land Use (CLC)",
        "uat_economic": "UAT Economic Index",
    },
}

UAT_TYPE_LABELS: dict[str, dict[str, str]] = {
    "ro": {
        "comuna": "Comună",
        "oras": "Oraș",
        "municipiu": "Municipiu",
        "municipiu_resedinta": "Municipiu reședință",
        "sector": "Sector",
    },
    "en": {
        "comuna": "Commune",
        "oras": "Town",
        "municipiu": "Municipality",
        "municipiu_resedinta": "County Seat",
        "sector": "Sector",
    },
}

TEXT: dict[str, dict[str, str]] = {
    "ro": {
        "page_title": "Solar PV România — Analiză MCDA & RAA",
        "eyebrow": "PLATFORMA NAȚIONALĂ MCDA · METODOLOGIE RENEWLAND",
        "app_title": "Solar PV România",
        "app_subtitle": "Pretabilitate Fotovoltaică și Zone de Accelerare Regenerabilă (RAA)",
        "missing_data": "Lipsesc datele precalculate din `data/precomputed/`.",
        "processing": "Se procesează...",
        # Sidebar
        "sec_display": "Afișare",
        "lang_label": "Limbă",
        "theme_label": "Temă",
        "sec_scope": "Scară spațială",
        "scope_label": "Grilă analiză",
        "scope_national": "Național (100m)",
        "scope_county": "Județ (30m)",
        "county_label": "Selectează județ",
        "sec_weights": "Ponderi MCDA",
        "weight_sum": "Sumă brută: {raw:.3f} · Normalizată: 100%",
        "apply_btn": "Aplică",
        "reset_btn": "Resetează AHP",
        # Tabs
        "tab_map": "Hartă",
        "tab_stats": "Statistici",
        "tab_method": "Metodologie",
        "tab_export": "Descărcare",
        # KPIs
        "kpi_area": "Suprafață analizată",
        "kpi_area_sub": "Teritoriu valid (fără nodata)",
        "kpi_raa": "Suprafață RAA (≥ 5)",
        "kpi_raa_sub": "{pct:.2f}% din teritoriul analizat",
        "kpi_mean": "Scor mediu pretabilitate",
        "kpi_mean_sub": "Scală WLC 1.0 – 10.0",
        "kpi_econ": "Potențial economic",
        "kpi_econ_sub": "Tehnic: {tech} (factor 10%)",
        # Map tab
        "map_layer_label": "Strat raster",
        "layer_wlc": "Scor pretabilitate (MCDA)",
        "layer_exclusion": "Mască excludere",
        "map_basemap_label": "Hartă fundal",
        "map_boundaries_label": "Limite administrative",
        "map_opacity_label": "Opacitate raster",
        "legend_title": "Legendă",
        "legend_low": "Scăzut (1)",
        "legend_high": "Ridicat (10)",
        "legend_excl_valid": "Eligibil",
        "legend_excl_blocked": "Exclus",
        "map_note_national": "Grilă națională 100 m · Limite județene",
        "map_note_county": "Grilă județeană 30 m · Limite UAT",
        # Stats tab
        "stats_classes_title": "Distribuție pe clase de pretabilitate",
        "stats_zone_title_nat": "Clasament județe",
        "stats_zone_title_cty": "Clasament UAT-uri",
        "stats_search": "Caută după nume",
        "stats_compare_ahp": "Comparație cu valorile AHP standard (30m)",
        "stats_chart_classes": "Suprafață pe clase [ha]",
        "stats_chart_top": "Top 15 după potențial economic [MW]",
        "no_results": "Niciun rezultat găsit.",
        # Methodology tab
        "method_title": "Metodologie MCDA & RAA",
        "method_weights_title": "Ponderi aplicate vs. AHP standard",
        # Export tab
        "export_title": "Descărcare date",
        "export_raster_title": "Date raster (GeoTIFF)",
        "export_tables_title": "Tabele statistice (CSV & JSON)",
        "export_vector_title": "Date vectoriale cu scoruri (GeoJSON / GeoPackage)",
        "dl_wlc_tif": "Scor MCDA (.tif)",
        "dl_layer_tif": "Strat activ (.tif)",
        "dl_excl_tif": "Mască excludere (.tif)",
        "dl_classes_csv": "Clase pretabilitate (.csv)",
        "dl_zones_csv": "Statistici zone (.csv)",
        "dl_weights_json": "Configurație ponderi (.json)",
        "dl_geojson": "Limite + scoruri (.geojson)",
        "dl_gpkg": "Limite + scoruri (.gpkg)",
    },
    "en": {
        "page_title": "Solar PV Romania — MCDA & RAA Analysis",
        "eyebrow": "NATIONAL MCDA SPATIAL PLATFORM · RENEWLAND METHODOLOGY",
        "app_title": "Solar PV Romania",
        "app_subtitle": "Photovoltaic Suitability and Renewable Acceleration Areas (RAA)",
        "missing_data": "Precomputed data missing in `data/precomputed/`.",
        "processing": "Processing...",
        # Sidebar
        "sec_display": "Display",
        "lang_label": "Language",
        "theme_label": "Theme",
        "sec_scope": "Spatial Scale",
        "scope_label": "Analysis Grid",
        "scope_national": "National (100m)",
        "scope_county": "County (30m)",
        "county_label": "Select County",
        "sec_weights": "MCDA Weights",
        "weight_sum": "Raw sum: {raw:.3f} · Normalized: 100%",
        "apply_btn": "Apply",
        "reset_btn": "Reset AHP",
        # Tabs
        "tab_map": "Map",
        "tab_stats": "Statistics",
        "tab_method": "Methodology",
        "tab_export": "Download",
        # KPIs
        "kpi_area": "Analyzed Area",
        "kpi_area_sub": "Valid territory (excl. nodata)",
        "kpi_raa": "RAA Area (≥ 5)",
        "kpi_raa_sub": "{pct:.2f}% of analyzed territory",
        "kpi_mean": "Mean Suitability",
        "kpi_mean_sub": "WLC Scale 1.0 – 10.0",
        "kpi_econ": "Economic Potential",
        "kpi_econ_sub": "Technical: {tech} (10% factor)",
        # Map tab
        "map_layer_label": "Raster Layer",
        "layer_wlc": "Suitability Score (MCDA)",
        "layer_exclusion": "Exclusion Mask",
        "map_basemap_label": "Basemap",
        "map_boundaries_label": "Admin Boundaries",
        "map_opacity_label": "Raster Opacity",
        "legend_title": "Legend",
        "legend_low": "Low (1)",
        "legend_high": "High (10)",
        "legend_excl_valid": "Eligible",
        "legend_excl_blocked": "Excluded",
        "map_note_national": "National 100 m grid · County boundaries",
        "map_note_county": "County 30 m grid · UAT boundaries",
        # Stats tab
        "stats_classes_title": "Suitability Class Distribution",
        "stats_zone_title_nat": "County Ranking",
        "stats_zone_title_cty": "UAT Ranking",
        "stats_search": "Search by name",
        "stats_compare_ahp": "Comparison with standard AHP baseline (30m)",
        "stats_chart_classes": "Area by class [ha]",
        "stats_chart_top": "Top 15 by economic potential [MW]",
        "no_results": "No matching records found.",
        # Methodology tab
        "method_title": "MCDA & RAA Methodology",
        "method_weights_title": "Active vs. Standard AHP Weights",
        # Export tab
        "export_title": "Download Data",
        "export_raster_title": "Raster Data (GeoTIFF)",
        "export_tables_title": "Statistical Tables (CSV & JSON)",
        "export_vector_title": "Vector Boundaries + Scores (GeoJSON / GeoPackage)",
        "dl_wlc_tif": "MCDA Score (.tif)",
        "dl_layer_tif": "Active Layer (.tif)",
        "dl_excl_tif": "Exclusion Mask (.tif)",
        "dl_classes_csv": "Suitability Classes (.csv)",
        "dl_zones_csv": "Zone Statistics (.csv)",
        "dl_weights_json": "Weights Config (.json)",
        "dl_geojson": "Boundaries + Scores (.geojson)",
        "dl_gpkg": "Boundaries + Scores (.gpkg)",
    },
}


def t(lang: str, key: str, **kwargs) -> str:
    lang_map = TEXT.get(lang, TEXT["ro"])
    val = lang_map.get(key, TEXT["ro"].get(key, key))
    return val.format(**kwargs) if kwargs else val


def translate_classes_df(df: pd.DataFrame, lang: str) -> pd.DataFrame:
    if df.empty or lang == "ro":
        return df
    rename_map = {
        "Clasă Pretabilitate": "Suitability Class",
        "Suprafață [ha]": "Area [ha]",
        "Pondere Teritoriu [%]": "Territory Share [%]",
        "Potențial Tehnic [MW]": "Technical Potential [MW]",
    }
    out = df.rename(columns=rename_map).copy()
    for col in list(out.columns):
        if col.startswith("Eligibil RAA"):
            out.rename(columns={col: col.replace("Eligibil RAA", "RAA Eligible")}, inplace=True)
        elif col.startswith("Potențial Economic"):
            out.rename(
                columns={col: col.replace("Potențial Economic", "Economic Potential")},
                inplace=True,
            )
    return out


def translate_zones_df(df: pd.DataFrame, lang: str) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    if "uat_type" in out.columns:
        out["uat_type"] = out["uat_type"].map(
            lambda v: UAT_TYPE_LABELS.get(lang, UAT_TYPE_LABELS["ro"]).get(str(v), str(v))
        )
    if lang == "ro":
        return out
    rename_map = {
        "name": "Name",
        "mnemonic": "Code",
        "region": "Region",
        "county": "County",
        "uat_type": "Type",
        "Suprafață Totală [ha]": "Total Area [ha]",
        "Exclus [%]": "Excluded [%]",
        "Suprafață RAA [ha]": "RAA Area [ha]",
        "Pondere RAA [%]": "RAA Share [%]",
        "Scor Mediu": "Mean Score",
        "Potențial Tehnic [MW]": "Technical Potential [MW]",
        "Potențial Economic [MW]": "Economic Potential [MW]",
    }
    return out.rename(columns={k: v for k, v in rename_map.items() if k in out.columns})


def get_methodology_markdown(lang: str) -> str:
    if lang == "en":
        return """
### Weighted Linear Combination (WLC)
Suitability $S \\in [1, 10]$ is calculated per pixel outside excluded areas:
$$S = \\sum_{i=1}^{8} w_i \\cdot s_i, \\quad \\sum_{i=1}^{8} w_i = 1$$

### Hard Exclusion Mask
Pixels are excluded (`NaN`) if they fall inside:
- Urban built-up areas, water bodies, wetlands, glaciers/bare rock (CLC)
- Strict nature reserves / protected core zones
- Excessive slope (> 15°) or incompatible land cover

### Renewable Acceleration Areas (RAA)
- **Threshold**: Pixels with $S \\ge 5.0$
- **Technical capacity**: $0.5\\text{ MW/ha}$
- **Economic factor**: $10\\%$ of technical capacity
"""
    return """
### Combinație Liniară Ponderată (WLC)
Pretabilitatea $S \\in [1, 10]$ este calculată pentru fiecare pixel eligibil:
$$S = \\sum_{i=1}^{8} w_i \\cdot s_i, \\quad \\sum_{i=1}^{8} w_i = 1$$

### Mască de Excludere Strictă
Pixelii sunt excluși (`NaN`) dacă se suprapun cu:
- Zone construite, corpuri de apă, zone umede (CLC)
- Arii naturale strict protejate
- Pantă excesivă (> 15°) sau utilizări incompatibile

### Zone de Accelerare Regenerabilă (RAA)
- **Prag eligibilitate**: Pixeli cu scor $S \\ge 5.0$
- **Densitate tehnică**: $0.5\\text{ MW/ha}$
- **Factor economic**: $10\\%$ din potențialul tehnic
"""
