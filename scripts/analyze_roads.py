import json
import math
import rasterio

from shapely.geometry import shape, LineString, MultiLineString

RASTER_PATH = "data/ortho_blessem_20210718_mask_v.01.24.tif"
ROADS_PATH = "outputs/roads.geojson"
OUTPUT_PATH = "outputs/roads_analysis.geojson"

SAMPLE_INTERVAL = 0.25  # Check every 25 cm along each road

with rasterio.open(RASTER_PATH) as src:
    bounds = src.bounds

    with open(ROADS_PATH, encoding="utf-8") as file:
        roads_data = json.load(file)

    analyzed_features = []

    for index, feature in enumerate(roads_data["features"]):
        geometry = shape(feature["geometry"])

        if geometry.geom_type == "LineString":
            lines = [geometry]
        elif geometry.geom_type == "MultiLineString":
            lines = list(geometry.geoms)
        else:
            continue

        coordinates = []

        for line in lines:
            if line.length == 0:
                continue

            steps = max(1, math.ceil(line.length / SAMPLE_INTERVAL))

            for i in range(steps + 1):
                point = line.interpolate(i / steps, normalized=True)

                x, y = point.x, point.y

                # Ignore points outside the flood raster
                if (
                    bounds.left <= x <= bounds.right
                    and bounds.bottom <= y <= bounds.top
                ):
                    coordinates.append((x, y))

        if not coordinates:
            continue

        # Read flood mask values at the sampled road positions
        values = src.sample(coordinates)

        total_samples = 0
        flooded_samples = 0

        for value in values:
            total_samples += 1

            if value[0] == 1:
                flooded_samples += 1

        flooded_fraction = flooded_samples / total_samples if total_samples else 0

        status = (
            "POTENTIALLY_AFFECTED"
            if flooded_samples > 0
            else "NO_FLOOD_DETECTED_ON_CENTERLINE"
        )

        properties = feature.get("properties", {}).copy()

        properties["flooded_samples"] = flooded_samples
        properties["total_samples"] = total_samples
        properties["flooded_fraction"] = round(flooded_fraction, 4)
        properties["flood_status"] = status

        analyzed_features.append(
            {
                "type": "Feature",
                "geometry": feature["geometry"],
                "properties": properties,
            }
        )

        if (index + 1) % 100 == 0:
            print(f"Processed {index + 1} road features...")

    result = {"type": "FeatureCollection", "features": analyzed_features}

    with open(OUTPUT_PATH, "w", encoding="utf-8") as file:
        json.dump(result, file)

    affected = sum(
        1
        for f in analyzed_features
        if f["properties"]["flood_status"] == "POTENTIALLY_AFFECTED"
    )

    print("\n=== ANALYSIS RESULTS ===")
    print(f"Total analyzed roads: {len(analyzed_features)}")
    print(f"Potentially affected roads: {affected}")
    print(f"Other roads: {len(analyzed_features) - affected}")
    print(f"Saved to: {OUTPUT_PATH}")
