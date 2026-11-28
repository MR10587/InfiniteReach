"""Risk-weight sweep using the existing Blessem routing implementation.

This script reuses ``route_blessem`` graph construction, snapping and route
functions. It writes only its own CSV result file; it never writes the default
route GeoJSON/PNG files and never renders a map.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import sys
from pathlib import Path

import rasterio
from pyproj import Transformer

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WEIGHTS = [0, 0.01, 0.025, 0.05, 0.075, 0.085, 0.09, 0.1, 0.2, 0.5, 1.0]


def load_router():
    spec = importlib.util.spec_from_file_location("route_blessem", HERE / "route_blessem.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def route_signature(route):
    if route is None:
        return None
    return (
        tuple(route["nodes"]),
        tuple(tuple(point) for point in route["coords_wgs84"]),
    )


def fmt(value) -> str:
    return "" if value is None else f"{value:.6f}"


router = load_router()


def main() -> int:
    config = router.load_config()
    defaults = config.get("defaults", {})
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incident-lat", type=float, default=50.8112653)
    parser.add_argument("--incident-lon", type=float, default=6.8061439)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "outputs" / "risk_weight_experiment",
        help="directory for experiment results (default: outputs/risk_weight_experiment/)",
    )
    parser.add_argument(
        "--unknown-risk-fallback",
        type=float,
        default=float(defaults.get("unknown_risk_fallback", 1.0)),
    )
    parser.add_argument(
        "--max-snap-distance-m",
        type=float,
        default=float(defaults.get("max_snap_distance_m", 100.0)),
    )
    args = parser.parse_args()

    if not 0.0 <= args.unknown_risk_fallback <= 1.0:
        raise router.ValidationError("--unknown-risk-fallback must be between 0 and 1")
    if args.max_snap_distance_m <= 0:
        raise router.ValidationError("--max-snap-distance-m must be positive")

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    base = config["emergency_base"]
    to_projected = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True)
    to_wgs84 = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
    nodes, ways, roads, analysis = router.load_inputs()

    with rasterio.open(router.RASTER_PATH) as src:
        router.validate_station(src, base, to_projected)
        incident_x, incident_y = router.raster_bounds_check(
            args.incident_lat, args.incident_lon, src, to_projected, "Incident"
        )
        incident_flood = router.flood_value(src, incident_x, incident_y)

    print(
        f"Experiment incident ({args.incident_lat}, {args.incident_lon}), "
        f"flood mask value {incident_flood}; {len(WEIGHTS)} weights"
    )

    rows = []
    previous_signature = None
    previous_weight = None
    for weight in WEIGHTS:
        warnings: list[str] = []
        graph = router.build_graph(
            nodes,
            ways,
            roads,
            analysis,
            weight,
            args.unknown_risk_fallback,
            warnings,
        )
        start_node, start_distance = router.snap_to_graph(
            graph,
            base["latitude"],
            base["longitude"],
            to_projected,
            args.max_snap_distance_m,
            "Station",
        )
        end_node, end_distance = router.snap_to_graph(
            graph,
            args.incident_lat,
            args.incident_lon,
            to_projected,
            args.max_snap_distance_m,
            "Incident",
        )
        shortest = router.compute_route(graph, start_node, end_node, "length_m", to_wgs84)
        risk_aware = router.compute_route(graph, start_node, end_node, "cost", to_wgs84)

        signature = route_signature(risk_aware)
        changed = "n/a" if previous_signature is None else str(signature != previous_signature)

        distance_diff = None
        distance_pct = None
        exposure_diff = None
        exposure_pct = None
        if shortest and risk_aware:
            distance_diff = risk_aware["total_distance_m"] - shortest["total_distance_m"]
            if shortest["total_distance_m"]:
                distance_pct = distance_diff / shortest["total_distance_m"] * 100.0
            exposure_diff = (
                risk_aware["total_flood_exposure"] - shortest["total_flood_exposure"]
            )
            if shortest["total_flood_exposure"]:
                exposure_pct = exposure_diff / shortest["total_flood_exposure"] * 100.0

        rows.append(
            {
                "risk_weight": weight,
                "previous_risk_weight": "" if previous_weight is None else previous_weight,
                "route_changed_from_previous": changed,
                "shortest_found": shortest is not None,
                "risk_aware_found": risk_aware is not None,
                "shortest_distance_m": fmt(
                    None if shortest is None else shortest["total_distance_m"]
                ),
                "risk_aware_distance_m": fmt(
                    None if risk_aware is None else risk_aware["total_distance_m"]
                ),
                "distance_diff_m": fmt(distance_diff),
                "distance_diff_pct": fmt(distance_pct),
                "shortest_exposure": fmt(
                    None if shortest is None else shortest["total_flood_exposure"]
                ),
                "risk_aware_exposure": fmt(
                    None if risk_aware is None else risk_aware["total_flood_exposure"]
                ),
                "exposure_diff": fmt(exposure_diff),
                "exposure_diff_pct": fmt(exposure_pct),
                "shortest_nonzero_edges": "" if shortest is None else shortest["nonzero_flood_edges"],
                "risk_aware_nonzero_edges": "" if risk_aware is None else risk_aware["nonzero_flood_edges"],
                "shortest_fallback_edges": "" if shortest is None else shortest["unknown_risk_edges"],
                "risk_aware_fallback_edges": "" if risk_aware is None else risk_aware["unknown_risk_edges"],
                "start_node": start_node,
                "end_node": end_node,
                "start_snap_distance_m": fmt(start_distance),
                "end_snap_distance_m": fmt(end_distance),
            }
        )

        print(
            f"weight={weight:<6} changed={changed:<5} "
            f"distance={fmt(None if risk_aware is None else risk_aware['total_distance_m'])} m "
            f"exposure={fmt(None if risk_aware is None else risk_aware['total_flood_exposure'])}"
        )
        previous_signature = signature
        previous_weight = weight

    result_path = output_dir / "risk_weight_results.csv"
    with result_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nWrote {result_path}")
    print("Exposure is length-weighted sampled exposure, not confirmed flooded road length or safety.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except router.ValidationError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(2)
