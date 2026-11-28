import json
import matplotlib.pyplot as plt
import rasterio
from shapely.geometry import shape

RASTER_PATH = "data/ortho_blessem_20210718_mask_v.01.24.tif"
ROADS_PATH = "outputs/roads_analysis.geojson"
OUTPUT_PATH = "outputs/road_risk_map.png"

with rasterio.open(RASTER_PATH) as src:
    mask = src.read(
        1, out_shape=(1000, 1000), resampling=rasterio.enums.Resampling.nearest
    )

    transform = src.transform
    scale_x = src.width / 1000
    scale_y = src.height / 1000

with open(ROADS_PATH, encoding="utf-8") as file:
    roads = json.load(file)

fig, ax = plt.subplots(figsize=(14, 14))

ax.imshow(mask, cmap="Blues", vmin=0, vmax=1)

colors = {"high": "red", "medium": "orange", "low": "green"}

for feature in roads["features"]:
    props = feature["properties"]
    geometry = shape(feature["geometry"])

    fraction = props.get("flooded_fraction", 0)

    if fraction >= 0.50:
        color = colors["high"]
    elif fraction >= 0.10:
        color = colors["medium"]
    else:
        color = colors["low"]

    lines = [geometry] if geometry.geom_type == "LineString" else list(geometry.geoms)

    for line in lines:
        pixels = []

        for x, y in line.coords:
            col, row = (~transform) * (x, y)
            pixels.append((col / scale_x, row / scale_y))

        if pixels:
            xs, ys = zip(*pixels)
            ax.plot(xs, ys, color=color, linewidth=1.2)

ax.set_title("Road Flood Exposure Analysis")
ax.set_xlabel("Pixel column")
ax.set_ylabel("Pixel row")

plt.savefig(OUTPUT_PATH, dpi=180, bbox_inches="tight")
plt.show()

print(f"Saved to {OUTPUT_PATH}")
