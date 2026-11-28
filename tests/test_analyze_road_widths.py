"""Tests for road-width-aware flood analysis."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "analyze_road_widths", ROOT / "scripts" / "analyze_road_widths.py"
)
arw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(arw)


def write_raster(path, array, nodata=None):
    transform = from_origin(0, array.shape[0], 1, 1)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=array.shape[0],
        width=array.shape[1],
        count=1,
        dtype=array.dtype,
        transform=transform,
        crs="EPSG:25832",
        nodata=nodata,
    ) as dataset:
        dataset.write(array, 1)


def line_feature(properties=None, coords=None):
    return {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": coords or [[0.5, 2.5], [3.5, 2.5]],
        },
        "properties": properties or {"osmid": [1], "highway": "residential"},
    }


def baseline_document(features):
    return {"type": "FeatureCollection", "features": features}


class AnalyzeRoadWidthsTests(unittest.TestCase):
    def test_cli_default_output(self):
        args = arw.build_parser().parse_args([])
        self.assertEqual(args.output, "outputs/roads_width_analysis.geojson")
        self.assertEqual(
            arw.resolve_path(args.output), arw.DEFAULT_OUTPUT_PATH
        )

    def test_valid_scalar_width_parsing(self):
        result = arw.resolve_width(
            {"highway": "residential", "width": "6", "lanes": "2"}
        )
        self.assertEqual(result["road_width_m"], 6.0)
        self.assertEqual(result["width_source"], "width")
        self.assertFalse(result["width_is_estimate"])
        self.assertEqual(result["width_confidence"], "high")
        self.assertEqual(result["width_fallback_table_version"], "v1")
        self.assertIn("used scalar width=6", result["width_parse_reason"])

    def test_width_carriageway_priority(self):
        result = arw.resolve_width(
            {
                "highway": "residential",
                "width": "10",
                "width:carriageway": "5.5",
            }
        )
        self.assertEqual(result["road_width_m"], 5.5)
        self.assertEqual(result["width_source"], "width_carriageway")
        self.assertIn("used scalar width:carriageway=5.5", result["width_parse_reason"])
        self.assertNotIn("used scalar width=", result["width_parse_reason"])

    def test_invalid_and_list_valued_tags(self):
        list_width = arw.resolve_width(
            {
                "highway": "residential",
                "width": ["4", "5"],
                "lanes": "2",
            }
        )
        self.assertEqual(list_width["width_source"], "lanes_estimate")
        self.assertEqual(list_width["road_width_m"], 6.0)
        self.assertIn("width list-valued", list_width["width_parse_reason"])
        self.assertIn("ambiguous; ignored", list_width["width_parse_reason"])

        invalid_width = arw.resolve_width(
            {"highway": "residential", "width": "abc", "lanes": "2"}
        )
        self.assertEqual(invalid_width["width_source"], "lanes_estimate")
        self.assertIn("invalid (non-numeric)", invalid_width["width_parse_reason"])

        zero_width = arw.resolve_width(
            {"highway": "residential", "width": 0, "lanes": "2"}
        )
        self.assertEqual(zero_width["width_source"], "lanes_estimate")
        self.assertIn("non-positive", zero_width["width_parse_reason"])

        all_lists = arw.resolve_width(
            {
                "highway": "residential",
                "width": ["4", "5"],
                "lanes": ["2", "3"],
            }
        )
        self.assertEqual(all_lists["width_source"], "highway_fallback")
        self.assertEqual(all_lists["road_width_m"], 7.0)
        self.assertIn("lanes list-valued", all_lists["width_parse_reason"])

    def test_lanes_based_estimates(self):
        result = arw.resolve_width(
            {"highway": "secondary", "lanes": "3"}
        )
        self.assertEqual(result["road_width_m"], 10.5)
        self.assertEqual(result["width_source"], "lanes_estimate")
        self.assertTrue(result["width_is_estimate"])
        self.assertEqual(result["width_confidence"], "medium")
        self.assertIn("secondary lane estimate 3.5", result["width_parse_reason"])

        composite = arw.resolve_width(
            {"highway": ["motorway_link", "motorway"], "lanes": 2}
        )
        self.assertEqual(composite["road_width_m"], 7.5)
        self.assertIn("motorway lane estimate 3.75", composite["width_parse_reason"])

    def test_highway_fallback(self):
        result = arw.resolve_width({"highway": "living_street"})
        self.assertEqual(result["road_width_m"], 5.0)
        self.assertEqual(result["width_source"], "highway_fallback")
        self.assertTrue(result["width_is_estimate"])
        self.assertEqual(result["width_confidence"], "low")
        self.assertIn("v1 living_street class fallback 5", result["width_parse_reason"])

    def test_unknown_width(self):
        result = arw.resolve_width({"highway": "service"})
        self.assertIsNone(result["road_width_m"])
        self.assertEqual(result["width_source"], "UNKNOWN_WIDTH")
        self.assertFalse(result["width_is_estimate"])
        self.assertEqual(result["width_confidence"], "none")
        self.assertIn("no usable width source", result["width_parse_reason"])

    def test_buffer_geometry(self):
        feature = line_feature({"highway": "residential"})
        polygon = arw.buffer_geometry(feature, 2.0)
        self.assertIsNotNone(polygon)
        self.assertTrue(polygon.contains(box(1.9, 1.9, 2.1, 2.1)))
        self.assertFalse(polygon.contains(box(1.9, 4.9, 2.1, 5.1)))

    def test_rasterization_and_flood_fraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            raster_path = Path(tmp) / "mask.tif"
            array = np.zeros((4, 4), dtype="int16")
            array[1, 0] = 1
            write_raster(raster_path, array)

            feature = line_feature(
                {"highway": "residential", "width": "0.0002"},
                coords=[[0.5, 2.5], [0.5001, 2.5]],
            )
            polygon = arw.buffer_geometry(feature, 0.0002)
            with rasterio.open(raster_path) as src:
                flooded, total, fraction = arw.rasterize_buffer(src, polygon)

            self.assertEqual(total, 1)
            self.assertEqual(flooded, 1)
            self.assertEqual(fraction, 1.0)

    def test_nodata_and_raster_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            raster_path = Path(tmp) / "mask.tif"
            array = np.ones((4, 4), dtype="int16")
            array[0, 0] = -9999
            array[1, 1] = 0
            write_raster(raster_path, array, nodata=-9999)

            polygon = box(-2, -2, 6, 6)
            with rasterio.open(raster_path) as src:
                flooded, total, fraction = arw.rasterize_buffer(src, polygon)

            self.assertEqual(total, 15)
            self.assertEqual(flooded, 14)
            self.assertAlmostEqual(fraction, 14 / 15)

    def test_window_offsets_use_row_and_column_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            raster_path = Path(tmp) / "mask.tif"
            array = np.zeros((10, 10), dtype="int16")
            array[6, 8] = 1
            write_raster(raster_path, array)

            polygon = box(8, 3, 9, 4)
            with rasterio.open(raster_path) as src:
                flooded, total, fraction = arw.rasterize_buffer(src, polygon)

            self.assertEqual(total, 1)
            self.assertEqual(flooded, 1)
            self.assertEqual(fraction, 1.0)

    def test_metadata_and_output_preservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            raster_path = folder / "mask.tif"
            baseline_path = folder / "roads_analysis.geojson"
            output_path = folder / "nested" / "roads_width_analysis.geojson"

            write_raster(raster_path, np.zeros((4, 4), dtype="int16"))
            baseline_feature = line_feature(
                {
                    "osmid": [1],
                    "highway": "residential",
                    "width": "6",
                    "lanes": "2",
                    "flooded_samples": 0,
                    "total_samples": 4,
                    "flooded_fraction": 0.0,
                    "flood_status": "NO_FLOOD_DETECTED_ON_CENTERLINE",
                    "sample_interval_m": 0.25,
                }
            )
            baseline_path.write_text(
                json.dumps(baseline_document([baseline_feature])), encoding="utf-8"
            )
            baseline_hash = hashlib.sha256(baseline_path.read_bytes()).hexdigest()

            result = arw.analyze_widths(
                raster_path=raster_path,
                roads_analysis_path=baseline_path,
                progress=False,
            )
            written = arw.write_result(result, output_path)

            self.assertEqual(written, output_path)
            self.assertTrue(output_path.is_file())
            self.assertEqual(
                hashlib.sha256(baseline_path.read_bytes()).hexdigest(), baseline_hash
            )

            output = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(
                output["crs"]["properties"]["name"], "urn:ogc:def:crs:EPSG::25832"
            )
            self.assertEqual(output["metadata"]["fallback_table_version"], "v1")
            self.assertFalse(output["metadata"]["buffer_all_touched"])

            props = output["features"][0]["properties"]
            original = baseline_feature["properties"]
            for key, value in original.items():
                self.assertEqual(props[key], value)
            for key in arw.WIDTH_PROPERTIES + arw.BUFFER_PROPERTIES:
                self.assertIn(key, props)
            self.assertEqual(props["road_width_m"], 6.0)
            self.assertEqual(props["width_fallback_table_version"], "v1")
            self.assertEqual(props["buffer_flood_status"], "NO_FLOOD_DETECTED_ON_BUFFER")

    def test_write_result_refuses_baseline_files(self):
        for path in (
            ROOT / "outputs" / "roads.geojson",
            ROOT / "outputs" / "roads_analysis.geojson",
        ):
            with self.subTest(path=path.name):
                with self.assertRaisesRegex(arw.ValidationError, "must not overwrite"):
                    arw.write_result(
                        {"type": "FeatureCollection", "features": []}, path
                    )


if __name__ == "__main__":
    unittest.main()
