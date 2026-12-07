from pathlib import Path
from pyrosm import OSM
import geopandas as gpd

PROJECT_ROOT = Path(__file__).resolve().parent.parent

MAIN_ROADS = [
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
]


def osm_data():
    data_dir = PROJECT_ROOT / "data"
    buffer_path = data_dir / "county_boundary_buffer.gpkg"

    boundary = gpd.read_file(buffer_path).to_crs("EPSG:3844")

    boundary_wgs84 = boundary.to_crs("EPSG:4326")
    bbox_geom = boundary_wgs84.geometry.iloc[0]

    osm_path = PROJECT_ROOT / "raw_data" / "romania.osm.pbf"
    osm = OSM(str(osm_path), bounding_box=bbox_geom)

    roads = osm.get_data_by_custom_criteria(
        custom_filter={"highway": MAIN_ROADS},
        filter_type="keep",
        keep_nodes=False,
        keep_ways=True,
        keep_relations=False,
    )

    railways = osm.get_data_by_custom_criteria(
        custom_filter={"railway": ["rail"]},
        filter_type="keep",
        keep_nodes=False,
        keep_ways=True,
        keep_relations=False,
    )

    power_lines = osm.get_data_by_custom_criteria(
        custom_filter={"power": ["line"]},
        filter_type="keep",
        keep_nodes=False,
        keep_ways=True,
        keep_relations=False,
    )

    substations = osm.get_data_by_custom_criteria(
        custom_filter={"power": ["substation"]},
        filter_type="keep",
        keep_nodes=True,
        keep_ways=True,
        keep_relations=True,
    )

    settlements = osm.get_data_by_custom_criteria(
        custom_filter={
            "place": ["city", "town", "village", "hamlet"],
            "landuse": ["residential"],
        },
        filter_type="keep",
        keep_nodes=False,
        keep_ways=True,
        keep_relations=True,
    )

    rivers = osm.get_data_by_custom_criteria(
        custom_filter={
            "waterway": ["river", "canal"]
        },
        filter_type="keep",
        keep_nodes=False,
        keep_ways=True,
        keep_relations=False,
    )

    if roads is not None and not roads.empty:
        roads_3844 = gpd.clip(roads.to_crs("EPSG:3844"), boundary)
        roads_3844.to_file(data_dir / "roads.gpkg", driver="GPKG")

    if railways is not None and not railways.empty:
        railways_3844 = gpd.clip(railways.to_crs("EPSG:3844"), boundary)
        railways_3844.to_file(data_dir / "railways.gpkg", driver="GPKG")

    if power_lines is not None and not power_lines.empty:
        power_lines_3844 = gpd.clip(power_lines.to_crs("EPSG:3844"), boundary)
        power_lines_3844.to_file(data_dir / "power_lines.gpkg", driver="GPKG")

    if substations is not None and not substations.empty:
        substations_3844 = gpd.clip(substations.to_crs("EPSG:3844"), boundary)
        substations_3844.to_file(data_dir / "substations.gpkg", driver="GPKG")

    if settlements is not None and not settlements.empty:
        settlements_3844 = settlements.to_crs("EPSG:3844")
        settlements_poly = settlements_3844[settlements_3844.geometry.geom_type.isin(["Polygon", "MultiPolygon"])]
        if not settlements_poly.empty:
            settlements_clip = gpd.clip(settlements_poly, boundary)
            settlements_clip.to_file(data_dir / "settlements.gpkg", driver="GPKG")
        else:
            gpd.clip(settlements_3844, boundary).to_file(data_dir / "settlements.gpkg", driver="GPKG")

    if rivers is not None and not rivers.empty:
        rivers_3844 = gpd.clip(rivers.to_crs("EPSG:3844"), boundary)
        rivers_3844.to_file(data_dir / "rivers.gpkg", driver="GPKG")
