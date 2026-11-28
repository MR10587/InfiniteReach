import json

PATH = "outputs/roads_analysis.geojson"

with open(PATH, encoding="utf-8") as file:
    data = json.load(file)

affected = [
    feature
    for feature in data["features"]
    if feature["properties"]["flooded_samples"] > 0
]

affected.sort(key=lambda f: f["properties"]["flooded_fraction"], reverse=True)

print(f"Potentially affected road segments: {len(affected)}\n")

for i, feature in enumerate(affected, start=1):
    p = feature["properties"]

    print(f"--- Road {i} ---")
    print("Name:", p.get("name", "Unnamed"))
    print("Type:", p.get("highway", "Unknown"))
    print("Length:", p.get("length", "Unknown"), "meters")
    print("Flood samples:", p["flooded_samples"])
    print("Total samples:", p["total_samples"])
    print("Flood fraction:", p["flooded_fraction"])
    print("OSM ID:", p.get("osmid", "Unknown"))
    print()
