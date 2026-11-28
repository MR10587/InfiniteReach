"""Export a browser-safe routing graph derived from the existing static inputs.

The graph mirrors ``scripts/route_blessem.py``: cached OSM node IDs and way
sequences, road direction rules, maximum flood fraction per way, conservative
fallback risk, and precomputed edge costs. Only a derived JSON file is written;
the cache, road GeoJSON files, analysis files, and raster are not modified.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import rasterio
from pyproj import Transformer

from route_blessem import (
    PROJECTED,
    RASTER_PATH,
    ROOT,
    WGS84,
    build_graph,
    load_config,
    load_inputs,
)

OUTPUT_DIR = ROOT / "frontend" / "public" / "data"
OUTPUT_PATH = OUTPUT_DIR / "routing_graph.json"


def raster_bounds_wgs84() -> list[list[float]]:
    """Return the source raster extent as a WGS84 [[west, south], [east, north]]."""
    with rasterio.open(RASTER_PATH) as src:
        transformer = Transformer.from_crs(src.crs, WGS84, always_xy=True)
        corners = [
            transformer.transform(x, y)
            for x in (src.bounds.left, src.bounds.right)
            for y in (src.bounds.bottom, src.bounds.top)
        ]
    west = min(lon for lon, _ in corners)
    east = max(lon for lon, _ in corners)
    south = min(lat for _, lat in corners)
    north = max(lat for _, lat in corners)
    return [[west, south], [east, north]]


def main() -> int:
    config = load_config()
    defaults = config.get("defaults", {})
    risk_weight = float(defaults.get("risk_weight", 1.0))
    fallback = float(defaults.get("unknown_risk_fallback", 1.0))
    max_snap = float(defaults.get("max_snap_distance_m", 100.0))

    if not 0.0 <= fallback <= 1.0:
        raise ValueError("unknown_risk_fallback must be between 0 and 1")
    if max_snap <= 0:
        raise ValueError("max_snap_distance_m must be positive")

    nodes_by_id, ways, roads, analysis = load_inputs()
    warnings: list[str] = []
    graph = build_graph(nodes_by_id, ways, roads, analysis, risk_weight, fallback, warnings)
    for warning in warnings:
        print(f"WARNING: {warning}")

    node_records = [
        {
            "id": node_id,
            "x": data["x"],
            "y": data["y"],
            "lon": data["lon"],
            "lat": data["lat"],
        }
        for node_id, data in graph.nodes(data=True)
    ]
    edge_records = []
    for u, v, key, data in graph.edges(keys=True, data=True):
        edge_records.append(
            {
                "u": u,
                "v": v,
                "key": list(key),
                "wayId": data["way_id"],
                "geometry": [list(point) for point in data["geometry"]],
                "lengthM": data["length_m"],
                "floodFraction": data["flood_fraction"],
                "riskSource": data["risk_source"],
                "cost": data["cost"],
            }
        )

    document = {
        "type": "RoutingGraph",
        "projectedCrs": PROJECTED,
        "wgs84Crs": WGS84,
        "metadata": {
            "riskWeight": risk_weight,
            "unknownRiskFallback": fallback,
            "maxSnapDistanceM": max_snap,
            "nodeCount": graph.number_of_nodes(),
            "directedEdgeCount": graph.number_of_edges(),
            "rasterBoundsWgs84": raster_bounds_wgs84(),
            "sources": [
                "cache/*.json",
                "outputs/roads.geojson",
                "outputs/roads_analysis.geojson",
                "config.json",
                str(RASTER_PATH.relative_to(ROOT)).replace("\\", "/"),
            ],
            "note": (
                "Derived from the Python routing inputs. Edge costs are precomputed "
                "with the configured risk weight; browser routing does not use a "
                "backend and does not write generated files."
            ),
        },
        "nodes": node_records,
        "edges": edge_records,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, separators=(",", ":"))
        handle.write("\n")

    print(
        f"Wrote {OUTPUT_PATH.relative_to(ROOT)} "
        f"({len(node_records)} nodes, {len(edge_records)} directed edges)"
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(2)
