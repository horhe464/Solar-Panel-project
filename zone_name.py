from pathlib import Path
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parent
zone_path = PROJECT_ROOT / "data" / "county_boundary.gpkg"


def zone_name():
    table = gpd.read_file(zone_path)
    table_name = table.iloc[0, 2]
    return str(table_name)
