"""Automated tests for the Blessem flood-routing MVP."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import networkx as nx
import rasterio
from pyproj import Transformer

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("route_blessem", ROOT / "scripts" / "route_blessem.py")
rb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rb)

INCIDENT_LAT = 50.8112653
INCIDENT_LON = 6.8061439
OUTSIDE_LAT = 50.8362237
OUTSIDE_LON = 6.8286218
FAR_LAT = 50.8343735
FAR_LON = 6.8258671
GENERATED = (
    "shortest_route.geojson",
    "risk_aware_route.geojson",
    "route_comparison.png",
)


def route_signature(route):
    if route is None:
        return None
    return (
        tuple(route["nodes"]),
        tuple(tuple(point) for point in route["coords_wgs84"]),
        route["total_distance_m"],
        route["total_flood_exposure"],
        route["nonzero_flood_edges"],
        route["unknown_risk_edges"],
    )


def compute_pair(risk_weight: float, lat: float = INCIDENT_LAT, lon: float = INCIDENT_LON):
    """Run the same graph/snap/route functions used by main(), without file writes."""
    config = rb.load_config()
    defaults = config["defaults"]
    base = config["emergency_base"]
    nodes, ways, roads, analysis = rb.load_inputs()
    warnings: list[str] = []
    graph = rb.build_graph(
        nodes,
        ways,
        roads,
        analysis,
        risk_weight,
        defaults["unknown_risk_fallback"],
        warnings,
    )
    to_projected = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True)
    to_wgs84 = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
    with rasterio.open(rb.RASTER_PATH) as src:
        rb.validate_station(src, base, to_projected)
        x, y = rb.raster_bounds_check(lat, lon, src, to_projected, "Incident")
        rb.flood_value(src, x, y)
    start, _ = rb.snap_to_graph(
        graph,
        base["latitude"],
        base["longitude"],
        to_projected,
        defaults["max_snap_distance_m"],
        "Station",
    )
    end, _ = rb.snap_to_graph(
        graph,
        lat,
        lon,
        to_projected,
        defaults["max_snap_distance_m"],
        "Incident",
    )
    shortest = rb.compute_route(graph, start, end, "length_m", to_wgs84)
    risk_aware = rb.compute_route(graph, start, end, "cost", to_wgs84)
    return shortest, risk_aware


def run_main(output_dir: Path, extra_args=None, lat=INCIDENT_LAT, lon=INCIDENT_LON):
    argv = [
        "route_blessem.py",
        "--incident-lat",
        str(lat),
        "--incident-lon",
        str(lon),
        "--output-dir",
        str(output_dir),
    ]
    if extra_args:
        argv.extend(extra_args)
    previous = sys.argv
    sys.argv = argv
    stdout, stderr = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            return rb.main(), stdout.getvalue(), stderr.getvalue()
    finally:
        sys.argv = previous


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RouteBlessemTests(unittest.TestCase):
    def test_risk_weight_zero_matches_shortest(self):
        shortest, risk_aware = compute_pair(0.0)
        self.assertIsNotNone(shortest)
        self.assertIsNotNone(risk_aware)
        self.assertEqual(route_signature(shortest), route_signature(risk_aware))

    def test_repeated_identical_inputs_are_identical(self):
        first = compute_pair(1.0)
        second = compute_pair(1.0)
        self.assertEqual(route_signature(first[0]), route_signature(second[0]))
        self.assertEqual(route_signature(first[1]), route_signature(second[1]))

    def test_incident_outside_raster_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(rb.ValidationError, "outside the raster coverage"):
                run_main(Path(tmp) / "run", lat=OUTSIDE_LAT, lon=OUTSIDE_LON)

    def test_incident_beyond_snap_distance_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(rb.ValidationError, "maximum snap distance"):
                run_main(Path(tmp) / "run", lat=FAR_LAT, lon=FAR_LON)

    def test_disconnected_synthetic_graph_returns_no_route(self):
        graph = nx.MultiDiGraph()
        to_wgs84 = Transformer.from_crs("EPSG:25832", "EPSG:4326", always_xy=True)
        for u, v, key in ((1, 2, "a"), (3, 4, "b")):
            graph.add_edge(
                u,
                v,
                key=key,
                way_id=99,
                geometry=[(0.0, 0.0), (1.0, 1.0)],
                length_m=1.0,
                flood_fraction=0.0,
                risk_source="analysis",
                cost=1.0,
            )
        self.assertIsNone(rb.compute_route(graph, 1, 4, "length_m", to_wgs84))
        self.assertIsNotNone(rb.compute_route(graph, 1, 2, "length_m", to_wgs84))

    def test_output_directory_handling(self):
        before = {name: digest(ROOT / "outputs" / name) for name in GENERATED}
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "run"
            rc, _, _ = run_main(target)
            self.assertEqual(rc, 0)
            for name in GENERATED:
                self.assertTrue((target / name).is_file(), name)
        after = {name: digest(ROOT / "outputs" / name) for name in GENERATED}
        self.assertEqual(before, after)

    def test_json_summary_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary_path = root / "summary.json"
            rc, _, _ = run_main(
                root / "run",
                ["--json-summary", str(summary_path)],
            )
            self.assertEqual(rc, 0)
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertIn("start", summary)
            self.assertIn("incident", summary)
            self.assertIn("parameters", summary)
            self.assertIn("routes", summary)
            self.assertIn("comparison", summary)
            for key in ("latitude", "longitude", "snapped_node", "snap_distance_m"):
                self.assertIn(key, summary["start"])
                self.assertIn(key, summary["incident"])
            self.assertIn("risk_weight", summary["parameters"])
            self.assertIn("unknown_risk_fallback", summary["parameters"])
            for route_name in ("shortest", "risk_aware"):
                route = summary["routes"][route_name]
                self.assertTrue(route["found"])
                for key in (
                    "distance_m",
                    "weighted_flood_exposure",
                    "nonzero_exposure_edges",
                    "fallback_risk_edges",
                ):
                    self.assertIn(key, route)
            for key in (
                "distance_difference_m",
                "distance_difference_pct",
                "exposure_difference",
                "exposure_difference_pct",
            ):
                self.assertIn(key, summary["comparison"])

    def test_generated_geojson_crs(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "crs-run"
            rc, _, _ = run_main(target)
            self.assertEqual(rc, 0)
            for name in ("shortest_route.geojson", "risk_aware_route.geojson"):
                document = json.loads((target / name).read_text(encoding="utf-8"))
                self.assertEqual(
                    document["crs"]["properties"]["name"],
                    "urn:ogc:def:crs:EPSG::4326",
                )
                feature = document["features"][0]
                self.assertEqual(feature["geometry"]["type"], "LineString")
                self.assertTrue(feature["geometry"]["coordinates"])
                lon, lat = feature["geometry"]["coordinates"][0]
                self.assertGreater(lon, 6.7)
                self.assertLess(lon, 6.9)
                self.assertGreater(lat, 50.7)
                self.assertLess(lat, 50.9)
    def test_osm_oneway_tag_is_authoritative(self):
        roads = {
            "features": [
                {
                    "properties": {
                        "osmid": [1],
                        "reversed": [True],
                        "oneway": False,
                    }
                }
            ]
        }
        ways = {1: {"tags": {"oneway": "yes"}, "nodes": [1, 2]}}
        warnings: list[str] = []
        info = rb.collect_way_info(roads, ways, {}, warnings)
        self.assertEqual(info[1]["directions"], {"forward"})
        self.assertTrue(any("OSM oneway=yes wins" in item for item in warnings))

    def test_ambiguous_reversed_oneway_fails_clearly(self):
        roads = {
            "features": [
                {
                    "properties": {
                        "osmid": [1, 2, 3],
                        "reversed": [False, True],
                        "oneway": True,
                    }
                }
            ]
        }
        ways = {
            1: {"tags": {}, "nodes": [1, 2]},
            2: {"tags": {}, "nodes": [2, 3]},
        }
        warnings: list[str] = []
        with self.assertRaisesRegex(rb.ValidationError, "cannot be established"):
            rb.collect_way_info(roads, ways, {}, warnings)
        self.assertTrue(any("feature_index=0" in item for item in warnings))


if __name__ == "__main__":
    unittest.main()
