"""Flood-aware shortest vs risk-aware routing for the Blessem MVP.

Reads the fixed, verified emergency station from config.json and an operator-
supplied incident coordinate from the CLI. No network access and no dataset
downloads are performed at runtime.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import rasterio
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"
CACHE_DIR = ROOT / "cache"
RASTER_PATH = ROOT / "data" / "ortho_blessem_20210718_mask_v.01.24.tif"
ROADS_PATH = ROOT / "outputs" / "roads.geojson"
ANALYSIS_PATH = ROOT / "outputs" / "roads_analysis.geojson"
OUTPUT_DIR = ROOT / "outputs"

WGS84 = "EPSG:4326"
PROJECTED = "EPSG:25832"


class ValidationError(RuntimeError):
    """Raised when an input fails an explicit dataset/graph validation."""


def load_config() -> dict:
    with CONFIG_PATH.open(encoding="utf-8") as handle:
        config = json.load(handle)
    base = config.get("emergency_base", {})
    for key in ("name", "address", "latitude", "longitude"):
        if key not in base:
            raise ValidationError(f"config.json emergency_base is missing '{key}'")
    for key in ("latitude", "longitude"):
        base[key] = float(base[key])
    if base.get("verified") is not True:
        raise ValidationError(
            "config.json emergency_base.verified must be true; validate the station before routing"
        )
    return config


def cache_path() -> Path:
    files = sorted(CACHE_DIR.glob("*.json"))
    if len(files) != 1:
        raise ValidationError(
            f"Expected exactly one OSMnx cache JSON in {CACHE_DIR}, found {len(files)}"
        )
    return files[0]


def load_inputs() -> tuple[dict, dict, dict, dict]:
    with cache_path().open(encoding="utf-8") as handle:
        cache = json.load(handle)
    nodes = {
        int(item["id"]): item
        for item in cache["elements"]
        if item.get("type") == "node"
    }
    ways = {
        int(item["id"]): item for item in cache["elements"] if item.get("type") == "way"
    }
    with ROADS_PATH.open(encoding="utf-8") as handle:
        roads = json.load(handle)
    with ANALYSIS_PATH.open(encoding="utf-8") as handle:
        analysis = json.load(handle)
    return nodes, ways, roads, analysis


def as_ids(value) -> list[int]:
    if isinstance(value, (list, tuple)):
        return [int(item) for item in value]
    return [int(value)]


def resolve_reversed_flags(value, count: int) -> list[bool | None]:
    """Return per-way reversed flags; None means the metadata is ambiguous."""
    if isinstance(value, (list, tuple)):
        if len(value) == count:
            return [bool(item) for item in value]
        return [None] * count
    return [bool(value)] * count


def build_risk_by_way(analysis: dict) -> dict[int, float]:
    """Maximum sampled flood fraction per OSM way ID."""
    values: dict[int, list[float]] = {}
    for feature in analysis["features"]:
        props = feature["properties"]
        fraction = max(0.0, min(1.0, float(props.get("flooded_fraction", 0.0))))
        for way_id in as_ids(props["osmid"]):
            values.setdefault(way_id, []).append(fraction)
    return {way_id: max(fractions) for way_id, fractions in values.items()}


def collect_way_info(roads, ways, risk_by_way, warnings):
    """Map each referenced OSM way to direction, risk and display attributes.

    OSM ``oneway`` tags are authoritative. ``reversed`` is only consulted when
    the tag is absent; if its per-way value cannot be established, the road is
    treated as bidirectional when oneway is false, otherwise routing fails.
    """
    info: dict[int, dict] = {}
    seen_warnings: set[tuple] = set()

    def warn(key, message):
        if key not in seen_warnings:
            seen_warnings.add(key)
            warnings.append(message)

    for feature_index, feature in enumerate(roads["features"]):
        props = feature["properties"]
        way_ids = as_ids(props["osmid"])
        raw_reversed = props.get("reversed", False)
        raw_oneway = props.get("oneway")
        reversed_flags = resolve_reversed_flags(raw_reversed, len(way_ids))
        ambiguous = isinstance(raw_reversed, (list, tuple)) and len(
            raw_reversed
        ) != len(way_ids)
        oneway = bool(raw_oneway)
        available = [risk_by_way[wid] for wid in way_ids if wid in risk_by_way]

        if ambiguous:
            warn(
                (feature_index, "reversed-length"),
                f"feature_index={feature_index} osmid={way_ids} reversed={raw_reversed!r} "
                f"oneway={raw_oneway!r}: reversed list length {len(raw_reversed)} does not match "
                f"way count {len(way_ids)}; per-way reversed direction is unavailable",
            )

        for way_id, reversed_flag in zip(way_ids, reversed_flags):
            entry = info.setdefault(
                way_id,
                {
                    "directions": set(),
                    "risk": 0.0,
                    "has_analysis": False,
                    "highway": None,
                    "name": None,
                    "ref": None,
                },
            )
            if available:
                entry["has_analysis"] = True
                entry["risk"] = max(entry["risk"], max(available))
            for key in ("highway", "name", "ref"):
                if entry[key] is None and props.get(key) is not None:
                    entry[key] = props[key]

            tag = (
                str(ways.get(way_id, {}).get("tags", {}).get("oneway", ""))
                .strip()
                .lower()
            )
            if tag in {"yes", "true", "1"}:
                if reversed_flag is True:
                    warn(
                        (feature_index, way_id, "tag-vs-reversed"),
                        f"feature_index={feature_index} way={way_id} reversed={raw_reversed!r} "
                        f"oneway={raw_oneway!r}: OSM oneway=yes wins; reversed=True ignored",
                    )
                entry["directions"].add("forward")
            elif tag == "-1":
                if reversed_flag is False:
                    warn(
                        (feature_index, way_id, "tag-vs-reversed"),
                        f"feature_index={feature_index} way={way_id} reversed={raw_reversed!r} "
                        f"oneway={raw_oneway!r}: OSM oneway=-1 wins; reversed=False ignored",
                    )
                entry["directions"].add("reverse")
            elif tag in {"no", "false", "0"}:
                entry["directions"].update({"forward", "reverse"})
            elif oneway:
                if reversed_flag is None:
                    raise ValidationError(
                        f"feature_index={feature_index} way={way_id} osmid={way_ids} "
                        f"reversed={raw_reversed!r} oneway={raw_oneway!r}: OSM oneway tag is "
                        "missing and per-way reversed direction cannot be established"
                    )
                entry["directions"].add("reverse" if reversed_flag else "forward")
            else:
                entry["directions"].update({"forward", "reverse"})

    return info


def build_graph(nodes, ways, roads, analysis, risk_weight, fallback, warnings):
    """Build a directed MultiDiGraph from cached OSM node IDs and way sequences."""
    to_projected = Transformer.from_crs(WGS84, PROJECTED, always_xy=True)
    graph = nx.MultiDiGraph()
    for node_id, node in nodes.items():
        x, y = to_projected.transform(float(node["lon"]), float(node["lat"]))
        graph.add_node(
            node_id,
            x=x,
            y=y,
            lon=float(node["lon"]),
            lat=float(node["lat"]),
        )

    risk_by_way = build_risk_by_way(analysis)
    way_info = collect_way_info(roads, ways, risk_by_way, warnings)

    for way_id in sorted(way_info):
        if way_id not in ways:
            warnings.append(
                f"way {way_id} is referenced by roads.geojson but absent from cache; skipped"
            )
            continue
        entry = way_info[way_id]
        sequence = [int(item) for item in ways[way_id]["nodes"]]
        if len(sequence) < 2:
            continue
        if any(node_id not in graph for node_id in sequence):
            warnings.append(
                f"way {way_id} has node IDs missing from the cache; skipped"
            )
            continue

        coords = [
            (graph.nodes[node_id]["x"], graph.nodes[node_id]["y"])
            for node_id in sequence
        ]
        risk_source = "analysis" if entry["has_analysis"] else "fallback"
        flood_fraction = entry["risk"] if entry["has_analysis"] else fallback

        for direction in sorted(entry["directions"]):
            node_order = (
                sequence if direction == "forward" else list(reversed(sequence))
            )
            geometry = coords if direction == "forward" else list(reversed(coords))
            for index, (u, v) in enumerate(zip(node_order, node_order[1:])):
                start, end = geometry[index], geometry[index + 1]
                length = math.hypot(end[0] - start[0], end[1] - start[1])
                if length <= 0:
                    continue
                graph.add_edge(
                    u,
                    v,
                    key=(way_id, direction, index),
                    way_id=way_id,
                    highway=entry["highway"],
                    name=entry["name"],
                    ref=entry["ref"],
                    geometry=[start, end],
                    length_m=length,
                    flood_fraction=flood_fraction,
                    risk_source=risk_source,
                    cost=length * (1.0 + risk_weight * flood_fraction),
                )
    return graph


def raster_bounds_check(lat, lon, src, to_projected, label) -> tuple[float, float]:
    x, y = to_projected.transform(lon, lat)
    bounds = src.bounds
    if not (bounds.left <= x <= bounds.right and bounds.bottom <= y <= bounds.top):
        raise ValidationError(
            f"{label} is outside the raster coverage: projected ({x:.2f}, {y:.2f}) "
            f"outside bounds {bounds}"
        )
    return x, y


def flood_value(src, x, y) -> int:
    return int(next(src.sample([(x, y)]))[0])


def validate_station(src, base, to_projected) -> tuple[float, float, int]:
    label = f"Emergency station '{base['name']}'"
    x, y = raster_bounds_check(
        base["latitude"], base["longitude"], src, to_projected, label
    )
    points = [(x, y)]
    bbox = base.get("footprint_bbox")
    if bbox:
        for i in range(11):
            lat = bbox["south"] + (bbox["north"] - bbox["south"]) * i / 10
            for j in range(11):
                lon = bbox["west"] + (bbox["east"] - bbox["west"]) * j / 10
                px, py = to_projected.transform(lon, lat)
                points.append((px, py))
    flooded = [point for point in points if flood_value(src, *point) == 1]
    if flooded:
        raise ValidationError(
            f"{label} intersects the flood mask at {len(flooded)} of {len(points)} sampled points; "
            "refusing to route from this station"
        )
    return x, y, len(points)


def snap_to_graph(
    graph, lat, lon, to_projected, max_distance, label
) -> tuple[int, float]:
    x, y = to_projected.transform(lon, lat)
    candidates = [node_id for node_id in graph if graph.degree(node_id) > 0]
    if not candidates:
        raise ValidationError(f"Graph has no road edges; cannot snap {label}")
    best_node = None
    best_distance = math.inf
    for node_id in candidates:
        data = graph.nodes[node_id]
        distance = math.hypot(data["x"] - x, data["y"] - y)
        if distance < best_distance:
            best_distance = distance
            best_node = node_id
    if best_distance > max_distance:
        raise ValidationError(
            f"{label} is {best_distance:.2f} m from nearest graph node {best_node}, "
            f"exceeding the {max_distance:.2f} m maximum snap distance"
        )
    return best_node, best_distance


def path_edges(graph, nodes, weight):
    edges = []
    for u, v in zip(nodes, nodes[1:]):
        candidates = graph.get_edge_data(u, v)
        if not candidates:
            continue
        key = min(candidates, key=lambda item: candidates[item].get(weight, math.inf))
        edges.append((u, v, key, candidates[key]))
    return edges


def compute_route(graph, source, target, weight, to_wgs84):
    try:
        nodes = nx.shortest_path(graph, source, target, weight=weight)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None
    edges = path_edges(graph, nodes, weight)
    projected: list[tuple[float, float]] = []
    for _, _, _, data in edges:
        segment = data["geometry"]
        if not projected:
            projected.extend(segment)
        else:
            projected.extend(segment[1:])
    return {
        "nodes": nodes,
        "edges": edges,
        "coords_projected": projected,
        "coords_wgs84": [to_wgs84.transform(x, y) for x, y in projected],
        "total_distance_m": sum(data["length_m"] for _, _, _, data in edges),
        "total_flood_exposure": sum(
            data["length_m"] * data["flood_fraction"] for _, _, _, data in edges
        ),
        "nonzero_flood_edges": sum(
            1 for _, _, _, data in edges if data["flood_fraction"] > 0
        ),
        "unknown_risk_edges": sum(
            1 for _, _, _, data in edges if data["risk_source"] == "fallback"
        ),
        "edge_count": len(edges),
    }


def route_properties(label, route, meta) -> dict:
    props = {
        "route": label,
        "found": route is not None,
        "risk_weight": meta["risk_weight"],
        "unknown_risk_fallback": meta["unknown_risk_fallback"],
        "max_snap_distance_m": meta["max_snap_distance_m"],
        "original_start_lat": meta["station_lat"],
        "original_start_lon": meta["station_lon"],
        "original_end_lat": meta["incident_lat"],
        "original_end_lon": meta["incident_lon"],
        "start_node": meta["start_node"],
        "end_node": meta["end_node"],
        "start_snap_distance_m": round(meta["start_snap_distance_m"], 3),
        "end_snap_distance_m": round(meta["end_snap_distance_m"], 3),
        "start_snapped_lat": meta["start_snapped_lat"],
        "start_snapped_lon": meta["start_snapped_lon"],
        "end_snapped_lat": meta["end_snapped_lat"],
        "end_snapped_lon": meta["end_snapped_lon"],
        "flood_value_at_incident": meta["incident_flood_value"],
        "station_flood_samples_checked": meta["station_flood_samples_checked"],
    }
    if route:
        props.update(
            {
                "total_distance_m": round(route["total_distance_m"], 3),
                "total_flood_exposure": round(route["total_flood_exposure"], 6),
                "nonzero_flood_edges": route["nonzero_flood_edges"],
                "unknown_risk_edges": route["unknown_risk_edges"],
                "edge_count": route["edge_count"],
            }
        )
    return props


def route_summary(route) -> dict:
    if route is None:
        return {
            "found": False,
            "distance_m": None,
            "weighted_flood_exposure": None,
            "nonzero_exposure_edges": None,
            "fallback_risk_edges": None,
            "edge_count": None,
            "ordered_coordinate_count": None,
        }
    return {
        "found": True,
        "distance_m": route["total_distance_m"],
        "weighted_flood_exposure": route["total_flood_exposure"],
        "nonzero_exposure_edges": route["nonzero_flood_edges"],
        "fallback_risk_edges": route["unknown_risk_edges"],
        "edge_count": route["edge_count"],
        "ordered_coordinate_count": len(route["coords_wgs84"]),
    }


def build_json_summary(meta, shortest, risk_aware) -> dict:
    short_summary = route_summary(shortest)
    aware_summary = route_summary(risk_aware)

    distance_diff = None
    distance_diff_pct = None
    exposure_diff = None
    exposure_diff_pct = None
    if shortest and risk_aware:
        distance_diff = aware_summary["distance_m"] - short_summary["distance_m"]
        if short_summary["distance_m"]:
            distance_diff_pct = distance_diff / short_summary["distance_m"] * 100.0
        exposure_diff = (
            aware_summary["weighted_flood_exposure"]
            - short_summary["weighted_flood_exposure"]
        )
        if short_summary["weighted_flood_exposure"]:
            exposure_diff_pct = (
                exposure_diff / short_summary["weighted_flood_exposure"] * 100.0
            )

    return {
        "start": {
            "latitude": meta["station_lat"],
            "longitude": meta["station_lon"],
            "snapped_node": meta["start_node"],
            "snapped_latitude": meta["start_snapped_lat"],
            "snapped_longitude": meta["start_snapped_lon"],
            "snap_distance_m": meta["start_snap_distance_m"],
        },
        "incident": {
            "latitude": meta["incident_lat"],
            "longitude": meta["incident_lon"],
            "snapped_node": meta["end_node"],
            "snapped_latitude": meta["end_snapped_lat"],
            "snapped_longitude": meta["end_snapped_lon"],
            "snap_distance_m": meta["end_snap_distance_m"],
            "flood_mask_value": meta["incident_flood_value"],
        },
        "parameters": {
            "risk_weight": meta["risk_weight"],
            "unknown_risk_fallback": meta["unknown_risk_fallback"],
            "max_snap_distance_m": meta["max_snap_distance_m"],
        },
        "routes": {
            "shortest": short_summary,
            "risk_aware": aware_summary,
        },
        "comparison": {
            "distance_difference_m": distance_diff,
            "distance_difference_pct": distance_diff_pct,
            "exposure_difference": exposure_diff,
            "exposure_difference_pct": exposure_diff_pct,
        },
        "notes": [
            "Weighted flood exposure is sum(edge_length * flood_fraction); it is a sampled "
            "exposure metric, not confirmed flooded road length or road safety."
        ],
    }


def write_json_summary(path, summary) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)


def write_route_geojson(path, label, route, meta) -> None:
    document = {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::4326"}},
        "metadata": route_properties(label, route, meta),
        "features": [],
    }
    if route:
        document["features"].append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": route["coords_wgs84"],
                },
                "properties": route_properties(label, route, meta),
            }
        )
    with path.open("w", encoding="utf-8") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)


def draw_comparison(src, analysis, routes, meta, to_projected, output_dir) -> None:
    mask = src.read(
        1, out_shape=(1000, 1000), resampling=rasterio.enums.Resampling.nearest
    )
    transform = src.transform
    scale_x = src.width / 1000
    scale_y = src.height / 1000

    def pixel(x, y):
        col, row = (~transform) * (x, y)
        return col / scale_x, row / scale_y

    figure, ax = plt.subplots(figsize=(12, 12))
    ax.imshow(mask, cmap="Blues", vmin=0, vmax=1, label="Flood mask (blue = 1)")

    road_label_added = False
    for feature in analysis["features"]:
        coords = feature["geometry"]["coordinates"]
        if len(coords) < 2:
            continue
        xs, ys = zip(*(pixel(x, y) for x, y in coords))
        ax.plot(
            xs,
            ys,
            color="0.75",
            linewidth=0.4,
            label="Road network" if not road_label_added else None,
        )
        road_label_added = True

    for label, color in (("shortest", "red"), ("risk_aware", "orange")):
        route = routes.get(label)
        if not route or len(route["coords_projected"]) < 2:
            continue
        xs, ys = zip(*(pixel(x, y) for x, y in route["coords_projected"]))
        ax.plot(xs, ys, color=color, linewidth=2.2, label=f"{label} route")

    start_x, start_y = to_projected.transform(meta["station_lon"], meta["station_lat"])
    end_x, end_y = to_projected.transform(meta["incident_lon"], meta["incident_lat"])
    ax.plot(
        *pixel(start_x, start_y),
        marker="s",
        color="green",
        markersize=8,
        label="Station (original)",
    )
    ax.plot(
        *pixel(end_x, end_y),
        marker="*",
        color="purple",
        markersize=12,
        label="Incident (original)",
    )
    ax.plot(
        *pixel(meta["start_snapped_x"], meta["start_snapped_y"]),
        marker="x",
        color="black",
        markersize=6,
        label="Snapped graph nodes",
    )
    ax.plot(
        *pixel(meta["end_snapped_x"], meta["end_snapped_y"]),
        marker="x",
        color="black",
        markersize=6,
    )

    ax.set_title("Blessem flood-aware routing: station to test incident")
    ax.set_xlabel("Raster column (downsampled)")
    ax.set_ylabel("Raster row (downsampled)")
    ax.legend(loc="upper right", fontsize=8)
    figure.savefig(output_dir / "route_comparison.png", dpi=150, bbox_inches="tight")
    plt.close(figure)


def print_summary(label, route, meta) -> None:
    print(f"\n=== {label} route ===")
    print(
        f"original start -> node {meta['start_node']}: {meta['start_snap_distance_m']:.2f} m"
    )
    print(
        f"original end -> node {meta['end_node']}: {meta['end_snap_distance_m']:.2f} m"
    )
    if route is None:
        print("route found: False")
        return
    print("route found: True")
    print(f"ordered coordinates: {len(route['coords_wgs84'])} (lon, lat) points")
    print(f"total distance: {route['total_distance_m']:.2f} m")
    print(
        f"total flood exposure (length-weighted): {route['total_flood_exposure']:.3f} m·fraction"
    )
    print(f"edges with nonzero flood exposure: {route['nonzero_flood_edges']}")
    print(f"edges using unknown-risk fallback: {route['unknown_risk_edges']}")


def main() -> int:
    config = load_config()
    defaults = config.get("defaults", {})
    parser = argparse.ArgumentParser(
        description="Compare shortest and flood-risk-aware routes from the fixed emergency station."
    )
    parser.add_argument(
        "--incident-lat", type=float, required=True, help="incident latitude (WGS84)"
    )
    parser.add_argument(
        "--incident-lon", type=float, required=True, help="incident longitude (WGS84)"
    )
    parser.add_argument(
        "--risk-weight",
        type=float,
        default=float(defaults.get("risk_weight", 1.0)),
        help="weight in cost = length_m * (1 + risk_weight * flood_fraction)",
    )
    parser.add_argument(
        "--unknown-risk-fallback",
        type=float,
        default=float(defaults.get("unknown_risk_fallback", 1.0)),
        help="conservative flood fraction for edges with no analysis record (0..1)",
    )
    parser.add_argument(
        "--max-snap-distance-m",
        type=float,
        default=float(defaults.get("max_snap_distance_m", 100.0)),
        help="reject a location farther than this from the nearest graph node",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="directory for generated route files (default: repository outputs/)",
    )
    parser.add_argument(
        "--json-summary",
        help="optional JSON summary output path (relative paths are repository-root-relative)",
    )
    args = parser.parse_args()

    if not 0.0 <= args.unknown_risk_fallback <= 1.0:
        raise ValidationError("--unknown-risk-fallback must be between 0 and 1")
    if args.max_snap_distance_m <= 0:
        raise ValidationError("--max-snap-distance-m must be positive")

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    json_summary_path = None
    if args.json_summary:
        json_summary_path = Path(args.json_summary)
        if not json_summary_path.is_absolute():
            json_summary_path = ROOT / json_summary_path

    base = config["emergency_base"]
    to_projected = Transformer.from_crs(WGS84, PROJECTED, always_xy=True)
    to_wgs84 = Transformer.from_crs(PROJECTED, WGS84, always_xy=True)

    nodes, ways, roads, analysis = load_inputs()
    warnings: list[str] = []
    graph = build_graph(
        nodes,
        ways,
        roads,
        analysis,
        args.risk_weight,
        args.unknown_risk_fallback,
        warnings,
    )
    print(
        f"Graph: {graph.number_of_nodes()} nodes, {graph.number_of_edges()} directed edges, "
        "CRS EPSG:25832"
    )
    for warning in warnings:
        print(f"WARNING: {warning}")

    with rasterio.open(RASTER_PATH) as src:
        station_x, station_y, station_samples = validate_station(
            src, base, to_projected
        )
        incident_x, incident_y = raster_bounds_check(
            args.incident_lat, args.incident_lon, src, to_projected, "Incident"
        )
        incident_flood = flood_value(src, incident_x, incident_y)

    print("=== Validation ===")
    print(f"station: {base['name']} at ({base['latitude']}, {base['longitude']})")
    print(f"station projected: ({station_x:.2f}, {station_y:.2f}) EPSG:25832")
    print(f"station flood samples checked: {station_samples}; flood mask values: all 0")
    print(
        f"incident at ({args.incident_lat}, {args.incident_lon}); "
        f"projected ({incident_x:.2f}, {incident_y:.2f}); flood mask value: {incident_flood}"
    )

    start_node, start_distance = snap_to_graph(
        graph,
        base["latitude"],
        base["longitude"],
        to_projected,
        args.max_snap_distance_m,
        "Station",
    )
    end_node, end_distance = snap_to_graph(
        graph,
        args.incident_lat,
        args.incident_lon,
        to_projected,
        args.max_snap_distance_m,
        "Incident",
    )

    meta = {
        "risk_weight": args.risk_weight,
        "unknown_risk_fallback": args.unknown_risk_fallback,
        "max_snap_distance_m": args.max_snap_distance_m,
        "station_lat": base["latitude"],
        "station_lon": base["longitude"],
        "incident_lat": args.incident_lat,
        "incident_lon": args.incident_lon,
        "start_node": start_node,
        "end_node": end_node,
        "start_snap_distance_m": start_distance,
        "end_snap_distance_m": end_distance,
        "start_snapped_lat": graph.nodes[start_node]["lat"],
        "start_snapped_lon": graph.nodes[start_node]["lon"],
        "end_snapped_lat": graph.nodes[end_node]["lat"],
        "end_snapped_lon": graph.nodes[end_node]["lon"],
        "start_snapped_x": graph.nodes[start_node]["x"],
        "start_snapped_y": graph.nodes[start_node]["y"],
        "end_snapped_x": graph.nodes[end_node]["x"],
        "end_snapped_y": graph.nodes[end_node]["y"],
        "incident_flood_value": incident_flood,
        "station_flood_samples_checked": station_samples,
    }

    shortest = compute_route(graph, start_node, end_node, "length_m", to_wgs84)
    risk_aware = compute_route(graph, start_node, end_node, "cost", to_wgs84)
    routes = {"shortest": shortest, "risk_aware": risk_aware}

    for label, route in routes.items():
        path = output_dir / f"{label}_route.geojson"
        write_route_geojson(path, label, route, meta)
        print_summary(label, route, meta)

    if json_summary_path:
        write_json_summary(json_summary_path, build_json_summary(meta, shortest, risk_aware))
        print(f"\nWrote JSON summary: {json_summary_path}")

    if shortest and risk_aware:
        if risk_aware["total_distance_m"] > shortest["total_distance_m"]:
            print(
                "\nThe risk-aware route is longer: it trades distance for lower measured "
                "flood exposure."
            )
        else:
            print("\nThe risk-aware route is not longer than the shortest route.")
    else:
        print("\nAt least one route was not found; see the per-route result above.")

    with rasterio.open(RASTER_PATH) as src:
        draw_comparison(src, analysis, routes, meta, to_projected, output_dir)
    print(
        f"\nWrote {output_dir / 'shortest_route.geojson'}, "
        f"{output_dir / 'risk_aware_route.geojson'}, "
        f"{output_dir / 'route_comparison.png'}"
    )
    print(
        "Neither route is guaranteed safe or passable; flood exposure is only a sampled metric."
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValidationError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(2)
