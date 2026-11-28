import rasterio
import json
import osmnx as ox
from rasterio.warp import transform_bounds

RASTER_PATH = "data/ortho_blessem_20210718_mask_v.01.24.tif"

# 1. Read the geographic boundaries of our flood raster
with rasterio.open(RASTER_PATH) as src:
    bounds = src.bounds
    raster_crs = src.crs

    # Convert raster boundaries to latitude/longitude
    west, south, east, north = transform_bounds(
        raster_crs, "EPSG:4326", bounds.left, bounds.bottom, bounds.right, bounds.top
    )

# 2. Download drivable road network from OpenStreetMap
G = ox.graph_from_bbox(
    bbox=(west, south, east, north), network_type="drive", simplify=True
)

# 3. Convert road network into GeoDataFrames
nodes, edges = ox.graph_to_gdfs(G)

# 4. Save the roads in the raster's coordinate system
edges = edges.to_crs(raster_crs)

# Save roads as GeoJSON without pyogrio
geojson_data = edges.to_json()

with open("outputs/roads.geojson", "w", encoding="utf-8") as file:
    file.write(geojson_data)

print("Road download completed!")
print(f"Number of road segments: {len(edges)}")
print("Saved to outputs/roads.geojson")
