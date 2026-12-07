from __future__ import annotations

import json
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from streamlit_folium import st_folium

from scoring import (
    BOUNDARIES_DIR,
    CRITERIA_KEYS,
    PRECOMPUTED_DIR,
    SOLAR_AHP_WEIGHTS,
    PrecomputedBundle,
    compute_wlc_fast,
    export_geotiff_bytes,
    list_available_counties,
    load_bundle,
    summarize_by_zone_fast,
    summarize_classes_fast,
)
from visualization.i18n import (
    CRITERIA_LABELS,
    get_methodology_markdown,
    t,
    translate_classes_df,
    translate_zones_df,
)
from visualization.map_utils import (
    build_folium_map,
    get_basemap_options,
    render_raster_overlay_png,
)
from visualization.theme import (
    PALETTE,
    get_theme_css,
    render_header_html,
    render_kpi_grid_html,
    render_processing_html,
)

st.set_page_config(
    page_title="Solar PV România — MCDA & RAA",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(show_spinner=False)
def load_boundaries() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    counties = gpd.read_file(BOUNDARIES_DIR / "counties_wgs84.gpkg")
    uats = gpd.read_file(BOUNDARIES_DIR / "uat_wgs84.gpkg")
    return counties, uats


@st.cache_data(max_entries=1, show_spinner=False)
def load_cached_bundle(scope: str) -> PrecomputedBundle:
    return load_bundle(scope)


@st.cache_data(max_entries=1, show_spinner=False)
def load_baseline_30m() -> pd.DataFrame | None:
    path = PRECOMPUTED_DIR / "baseline_30m_county_summary.csv"
    return pd.read_csv(path) if path.exists() else None


def _init_state() -> None:
    defaults = {
        "app_lang": "ro",
        "app_scope": "national",
        "selected_county": "BH",
        "active_weights": dict(SOLAR_AHP_WEIGHTS),
        "draft_weights": dict(SOLAR_AHP_WEIGHTS),
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _reset_weights() -> None:
    st.session_state["active_weights"] = dict(SOLAR_AHP_WEIGHTS)
    st.session_state["draft_weights"] = dict(SOLAR_AHP_WEIGHTS)
    for k, v in SOLAR_AHP_WEIGHTS.items():
        skey = f"w_slider_{k}"
        if skey in st.session_state:
            st.session_state[skey] = float(v)


def _normalize(weights: dict[str, float]) -> dict[str, float]:
    total = sum(weights.values())
    if total <= 0.0:
        return dict(SOLAR_AHP_WEIGHTS)
    return {k: v / total for k, v in weights.items()}


def _fmt_power(mw: float) -> str:
    if mw >= 1000.0:
        return f"{mw / 1000.0:,.2f} GW"
    return f"{mw:,.1f} MW"


def _style_plotly(fig, height: int = 380):
    p = PALETTE
    fig.update_layout(
        template="plotly_dark",
        height=height,
        margin=dict(l=12, r=12, t=42, b=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="IBM Plex Sans, Segoe UI, sans-serif", color=p.text, size=12),
        xaxis=dict(gridcolor=p.border, zerolinecolor=p.border),
        yaxis=dict(gridcolor=p.border, zerolinecolor=p.border),
    )
    return fig


def _export_vector_bytes(gdf: gpd.GeoDataFrame, driver: str) -> bytes:
    if driver == "GeoJSON":
        return gdf.to_json().encode("utf-8")
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "export.gpkg"
        gdf.to_file(out_path, driver="GPKG")
        return out_path.read_bytes()


def main() -> None:
    _init_state()

    available_counties = list_available_counties()
    if not available_counties and not (PRECOMPUTED_DIR / "national_100m" / "exclusion_mask.tif").exists():
        st.error(t(st.session_state["app_lang"], "missing_data"))
        return

    counties_gdf, uats_gdf = load_boundaries()

    # --- SIDEBAR ---
    with st.sidebar:
        lang = st.session_state["app_lang"]

        st.markdown(f"**{t(lang, 'sec_scope')}**")
        scope = st.radio(
            t(lang, "scope_label"),
            options=["national", "county"],
            format_func=lambda x: t(lang, "scope_national") if x == "national" else t(lang, "scope_county"),
            index=0 if st.session_state["app_scope"] == "national" else 1,
            horizontal=True,
            key="radio_scope",
        )
        st.session_state["app_scope"] = scope

        county_lookup = {
            row["mnemonic"]: f"{row['mnemonic']} — {row['name']}"
            for _, row in counties_gdf.sort_values("name").iterrows()
            if row["mnemonic"] in available_counties
        }
        county_keys = list(county_lookup.keys())
        if scope == "county" and county_keys:
            cur_mn = st.session_state["selected_county"]
            idx = county_keys.index(cur_mn) if cur_mn in county_keys else 0
            selected_mn = st.selectbox(
                t(lang, "county_label"),
                options=county_keys,
                format_func=lambda k: county_lookup[k],
                index=idx,
                key="sel_county",
            )
            st.session_state["selected_county"] = selected_mn
        else:
            selected_mn = st.session_state["selected_county"]

        st.divider()
        st.markdown(f"**{t(lang, 'sec_weights')}**")

        with st.form("weights_form"):
            draft: dict[str, float] = {}
            for key in CRITERIA_KEYS:
                label = CRITERIA_LABELS[lang][key]
                cur_val = float(st.session_state["active_weights"].get(key, SOLAR_AHP_WEIGHTS[key]))
                draft[key] = st.slider(
                    label,
                    min_value=0.0,
                    max_value=0.50,
                    value=cur_val,
                    step=0.005,
                    format="%.3f",
                    key=f"w_slider_{key}",
                )
            raw_sum = sum(draft.values())
            st.markdown(
                f'<div class="sp-weight-sum">{t(lang, "weight_sum", raw=raw_sum)}</div>',
                unsafe_allow_html=True,
            )
            b_apply, b_reset = st.columns(2)
            with b_apply:
                submitted = st.form_submit_button(t(lang, "apply_btn"), use_container_width=True)
            with b_reset:
                reset_clicked = st.form_submit_button(
                    t(lang, "reset_btn"), type="secondary", use_container_width=True
                )

            if submitted:
                st.session_state["active_weights"] = dict(draft)
            elif reset_clicked:
                _reset_weights()
                st.rerun()

    # Inject Dark Green Theme CSS
    lang = st.session_state["app_lang"]
    st.markdown(get_theme_css(), unsafe_allow_html=True)

    active_scope = "national" if st.session_state["app_scope"] == "national" else st.session_state["selected_county"]
    scope_badge = (
        t(lang, "scope_national")
        if active_scope == "national"
        else f"{county_lookup.get(active_scope, active_scope)} · 30m"
    )

    h_col, lang_col = st.columns([11, 1.1])
    with h_col:
        st.markdown(
            render_header_html(
                eyebrow=t(lang, "eyebrow"),
                title=t(lang, "app_title"),
                subtitle=t(lang, "app_subtitle"),
                scope_badge=scope_badge,
            ),
            unsafe_allow_html=True,
        )
    with lang_col:
        next_lang = "en" if lang == "ro" else "ro"
        btn_label = "RO | EN"
        if st.button(btn_label, key="btn_lang_toggle", type="secondary", use_container_width=True):
            st.session_state["app_lang"] = next_lang
            st.rerun()

    # Processing animation banner while computing
    proc_slot = st.empty()
    proc_slot.markdown(render_processing_html(t(lang, "processing")), unsafe_allow_html=True)

    bundle = load_cached_bundle(active_scope)
    norm_weights = _normalize(st.session_state["active_weights"])
    wlc = compute_wlc_fast(bundle, weights=norm_weights)
    classes_df = summarize_classes_fast(
        wlc,
        inside_pixel_count=bundle.inside_pixel_count,
        pixel_ha=bundle.pixel_ha,
    )

    if active_scope == "national":
        zone_meta = counties_gdf[["county_idx", "name", "mnemonic", "region"]].copy()
        zones_df = summarize_by_zone_fast(
            wlc,
            bundle.exclusion_u8,
            bundle.county_id,
            zone_meta,
            id_col="county_idx",
            pixel_ha=bundle.pixel_ha,
        )
        zone_gdf = counties_gdf.merge(
            zones_df.drop(columns=["name", "mnemonic", "region"], errors="ignore"),
            on="county_idx",
            how="left",
        )
    else:
        sub_uats = uats_gdf[uats_gdf["countyMn"] == active_scope].copy()
        zone_meta = sub_uats[["uat_idx", "name", "uat_type", "county"]].copy()
        zones_df = summarize_by_zone_fast(
            wlc,
            bundle.exclusion_u8,
            bundle.uat_id,
            zone_meta,
            id_col="uat_idx",
            pixel_ha=bundle.pixel_ha,
        )
        zone_gdf = sub_uats.merge(
            zones_df.drop(columns=["name", "uat_type", "county"], errors="ignore"),
            on="uat_idx",
            how="left",
        )

    proc_slot.empty()

    # Summary KPIs
    total_area_ha = bundle.inside_pixel_count * bundle.pixel_ha
    valid_mask = np.isfinite(wlc)
    raa_mask = valid_mask & (wlc >= 5.0)
    raa_ha = float(np.count_nonzero(raa_mask)) * bundle.pixel_ha
    raa_pct = (raa_ha / total_area_ha * 100.0) if total_area_ha > 0 else 0.0
    mean_score = float(np.mean(wlc[valid_mask])) if np.any(valid_mask) else 0.0
    tech_mw = raa_ha * 0.5
    econ_mw = tech_mw * 0.10

    st.markdown(
        render_kpi_grid_html(
            [
                (t(lang, "kpi_area"), f"{total_area_ha:,.0f} ha", t(lang, "kpi_area_sub")),
                (t(lang, "kpi_raa"), f"{raa_ha:,.0f} ha", t(lang, "kpi_raa_sub", pct=raa_pct)),
                (t(lang, "kpi_mean"), f"{mean_score:.2f}", t(lang, "kpi_mean_sub")),
                (t(lang, "kpi_econ"), _fmt_power(econ_mw), t(lang, "kpi_econ_sub", tech=_fmt_power(tech_mw))),
            ]
        ),
        unsafe_allow_html=True,
    )

    tab_map, tab_stats, tab_method, tab_export = st.tabs(
        [t(lang, "tab_map"), t(lang, "tab_stats"), t(lang, "tab_method"), t(lang, "tab_export")]
    )

    # --- TAB 1: MAP ---
    with tab_map:
        layer_options = ["wlc", "exclusion", *CRITERIA_KEYS]
        basemap_opts = get_basemap_options(lang)

        mc1, mc2, mc3, mc4 = st.columns([2, 2, 1.3, 1.5])
        with mc1:
            selected_layer = st.selectbox(
                t(lang, "map_layer_label"),
                options=layer_options,
                format_func=lambda k: (
                    t(lang, "layer_wlc")
                    if k == "wlc"
                    else t(lang, "layer_exclusion")
                    if k == "exclusion"
                    else CRITERIA_LABELS[lang][k]
                ),
                key="map_layer_sel",
            )
        with mc2:
            bm_keys = list(basemap_opts.keys())
            selected_bm = st.selectbox(
                t(lang, "map_basemap_label"),
                options=bm_keys,
                format_func=lambda k: basemap_opts[k]["label"],
                index=bm_keys.index("esri_dark") if "esri_dark" in bm_keys else 0,
                key="map_bm_sel",
            )
        with mc3:
            show_bounds = st.checkbox(t(lang, "map_boundaries_label"), value=True, key="map_show_bounds")
        with mc4:
            opacity = st.slider(t(lang, "map_opacity_label"), 0.2, 1.0, 0.82, 0.05, key="map_opacity")

        if selected_layer == "wlc":
            arr_to_render = wlc
            is_excl = False
        elif selected_layer == "exclusion":
            arr_to_render = bundle.exclusion_u8
            is_excl = True
        else:
            arr_to_render = bundle.scores_u8[selected_layer]
            is_excl = False

        png_bytes, bounds_latlon = render_raster_overlay_png(
            arr_to_render,
            bundle.transform,
            bundle.crs,
            bundle.bounds_3844,
            is_exclusion=is_excl,
            clip_geometries=zone_gdf.geometry,
        )

        if show_bounds:
            if active_scope == "national":
                tt_fields = ["name", "Scor Mediu", "Suprafață RAA [ha]", "Potențial Economic [MW]"]
                tt_aliases = (
                    ["Județ:", "Scor mediu:", "RAA [ha]:", "Potențial econ. [MW]:"]
                    if lang == "ro"
                    else ["County:", "Mean score:", "RAA [ha]:", "Econ. potential [MW]:"]
                )
            else:
                tt_fields = ["name", "Scor Mediu", "Suprafață RAA [ha]", "Potențial Economic [MW]"]
                tt_aliases = (
                    ["UAT:", "Scor mediu:", "RAA [ha]:", "Potențial econ. [MW]:"]
                    if lang == "ro"
                    else ["UAT:", "Mean score:", "RAA [ha]:", "Econ. potential [MW]:"]
                )
            overlay_gdf = zone_gdf
        else:
            overlay_gdf = None
            tt_fields = None
            tt_aliases = None

        fmap = build_folium_map(
            png_bytes=png_bytes,
            bounds_latlon=bounds_latlon,
            basemap_cfg=basemap_opts[selected_bm],
            opacity=opacity,
            boundaries_gdf=overlay_gdf,
            tooltip_fields=tt_fields,
            tooltip_aliases=tt_aliases,
            theme="dark",
        )
        st_folium(fmap, use_container_width=True, height=540, returned_objects=[])

        scope_note = t(lang, "map_note_national") if active_scope == "national" else t(lang, "map_note_county")
        if is_excl:
            legend_html = (
                f'<div class="sp-legend">'
                f'<strong>{t(lang, "legend_title")}:</strong>'
                f'<span><span style="display:inline-block;width:14px;height:14px;background:#22C55E;vertical-align:middle;margin-right:5px;"></span>{t(lang, "legend_excl_valid")}</span>'
                f'<span><span style="display:inline-block;width:14px;height:14px;background:#DC2626;vertical-align:middle;margin-right:5px;"></span>{t(lang, "legend_excl_blocked")}</span>'
                f'<span style="margin-left:auto;opacity:0.8;">{scope_note}</span>'
                f"</div>"
            )
        else:
            legend_html = (
                f'<div class="sp-legend">'
                f'<strong>{t(lang, "legend_title")}:</strong>'
                f'<span>{t(lang, "legend_low")}</span>'
                f'<span class="sp-legend-bar" style="background:linear-gradient(90deg,#EF4444,#F97316,#EAB308,#22C55E,#4ADE80);"></span>'
                f'<span>{t(lang, "legend_high")}</span>'
                f'<span style="margin-left:auto;opacity:0.8;">{scope_note}</span>'
                f"</div>"
            )
        st.markdown(legend_html, unsafe_allow_html=True)

    # --- TAB 2: STATISTICS ---
    with tab_stats:
        p = PALETTE
        st.subheader(t(lang, "stats_classes_title"))
        classes_disp = translate_classes_df(classes_df, lang)
        st.dataframe(classes_disp, use_container_width=True, hide_index=True)

        cls_plot_df = classes_df[~classes_df["Clasă Pretabilitate"].str.startswith("TOTAL")].copy()
        if not cls_plot_df.empty:
            fig_cls = px.bar(
                cls_plot_df,
                x="Clasă Pretabilitate",
                y="Suprafață [ha]",
                title=t(lang, "stats_chart_classes"),
                color_discrete_sequence=[p.primary],
            )
            fig_cls.update_traces(marker_line_width=0)
            st.plotly_chart(_style_plotly(fig_cls, 340), use_container_width=True)

        st.divider()
        zone_title = t(lang, "stats_zone_title_nat") if active_scope == "national" else t(lang, "stats_zone_title_cty")
        st.subheader(zone_title)

        search_q = st.text_input(t(lang, "stats_search"), value="", key="zone_search")
        filtered_zones = zones_df
        if search_q.strip():
            filtered_zones = zones_df[zones_df["name"].str.contains(search_q.strip(), case=False, na=False)]

        if filtered_zones.empty:
            st.info(t(lang, "no_results"))
        else:
            zones_disp = translate_zones_df(filtered_zones, lang)
            st.dataframe(zones_disp, use_container_width=True, hide_index=True)

            top15 = filtered_zones.head(15).iloc[::-1]
            fig_top = px.bar(
                top15,
                x="Potențial Economic [MW]",
                y="name",
                orientation="h",
                title=t(lang, "stats_chart_top"),
                color_discrete_sequence=[p.primary],
            )
            fig_top.update_layout(yaxis_title=None)
            st.plotly_chart(_style_plotly(fig_top, 420), use_container_width=True)

        if active_scope == "national":
            baseline_df = load_baseline_30m()
            if baseline_df is not None:
                with st.expander(t(lang, "stats_compare_ahp")):
                    merged_cmp = zones_df[["mnemonic", "name", "Scor Mediu", "Potențial Economic [MW]"]].merge(
                        baseline_df[["mnemonic", "mean_score_30m", "econ_mw_30m"]],
                        on="mnemonic",
                        how="left",
                    )
                    st.dataframe(merged_cmp, use_container_width=True, hide_index=True)

    # --- TAB 3: METHODOLOGY ---
    with tab_method:
        st.subheader(t(lang, "method_title"))
        st.markdown(get_methodology_markdown(lang))

        st.subheader(t(lang, "method_weights_title"))
        w_rows = [
            {
                "Criteriu" if lang == "ro" else "Criterion": CRITERIA_LABELS[lang][k],
                "AHP Standard [%]": round(SOLAR_AHP_WEIGHTS[k] * 100, 2),
                "Activ [%]" if lang == "ro" else "Active [%]": round(norm_weights[k] * 100, 2),
            }
            for k in CRITERIA_KEYS
        ]
        st.dataframe(pd.DataFrame(w_rows), use_container_width=True, hide_index=True)

    # --- TAB 4: DOWNLOAD ---
    with tab_export:
        st.subheader(t(lang, "export_title"))
        tag = "romania_100m" if active_scope == "national" else f"{active_scope}_30m"

        st.markdown(f"**{t(lang, 'export_raster_title')}**")
        r1, r2 = st.columns(2)
        with r1:
            wlc_tif = export_geotiff_bytes(wlc, bundle.transform, bundle.crs, nodata=np.nan)
            st.download_button(
                t(lang, "dl_wlc_tif"),
                data=wlc_tif,
                file_name=f"solar_mcda_{tag}.tif",
                mime="image/tiff",
                use_container_width=True,
            )
        with r2:
            excl_tif = export_geotiff_bytes(
                bundle.exclusion_u8.astype(np.float32),
                bundle.transform,
                bundle.crs,
                nodata=255.0,
            )
            st.download_button(
                t(lang, "dl_excl_tif"),
                data=excl_tif,
                file_name=f"solar_exclusion_{tag}.tif",
                mime="image/tiff",
                use_container_width=True,
            )

        st.markdown(f"**{t(lang, 'export_tables_title')}**")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.download_button(
                t(lang, "dl_classes_csv"),
                data=translate_classes_df(classes_df, lang).to_csv(index=False).encode("utf-8-sig"),
                file_name=f"solar_classes_{tag}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with c2:
            st.download_button(
                t(lang, "dl_zones_csv"),
                data=translate_zones_df(zones_df, lang).to_csv(index=False).encode("utf-8-sig"),
                file_name=f"solar_zones_{tag}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with c3:
            weights_json = json.dumps(
                {"scope": active_scope, "normalized_weights": norm_weights},
                indent=2,
                ensure_ascii=False,
            ).encode("utf-8")
            st.download_button(
                t(lang, "dl_weights_json"),
                data=weights_json,
                file_name=f"solar_weights_{tag}.json",
                mime="application/json",
                use_container_width=True,
            )

        st.markdown(f"**{t(lang, 'export_vector_title')}**")
        v1, v2 = st.columns(2)
        with v1:
            geojson_bytes = _export_vector_bytes(zone_gdf, "GeoJSON")
            st.download_button(
                t(lang, "dl_geojson"),
                data=geojson_bytes,
                file_name=f"solar_boundaries_{tag}.geojson",
                mime="application/geo+json",
                use_container_width=True,
            )
        with v2:
            gpkg_bytes = _export_vector_bytes(zone_gdf, "GPKG")
            st.download_button(
                t(lang, "dl_gpkg"),
                data=gpkg_bytes,
                file_name=f"solar_boundaries_{tag}.gpkg",
                mime="application/geopackage+sqlite3",
                use_container_width=True,
            )


if __name__ == "__main__":
    main()
