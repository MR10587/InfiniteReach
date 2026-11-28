"""Tests for configurable road centerline sampling."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "analyze_roads", ROOT / "scripts" / "analyze_roads.py"
)
ar = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ar)


class AnalyzeRoadsTests(unittest.TestCase):
    def test_cli_defaults(self):
        args = ar.build_parser().parse_args([])
        self.assertEqual(args.sample_interval, 0.25)
        self.assertEqual(args.output, "outputs/roads_analysis.geojson")
        self.assertEqual(ar.resolve_path(args.output), ar.DEFAULT_OUTPUT_PATH)

    def test_relative_output_resolves_from_repo_root(self):
        self.assertEqual(
            ar.resolve_path("outputs/experiments/run/analysis.geojson"),
            ROOT / "outputs" / "experiments" / "run" / "analysis.geojson",
        )

    def test_invalid_sample_interval_rejected(self):
        for value in (0, -1, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(ar.ValidationError):
                    ar.validate_sample_interval(value)

    def test_sampling_formula_and_interval_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            raster_path = folder / "mask.tif"
            roads_path = folder / "roads.geojson"

            mask = np.zeros((4, 4), dtype="uint8")
            mask[1] = [1, 0, 1, 0]
            transform = from_origin(0, 4, 1, 1)
            with rasterio.open(
                raster_path,
                "w",
                driver="GTiff",
                height=4,
                width=4,
                count=1,
                dtype="uint8",
                transform=transform,
                crs="EPSG:25832",
            ) as dataset:
                dataset.write(mask, 1)

            roads = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"osmid": [1], "length": 3.0},
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[0.5, 2.5], [3.5, 2.5]],
                        },
                    }
                ],
            }
            roads_path.write_text(json.dumps(roads), encoding="utf-8")

            result = ar.analyze_roads(
                sample_interval=1.0,
                roads_path=roads_path,
                raster_path=raster_path,
                progress=False,
            )

            self.assertEqual(result["metadata"]["sample_interval_m"], 1.0)
            self.assertEqual(len(result["features"]), 1)
            props = result["features"][0]["properties"]
            self.assertEqual(props["total_samples"], 4)
            self.assertEqual(props["flooded_samples"], 2)
            self.assertEqual(props["flooded_fraction"], 0.5)
            self.assertEqual(props["flood_status"], "POTENTIALLY_AFFECTED")
            self.assertEqual(props["sample_interval_m"], 1.0)

    def test_write_result_creates_parent_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "run" / "analysis.geojson"
            written = ar.write_result({"type": "FeatureCollection", "features": []}, target)
            self.assertEqual(written, target)
            self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
