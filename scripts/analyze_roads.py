"""Analyze flood-mask exposure along road centerlines."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import rasterio
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
RASTER_PATH = ROOT / "data" / "ortho_blessem_20210718_mask_v.01.24.tif"
ROADS_PATH = ROOT / "outputs" / "roads.geojson"
DEFAULT_OUTPUT_PATH = ROOT / "outputs" / "roads_analysis.geojson"
DEFAULT_SAMPLE_INTERVAL = 0.25


class ValidationError(RuntimeError):
    """Raised when an analysis argument is invalid."""


def resolve_path(value: str | Path) -> Path:
    """Resolve relative paths from the repository root."""
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def validate_sample_interval(value: float) -> None:
    if not math.isfinite(value) or value <= 0:
        raise ValidationError("--sample-interval must be a positive finite number")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sample road centerlines against the Blessem flood mask."
    )
    parser.add_argument(
        "--sample-interval",
        type=float,
        default=DEFAULT_SAMPLE_INTERVAL,
        help="centerline sampling interval in metres (default: 0.25)",
    )
    parser.add_argument(
        "--output",
        default="outputs/roads_analysis.geojson",
        help=(
            "output GeoJSON path; relative paths are repository-root-relative "
            "(default: outputs/roads_analysis.geojson)"
        ),
    )
    return parser


def sample_line(line, sample_interval: float, bounds):
    """Yield in-bounds points at the configured normalized intervals."""
    steps = max(1, math.ceil(line.length / sample_interval))
    for i in range(steps + 1):
        point = line.interpolate(i / steps, normalized=True)
        x, y = point.x, point.y
        if (
            bounds.left <= x <= bounds.right
            and bounds.bottom <= y <= bounds.top
        ):
            yield (x, y)


def analyze_roads(
    sample_interval: float = DEFAULT_SAMPLE_INTERVAL,
    roads_path: Path = ROADS_PATH,
    raster_path: Path = RASTER_PATH,
    progress: bool = True,
) -> dict:
    """Run the existing sampling and flood-fraction analysis."""
    validate_sample_interval(sample_interval)
    roads_path = resolve_path(roads_path)
    raster_path = resolve_path(raster_path)

    with rasterio.open(raster_path) as src:
        bounds = src.bounds

        with roads_path.open(encoding="utf-8") as file:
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
                coordinates.extend(sample_line(line, sample_interval, bounds))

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
            properties["sample_interval_m"] = sample_interval

            analyzed_features.append(
                {
                    "type": "Feature",
                    "geometry": feature["geometry"],
                    "properties": properties,
                }
            )

            if progress and (index + 1) % 100 == 0:
                print(f"Processed {index + 1} road features...")

    return {
        "type": "FeatureCollection",
        "features": analyzed_features,
        "metadata": {
            "sample_interval_m": sample_interval,
            "roads_source": relative_path(roads_path),
            "raster_source": relative_path(raster_path),
        },
    }


def write_result(result: dict, output_path: str | Path) -> Path:
    output_path = resolve_path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(result, file)
    return output_path


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        validate_sample_interval(args.sample_interval)
    except ValidationError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    result = analyze_roads(sample_interval=args.sample_interval)
    output_path = write_result(result, args.output)

    affected = sum(
        1
        for feature in result["features"]
        if feature["properties"]["flood_status"] == "POTENTIALLY_AFFECTED"
    )

    print("\n=== ANALYSIS RESULTS ===")
    print(f"Sample interval: {args.sample_interval} m")
    print(f"Total analyzed roads: {len(result['features'])}")
    print(f"Potentially affected roads: {affected}")
    print(f"Other roads: {len(result['features']) - affected}")
    print(f"Saved to: {output_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
