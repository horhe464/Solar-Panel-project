from __future__ import annotations

import io
import numpy as np
import geopandas as gpd
import folium
from PIL import Image
from rasterio.crs import CRS
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds

BASEMAPS: dict[str, dict[str, dict[str, str]]] = {
    "ro": {
        "osm": {
            "label": "OpenStreetMap",
            "tiles": "OpenStreetMap",
            "attr": "© OpenStreetMap contributors",
        },
        "esri_sat": {
            "label": "Esri Satelit",
            "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            "attr": "Esri, Maxar, Earthstar Geographics",
        },
        "esri_light": {
            "label": "Esri Light Gray",
            "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
            "attr": "Esri, HERE, Garmin",
        },
        "esri_dark": {
            "label": "Esri Dark Gray",
            "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
            "attr": "Esri, HERE, Garmin",
        },
        "opentopo": {
            "label": "OpenTopoMap",
            "tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
            "attr": "© OpenTopoMap (CC-BY-SA)",
        },
    },
    "en": {
        "osm": {
            "label": "OpenStreetMap",
            "tiles": "OpenStreetMap",
            "attr": "© OpenStreetMap contributors",
        },
        "esri_sat": {
            "label": "Esri Satellite",
            "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
            "attr": "Esri, Maxar, Earthstar Geographics",
        },
        "esri_light": {
            "label": "Esri Light Gray",
            "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
            "attr": "Esri, HERE, Garmin",
        },
        "esri_dark": {
            "label": "Esri Dark Gray",
            "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
            "attr": "Esri, HERE, Garmin",
        },
        "opentopo": {
            "label": "OpenTopoMap",
            "tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
            "attr": "© OpenTopoMap (CC-BY-SA)",
        },
    },
}

# High-contrast Slope-style palette (1 -> 10): coral-red -> orange -> gold -> emerald -> neon green
_SLOPE_STOPS = np.array(
    [
        [239, 68, 68],    # 1.0: #EF4444
        [249, 115, 22],   # 3.5: #F97316
        [234, 179, 8],    # 5.5: #EAB308
        [34, 197, 94],    # 8.0: #22C55E
        [74, 222, 128],   # 10.0: #4ADE80
    ],
    dtype=np.float32,
)
_SLOPE_XP = np.array([1.0, 3.5, 5.5, 8.0, 10.0], dtype=np.float32)


def get_basemap_options(lang: str) -> dict[str, dict[str, str]]:
    return BASEMAPS.get(lang, BASEMAPS["ro"])


def _reproject_to_webmercator_display(
    arr: np.ndarray,
    src_transform: Affine,
    src_crs: CRS,
    src_bounds: tuple[float, float, float, float],
    nodata_val: float,
    resampling: Resampling,
    max_dim: int = 2000,
) -> tuple[np.ndarray, Affine, list[list[float]]]:
    """Reproject raster to EPSG:3857 (Web Mercator) so Leaflet ImageOverlay aligns without lat bowing."""
    dst_crs = CRS.from_epsg(3857)
    h, w = arr.shape
    scale = min(1.0, max_dim / max(h, w))
    dst_transform, dst_w, dst_h = calculate_default_transform(
        src_crs,
        dst_crs,
        w,
        h,
        *src_bounds,
        dst_width=max(1, int(w * scale)),
        dst_height=max(1, int(h * scale)),
    )
    dst_arr = np.full((dst_h, dst_w), nodata_val, dtype=np.float32)
    reproject(
        source=arr.astype(np.float32, copy=False),
        destination=dst_arr,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=nodata_val,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        dst_nodata=nodata_val,
        resampling=resampling,
    )
    left = dst_transform.c
    top = dst_transform.f
    right = left + dst_w * dst_transform.a
    bottom = top + dst_h * dst_transform.e
    west, south, east, north = transform_bounds(dst_crs, CRS.from_epsg(4326), left, bottom, right, top)
    bounds_latlon = [[south, west], [north, east]]
    return dst_arr, dst_transform, bounds_latlon


def render_raster_overlay_png(
    arr: np.ndarray,
    src_transform: Affine,
    src_crs: CRS,
    src_bounds: tuple[float, float, float, float],
    is_exclusion: bool = False,
    clip_geometries=None,
) -> tuple[bytes, list[list[float]]]:
    """Render a 2D array (float32 WLC/criterion or uint8 exclusion) to PNG bytes + WGS84 bounds."""
    clip_3857 = clip_geometries.to_crs(3857) if clip_geometries is not None else None

    if is_exclusion:
        src_f32 = arr.astype(np.float32)
        dst_arr, dst_transform, bounds_latlon = _reproject_to_webmercator_display(
            src_f32,
            src_transform,
            src_crs,
            src_bounds,
            nodata_val=255.0,
            resampling=Resampling.nearest,
        )
        inside_clip = (
            geometry_mask(
                clip_3857,
                out_shape=dst_arr.shape,
                transform=dst_transform,
                invert=True,
                all_touched=False,
            )
            if clip_3857 is not None
            else np.ones(dst_arr.shape, dtype=bool)
        )
        rgba = np.zeros((dst_arr.shape[0], dst_arr.shape[1], 4), dtype=np.uint8)
        eligible = inside_clip & (dst_arr == 0)
        excluded = inside_clip & (dst_arr == 1)
        rgba[eligible] = [34, 197, 94, 150]   # Green eligible
        rgba[excluded] = [220, 38, 38, 175]   # Red excluded
    else:
        src_f32 = np.where(arr > 0, arr, np.nan).astype(np.float32) if arr.dtype == np.uint8 else arr
        dst_arr, dst_transform, bounds_latlon = _reproject_to_webmercator_display(
            src_f32,
            src_transform,
            src_crs,
            src_bounds,
            nodata_val=np.nan,
            resampling=Resampling.nearest,
        )
        inside_clip = (
            geometry_mask(
                clip_3857,
                out_shape=dst_arr.shape,
                transform=dst_transform,
                invert=True,
                all_touched=False,
            )
            if clip_3857 is not None
            else np.ones(dst_arr.shape, dtype=bool)
        )
        valid = inside_clip & np.isfinite(dst_arr)
        rgba = np.zeros((dst_arr.shape[0], dst_arr.shape[1], 4), dtype=np.uint8)
        if np.any(valid):
            vals = np.clip(dst_arr[valid], 1.0, 10.0)
            r = np.interp(vals, _SLOPE_XP, _SLOPE_STOPS[:, 0]).astype(np.uint8)
            g = np.interp(vals, _SLOPE_XP, _SLOPE_STOPS[:, 1]).astype(np.uint8)
            b = np.interp(vals, _SLOPE_XP, _SLOPE_STOPS[:, 2]).astype(np.uint8)
            rgba[valid, 0] = r
            rgba[valid, 1] = g
            rgba[valid, 2] = b
            rgba[valid, 3] = 225

    img = Image.fromarray(rgba, mode="RGBA")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), bounds_latlon


def build_folium_map(
    png_bytes: bytes,
    bounds_latlon: list[list[float]],
    basemap_cfg: dict[str, str],
    opacity: float = 0.82,
    boundaries_gdf: gpd.GeoDataFrame | None = None,
    tooltip_fields: list[str] | None = None,
    tooltip_aliases: list[str] | None = None,
    theme: str = "light",
) -> folium.Map:
    center_lat = (bounds_latlon[0][0] + bounds_latlon[1][0]) / 2.0
    center_lon = (bounds_latlon[0][1] + bounds_latlon[1][1]) / 2.0

    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=7,
        tiles=None,
        control_scale=True,
    )

    if basemap_cfg["tiles"] == "OpenStreetMap":
        folium.TileLayer("OpenStreetMap", name=basemap_cfg["label"]).add_to(m)
    else:
        folium.TileLayer(
            tiles=basemap_cfg["tiles"],
            attr=basemap_cfg["attr"],
            name=basemap_cfg["label"],
        ).add_to(m)

    import base64

    b64 = base64.b64encode(png_bytes).decode("ascii")
    folium.raster_layers.ImageOverlay(
        image=f"data:image/png;base64,{b64}",
        bounds=bounds_latlon,
        opacity=opacity,
        interactive=False,
        zindex=2,
    ).add_to(m)

    if boundaries_gdf is not None and not boundaries_gdf.empty:
        line_color = "#DCFCE7" if theme == "dark" else "#0F1F16"
        tooltip_obj = None
        if tooltip_fields and tooltip_aliases:
            tooltip_obj = folium.GeoJsonTooltip(
                fields=tooltip_fields,
                aliases=tooltip_aliases,
                localize=True,
                sticky=False,
                style=(
                    "border-radius: 0px; border: 1px solid #15803D; "
                    "font-family: 'IBM Plex Sans', sans-serif; font-size: 12px;"
                ),
            )
        folium.GeoJson(
            boundaries_gdf.__geo_interface__,
            style_function=lambda _: {
                "fillColor": "transparent",
                "color": line_color,
                "weight": 1.0,
                "fillOpacity": 0.0,
            },
            highlight_function=lambda _: {
                "fillColor": "#22C55E",
                "color": "#15803D",
                "weight": 2.2,
                "fillOpacity": 0.15,
            },
            tooltip=tooltip_obj,
        ).add_to(m)

    m.fit_bounds(bounds_latlon)
    return m
