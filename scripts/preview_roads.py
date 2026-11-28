import json
import rasterio
import matplotlib.pyplot as plt
from shapely.geometry import shape
from matplotlib.collections import LineCollection

RASTER_PATH = "data/ortho_blessem_20210718_mask_v.01.24.tif"
ROADS_PATH = "outputs/roads.geojson"

# 1. Open flood mask
with rasterio.open(RASTER_PATH) as src:
    mask = src.read(
        1, out_shape=(1000, 1000), resampling=rasterio.enums.Resampling.nearest
    )

    transform = src.transform
    scale_x = src.width / 1000
    scale_y = src.height / 1000

# 2. Load road geometries
with open(ROADS_PATH, encoding="utf-8") as file:
    roads_data = json.load(file)

# 3. Convert road coordinates to raster pixel positions
road_lines = []

for feature in roads_data["features"]:
    geometry = shape(feature["geometry"])

    if geometry.geom_type == "LineString":
        lines = [geometry]
    elif geometry.geom_type == "MultiLineString":
        lines = list(geometry.geoms)
    else:
        continue

    for line in lines:
        pixels = []

        for x, y in line.coords:
            col, row = (~transform) * (x, y)

            pixels.append((col / scale_x, row / scale_y))

        road_lines.append(pixels)

# 4. Visualize flood mask and roads together
fig, ax = plt.subplots(figsize=(12, 12))

ax.imshow(mask, cmap="Blues", vmin=0, vmax=1)

road_collection = LineCollection(road_lines, colors="red", linewidths=0.5)

ax.add_collection(road_collection)

ax.set_title("Flood Mask + Road Network")
ax.set_xlabel("Pixel column")
ax.set_ylabel("Pixel row")

plt.savefig("outputs/flood_roads_preview.png", dpi=150, bbox_inches="tight")

plt.show()

print(f"Road segments displayed: {len(road_lines)}")
print("Saved: outputs/flood_roads_preview.png")
