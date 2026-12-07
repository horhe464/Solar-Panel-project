from pathlib import Path
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def limit(county_name: str, buffer_m: float = 10000):
    path = PROJECT_ROOT / "raw_data" / "counties.gpkg"
    uat_path = PROJECT_ROOT / "raw_data" / "UAT.gpkg"
    data_dir = PROJECT_ROOT / "data"
    data_dir.mkdir(exist_ok=True)

    counties_gdf = gpd.read_file(path)
    county = counties_gdf.loc[counties_gdf["name"] == county_name].to_crs("EPSG:3844")

    if county.empty:
        raise ValueError(f"County '{county_name}' was not found in {path}.")

    county.to_file(data_dir / "county_boundary.gpkg", driver="GPKG")

    county_buffer = county.copy()
    county_buffer["geometry"] = county.geometry.buffer(buffer_m)
    county_buffer.to_file(data_dir / "county_boundary_buffer.gpkg", driver="GPKG")

    if uat_path.exists():
        uat_gdf = gpd.read_file(uat_path)
        county_uat = uat_gdf.loc[uat_gdf["county"].str.casefold() == county_name.casefold()].to_crs("EPSG:3844")
        if not county_uat.empty:
            county_uat.to_file(data_dir / "uat.gpkg", driver="GPKG")

    return county
