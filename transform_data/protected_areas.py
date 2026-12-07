from pathlib import Path
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def protected_areas():
    data_dir = PROJECT_ROOT / "data"
    buffer_path = data_dir / "county_boundary_buffer.gpkg"

    boundary = gpd.read_file(buffer_path).to_crs("EPSG:3844")
    protected_path = PROJECT_ROOT / "raw_data" / "protected_areas_boundaries" / "protected_areas_epsg_3844.shp"

    protected_gdf = gpd.read_file(protected_path).to_crs("EPSG:3844")
    protected_clip = gpd.clip(protected_gdf, boundary)

    if not protected_clip.empty:
        protected_dissolved = protected_clip.dissolve()
        protected_dissolved.to_file(data_dir / "protected_areas.gpkg", driver="GPKG")
        return protected_dissolved

    protected_clip.to_file(data_dir / "protected_areas.gpkg", driver="GPKG")
    return protected_clip
