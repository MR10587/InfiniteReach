"""Road-width-aware flood analysis for the Blessem MVP.

This module is deliberately independent of ``analyze_roads.py``. It reads the
existing centerline analysis as its canonical input, preserves every original
property and centerline result, and writes only a separate GeoJSON output.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import rasterio
from rasterio.features import rasterize
from rasterio.windows import Window
from shapely.geometry import shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
RASTER_PATH = ROOT / "data" / "ortho_blessem_20210718_mask_v.01.24.tif"
ROADS_GEOJSON_PATH = ROOT / "outputs" / "roads.geojson"
ROADS_ANALYSIS_PATH = ROOT / "outputs" / "roads_analysis.geojson"
DEFAULT_OUTPUT_PATH = ROOT / "outputs" / "roads_width_analysis.geojson"

FALLBACK_TABLE_VERSION = "v1"

# Estimated total carriageway widths, in metres. These are assumptions, not
# measured widths, and are used only when no usable scalar tag exists.
FALLBACK_WIDTHS_V1 = {
    "motorway": 14.0,
    "motorway_link": 6.0,
    "primary": 11.0,
    "primary_link": 8.0,
    "secondary": 9.0,
    "secondary_link": 7.0,
    "tertiary": 8.0,
    "tertiary_link": 6.0,
    "residential": 7.0,
    "living_street": 5.0,
    "unclassified": 6.0,
}

# Estimated metres per lane by highway class, used with scalar positive
# integer lanes. Also assumptions, not measured widths.
LANE_WIDTHS_V1 = {
    "motorway": 3.75,
    "motorway_link": 3.5,
    "primary": 3.5,
    "primary_link": 3.5,
    "secondary": 3.5,
    "secondary_link": 3.5,
    "tertiary": 3.25,
    "tertiary_link": 3.25,
    "residential": 3.0,
    "living_street": 3.0,
    "unclassified": 3.0,
}

CLASS_PRECEDENCE = [
    "motorway",
    "motorway_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "residential",
    "living_street",
    "unclassified",
]

WIDTH_PROPERTIES = (
    "road_width_m",
    "width_source",
    "width_is_estimate",
    "width_confidence",
    "width_parse_reason",
    "width_fallback_table_version",
)

BUFFER_PROPERTIES = (
    "buffer_flooded_cells",
    "buffer_total_cells",
    "buffer_flooded_fraction",
    "buffer_flood_status",
)


class ValidationError(RuntimeError):
    """Raised when width-analysis inputs are invalid."""


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_number(value) -> tuple[float | None, str | None]:
    """Parse a scalar finite number; return (value, invalid_reason)."""
    if isinstance(value, bool):
        return None, "boolean"
    if isinstance(value, (list, tuple)):
        return None, "list-valued"
    if value is None:
        return None, "null"
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isfinite(number):
            return None, "non-finite"
        return number, None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, "empty"
        try:
            number = float(text)
        except ValueError:
            return None, "non-numeric"
        if not math.isfinite(number):
            return None, "non-finite"
        return number, None
    return None, f"unsupported type {type(value).__name__}"


def ordered_highway_classes(properties: dict) -> list[str]:
    raw = properties.get("highway")
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    return [name for name in CLASS_PRECEDENCE if name in values]


def resolve_width(properties: dict) -> dict:
    """Resolve width using the documented, conservative priority order."""
    reasons: list[str] = []

    for tag, source in (
        ("width:carriageway", "width_carriageway"),
        ("width", "width"),
    ):
        if tag not in properties:
            reasons.append(f"{tag} missing")
            continue
        raw = properties[tag]
        if isinstance(raw, (list, tuple)):
            reasons.append(f"{tag} list-valued {canonical(raw)}; ambiguous; ignored")
            continue
        number, invalid = parse_number(raw)
        if invalid:
            reasons.append(f"{tag}={canonical(raw)} invalid ({invalid}); ignored")
            continue
        if number <= 0:
            reasons.append(f"{tag}={canonical(raw)} non-positive; ignored")
            continue
        if number > 50:
            reasons.append(f"{tag}={canonical(raw)} implausibly large; ignored")
            continue
        reasons.append(f"used scalar {tag}={number:g}")
        return {
            "road_width_m": number,
            "width_source": source,
            "width_is_estimate": False,
            "width_confidence": "high",
            "width_parse_reason": "; ".join(reasons),
            "width_fallback_table_version": FALLBACK_TABLE_VERSION,
        }

    if "lanes" not in properties:
        reasons.append("lanes missing")
    else:
        raw_lanes = properties["lanes"]
        if isinstance(raw_lanes, (list, tuple)):
            reasons.append(f"lanes list-valued {canonical(raw_lanes)}; ambiguous; ignored")
        else:
            lanes, invalid = parse_number(raw_lanes)
            if invalid:
                reasons.append(f"lanes={canonical(raw_lanes)} invalid ({invalid}); ignored")
            elif lanes <= 0:
                reasons.append(f"lanes={canonical(raw_lanes)} non-positive; ignored")
            elif not lanes.is_integer():
                reasons.append(f"lanes={canonical(raw_lanes)} not an integer; ignored")
            else:
                classes = ordered_highway_classes(properties)
                lane_width = next(
                    (LANE_WIDTHS_V1[name] for name in classes if name in LANE_WIDTHS_V1),
                    None,
                )
                if lane_width is None:
                    reasons.append("lanes valid but no class-specific lane width; ignored")
                else:
                    estimate = int(lanes) * lane_width
                    class_name = next(name for name in classes if name in LANE_WIDTHS_V1)
                    reasons.append(
                        f"used scalar lanes={int(lanes)} * {class_name} "
                        f"lane estimate {lane_width:g}"
                    )
                    return {
                        "road_width_m": estimate,
                        "width_source": "lanes_estimate",
                        "width_is_estimate": True,
                        "width_confidence": "medium",
                        "width_parse_reason": "; ".join(reasons),
                        "width_fallback_table_version": FALLBACK_TABLE_VERSION,
                    }

    classes = ordered_highway_classes(properties)
    fallback = next(
        (FALLBACK_WIDTHS_V1[name] for name in classes if name in FALLBACK_WIDTHS_V1),
        None,
    )
    if fallback is not None:
        class_name = next(name for name in classes if name in FALLBACK_WIDTHS_V1)
        reasons.append(
            f"used {FALLBACK_TABLE_VERSION} {class_name} class fallback {fallback:g} (estimate)"
        )
        return {
            "road_width_m": fallback,
            "width_source": "highway_fallback",
            "width_is_estimate": True,
            "width_confidence": "low",
            "width_parse_reason": "; ".join(reasons),
            "width_fallback_table_version": FALLBACK_TABLE_VERSION,
        }

    reasons.append("no usable width source")
    return {
        "road_width_m": None,
        "width_source": "UNKNOWN_WIDTH",
        "width_is_estimate": False,
        "width_confidence": "none",
        "width_parse_reason": "; ".join(reasons),
        "width_fallback_table_version": FALLBACK_TABLE_VERSION,
    }


def buffer_geometry(feature: dict, width_m: float):
    """Build a dissolved half-width buffer around a LineString/MultiLineString."""
    geometry = shape(feature["geometry"])
    if geometry.geom_type == "LineString":
        lines = [geometry]
    elif geometry.geom_type == "MultiLineString":
        lines = list(geometry.geoms)
    else:
        return None

    buffers = []
    for line in lines:
        if line.length > 0:
            buffers.append(line.buffer(width_m / 2.0, cap_style=1, join_style=1))
    if not buffers:
        return None
    return unary_union(buffers) if len(buffers) > 1 else buffers[0]


def rasterize_buffer(src, geometry) -> tuple[int, int, float | None]:
    """Count valid covered cells and flooded covered cells for a buffer."""
    if geometry is None or geometry.is_empty:
        return 0, 0, None

    raw_window = src.window(*geometry.bounds)
    row_off = max(0, math.floor(raw_window.row_off))
    col_off = max(0, math.floor(raw_window.col_off))
    row_stop = min(src.height, math.ceil(raw_window.row_off + raw_window.height))
    col_stop = min(src.width, math.ceil(raw_window.col_off + raw_window.width))
    if row_stop <= row_off or col_stop <= col_off:
        return 0, 0, None

    window = Window(col_off, row_off, col_stop - col_off, row_stop - row_off)
    transform = src.window_transform(window)
    values = src.read(1, window=window)
    valid = src.dataset_mask(window=window).astype(bool)
    covered = rasterize(
        [(geometry, 1)],
        out_shape=values.shape,
        transform=transform,
        all_touched=False,
        fill=0,
        dtype="uint8",
    ).astype(bool)
    counted = covered & valid

    total = int(counted.sum())
    flooded = int(((values == 1) & counted).sum())
    fraction = flooded / total if total else None
    return flooded, total, fraction


def buffer_status(flooded: int, total: int) -> str:
    if flooded > 0:
        return "POTENTIALLY_AFFECTED"
    if total > 0:
        return "NO_FLOOD_DETECTED_ON_BUFFER"
    return "NO_VALID_RASTER_CELLS"


def undirected_geometry_key(feature: dict):
    geometry = feature["geometry"]
    if geometry["type"] == "LineString":
        lines = [tuple(tuple(point) for point in geometry["coordinates"])]
    elif geometry["type"] == "MultiLineString":
        lines = [
            tuple(tuple(point) for point in line)
            for line in geometry["coordinates"]
        ]
    else:
        return canonical(geometry)
    return tuple(sorted(min(line, line[::-1]) for line in lines))


def analyze_widths(
    raster_path: Path = RASTER_PATH,
    roads_analysis_path: Path = ROADS_ANALYSIS_PATH,
    progress: bool = True,
) -> dict:
    """Produce width-aware results without changing centerline results."""
    raster_path = resolve_path(raster_path)
    roads_analysis_path = resolve_path(roads_analysis_path)

    with roads_analysis_path.open(encoding="utf-8") as handle:
        baseline = json.load(handle)

    baseline_hash = sha256(roads_analysis_path)
    analyzed_features = []

    with rasterio.open(raster_path) as src:
        for index, feature in enumerate(baseline["features"]):
            properties = copy.deepcopy(feature.get("properties", {}))
            width = resolve_width(properties)

            for key, value in width.items():
                properties[key] = value

            if width["road_width_m"] is None:
                flooded, total, fraction = 0, 0, None
                status = "UNKNOWN_WIDTH"
            else:
                polygon = buffer_geometry(feature, width["road_width_m"])
                flooded, total, fraction = rasterize_buffer(src, polygon)
                status = buffer_status(flooded, total)

            properties["buffer_flooded_cells"] = flooded
            properties["buffer_total_cells"] = total
            properties["buffer_flooded_fraction"] = (
                round(fraction, 6) if fraction is not None else None
            )
            properties["buffer_flood_status"] = status

            analyzed_features.append(
                {
                    "type": feature["type"],
                    "geometry": copy.deepcopy(feature["geometry"]),
                    "properties": properties,
                }
            )

            if progress and (index + 1) % 100 == 0:
                print(f"Processed {index + 1} road features...")

    return {
        "type": "FeatureCollection",
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:EPSG::25832"},
        },
        "features": analyzed_features,
        "metadata": {
            "analysis": "road-width-aware flood exposure",
            "fallback_table_version": FALLBACK_TABLE_VERSION,
            "fallback_widths_m_estimates": dict(FALLBACK_WIDTHS_V1),
            "lane_widths_m_estimates": dict(LANE_WIDTHS_V1),
            "width_priority": [
                "scalar width:carriageway",
                "scalar width",
                "scalar positive integer lanes * class lane-width estimate",
                "documented highway-class fallback estimate",
                "UNKNOWN_WIDTH",
            ],
            "buffer_all_touched": False,
            "buffer_cap_style": "round",
            "buffer_join_style": "round",
            "crs": "EPSG:25832",
            "nodata_and_boundary_handling": (
                "Only valid raster cells inside the clipped per-feature window are counted."
            ),
            "roads_analysis_source": relative_path(roads_analysis_path),
            "roads_analysis_sha256": baseline_hash,
            "raster_source": relative_path(raster_path),
            "preserved_centerline_fields": [
                "flooded_samples",
                "total_samples",
                "flooded_fraction",
                "flood_status",
                "sample_interval_m",
            ],
            "note": (
                "Class and lanes widths are estimates. Flood cell share is a sampled "
                "indicator from a binary historical mask; it does not prove a road is "
                "closed, safe, unsafe, or passable."
            ),
        },
    }


def write_result(result: dict, output_path: str | Path) -> Path:
    output_path = resolve_path(output_path)
    protected = (ROADS_GEOJSON_PATH.resolve(), ROADS_ANALYSIS_PATH.resolve())
    if output_path.resolve() in protected:
        raise ValidationError("--output must not overwrite baseline road files")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return output_path


def summarize(document: dict) -> dict:
    features = document["features"]
    source_counts = Counter(
        feature["properties"]["width_source"] for feature in features
    )
    measured = sum(
        1
        for feature in features
        if not feature["properties"]["width_is_estimate"]
        and feature["properties"]["width_source"] != "UNKNOWN_WIDTH"
    )
    estimated = sum(
        1 for feature in features if feature["properties"]["width_is_estimate"]
    )
    unknown = sum(
        1
        for feature in features
        if feature["properties"]["width_source"] == "UNKNOWN_WIDTH"
    )

    centerline_affected = [
        feature
        for feature in features
        if feature["properties"].get("flood_status") == "POTENTIALLY_AFFECTED"
    ]
    buffer_affected = [
        feature
        for feature in features
        if feature["properties"].get("buffer_flood_status") == "POTENTIALLY_AFFECTED"
    ]

    return {
        "feature_count": len(features),
        "deduplicated_geometry_count": len(
            {undirected_geometry_key(feature) for feature in features}
        ),
        "centerline_affected_feature_count": len(centerline_affected),
        "centerline_affected_deduplicated_geometry_count": len(
            {undirected_geometry_key(feature) for feature in centerline_affected}
        ),
        "buffer_affected_feature_count": len(buffer_affected),
        "buffer_affected_deduplicated_geometry_count": len(
            {undirected_geometry_key(feature) for feature in buffer_affected}
        ),
        "width_source_counts_feature_level": dict(sorted(source_counts.items())),
        "measured_width_feature_count": measured,
        "estimated_width_feature_count": estimated,
        "unknown_width_feature_count": unknown,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Add road-width-aware buffer flood results while preserving centerline results."
        )
    )
    parser.add_argument(
        "--output",
        default="outputs/roads_width_analysis.geojson",
        help=(
            "separate output GeoJSON path; relative paths are repository-root-relative "
            "(default: outputs/roads_width_analysis.geojson)"
        ),
    )
    parser.add_argument(
        "--roads-analysis",
        default="outputs/roads_analysis.geojson",
        help="existing centerline analysis input (default: outputs/roads_analysis.geojson)",
    )
    parser.add_argument(
        "--raster",
        default="data/ortho_blessem_20210718_mask_v.01.24.tif",
        help="flood mask raster path",
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = analyze_widths(
            raster_path=args.raster,
            roads_analysis_path=args.roads_analysis,
        )
        output_path = write_result(result, args.output)
    except ValidationError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    summary = summarize(result)
    print("\n=== ROAD WIDTH ANALYSIS RESULTS ===")
    print(f"Feature-level analyzed features: {summary['feature_count']}")
    print(
        "Deduplicated geometry-level features: "
        f"{summary['deduplicated_geometry_count']}"
    )
    print(
        "Feature-level centerline potentially affected: "
        f"{summary['centerline_affected_feature_count']}"
    )
    print(
        "Deduplicated geometry-level centerline potentially affected: "
        f"{summary['centerline_affected_deduplicated_geometry_count']}"
    )
    print(
        "Feature-level buffer potentially affected: "
        f"{summary['buffer_affected_feature_count']}"
    )
    print(
        "Deduplicated geometry-level buffer potentially affected: "
        f"{summary['buffer_affected_deduplicated_geometry_count']}"
    )
    print("Feature-level width sources:")
    for source, count in summary["width_source_counts_feature_level"].items():
        print(f"  {source}: {count}")
    print(f"Measured-width features: {summary['measured_width_feature_count']}")
    print(f"Estimated-width features: {summary['estimated_width_feature_count']}")
    print(f"Unknown-width features: {summary['unknown_width_feature_count']}")
    print(f"Saved to: {output_path}")
    print(
        "Buffer flood share is a sampled binary-mask indicator, not proof of closure, "
        "safety, unsafety, or passability."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
