# Blessem Flood-Aware Routing MVP

## 1. Goal

Build a small Python prototype that compares:
1. The shortest route between two points in Blessem.
2. A route that prefers roads with lower flood exposure.

Both start and destination coordinates must be inside the existing Blessem dataset area.

This is a research prototype, not a real emergency navigation or road-closure system.

## 2. Existing data

Use the existing project files:

- `data/ortho_blessem_20210718_mask_v.01.24.tif`
- `outputs/roads.geojson`
- `outputs/roads_analysis.geojson`

The flood mask uses:
- `1` = flood class
- `0` = no flood class

Raster CRS: EPSG:25832.

The current road analysis has 2,135 road features, 22 of which have at least one sampled point inside the flood mask.

Important limitations:
- Flood fraction is the share of sampled centerline points marked as flooded, not an exact flooded road-length percentage.
- Flood exposure does not prove that a road is blocked or safe.
- Some road features may be duplicate or opposite-direction graph edges.
- Do not treat every potentially affected road as closed.

## 3. Routing Inputs

The routing system must use a predefined emergency service station as the starting point and a variable incident location as the destination.

### 3.1 Start: Emergency Service Station

Use the following real emergency service station as the fixed starting location:

- **Name:** Feuerwehr Erftstadt – Löschgruppe Liblar
- **Address:** Gustav-Heinemann-Straße 1, 50374 Erftstadt, Germany
- **Coordinates:** Must be retrieved and verified using a reliable geocoding source. Do not invent or hardcode estimated coordinates.
- **Role:** Represents the emergency response team's departure location.

Before routing:
- Verify that the station coordinates fall within the available road graph coverage.
- Verify that the station is outside the flood mask.
- If either condition fails, report a clear error and do not silently select another location.

Store the verified coordinates in a dedicated configuration section or configuration file rather than embedding them throughout the routing logic.

### 3.2 Destination: Incident Location

The destination represents the location of an emergency incident.

- Accept incident latitude and longitude as CLI arguments.
- The operator will manually provide these coordinates for the MVP.
- The incident must be within the Blessem dataset coverage.
- The incident may be located inside the flood-affected area.

### 3.3 Graph Snapping

Both the emergency station and incident coordinates must be snapped to suitable road graph nodes.

- Use projected coordinates (EPSG:25832) for nearest-node calculations.
- Report the distance between each original coordinate and its snapped graph node.
- Define a configurable maximum snapping distance.
- If a location is too far from the road network, report an error instead of silently selecting a distant node.
- Preserve the original coordinates for display purposes.

### 3.4 Routing Scenario

The primary routing scenario is:

**Emergency Service Station → Flood Incident Location**

The system must calculate and compare:
1. The shortest-distance route.
2. The flood-risk-aware alternative route.

The system must not use the computer's current GPS location in this MVP. The emergency station is a fixed starting point.

### 3.5 Important Validation

The emergency station is a real-world location, but its suitability for this historical flood scenario must be validated against the dataset.

Do not assume that:
- The station is outside the flood area without checking the raster mask.
- The station is connected to the available road graph without checking.
- The incident location is directly accessible by road.

If the incident coordinate is inside a flooded area, the system should still attempt to find the nearest accessible road graph node, subject to the maximum snapping distance. Clearly report the difference between the incident coordinate and the snapped road node.

## 4. Routing behavior

1. Load or reconstruct the road graph using the existing project data.
2. Check that start and destination are within the graph's geographic coverage.
3. Snap each coordinate to the nearest suitable road graph node.
4. Calculate a shortest-distance route using road length as the edge cost.
5. Calculate a risk-aware route using road length and flood exposure.
6. Compare both routes.

Use a configurable risk-weight formula:

`cost = length_m * (1 + risk_weight * flood_fraction)`

Where:
- `length_m` is the edge length in meters.
- `flood_fraction` is between 0 and 1.
- `risk_weight` is configurable and must have a documented default.

If risk data is unavailable for an edge, use a conservative, explicitly documented fallback. Do not silently assume the edge is flood-free.

## 5. Output

For each route, report:

- Ordered route coordinates.
- Total distance in meters.
- Total flood exposure metric.
- Number of route edges with nonzero flood exposure.
- Whether a route was found.

Save both routes as GeoJSON in:

- `outputs/shortest_route.geojson`
- `outputs/risk_aware_route.geojson`

Also create a simple map image showing:
- Flood mask.
- Road network.
- Shortest route.
- Risk-aware route.
- Start and destination markers.

The map must include a legend.

## 6. Technical constraints

- Use Python.
- Reuse the project's existing dependencies where practical.
- Prefer OSMnx and NetworkX for graph routing if the existing graph data supports them.
- Use Rasterio for raster access.
- Keep the implementation simple and understandable.
- Do not build a web frontend or API in this task.
- Do not download a new dataset unless the existing files are insufficient; if so, explain what is missing first.
- Do not invent start or destination coordinates.

## 7. Validation

- Confirm both input points are within the dataset coverage.
- Handle cases where no route exists.
- Confirm the route geometry is in the correct CRS before saving GeoJSON.
- Compare shortest and risk-aware routes.
- If the risk-aware route is longer, explain that it trades distance for lower measured flood exposure.
- Do not claim that either route is guaranteed safe or passable.

## 8. Deliverables

- A routing Python script.
- A short README section explaining how to run it.
- GeoJSON files for both routes.
- A comparison map.
- A concise explanation of the algorithm and its limitations.