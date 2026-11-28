"""Controlled comparison of centerline and road-width-aware flood analysis.

Runs the width analyzer into a separate experiment directory, verifies that the
baseline files are untouched, and writes a JSON report with feature-level and
deduplicated geometry-level statistics.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
WIDTH_ANALYZER = HERE / "analyze_road_widths.py"
DEFAULT_OUTPUT_DIR = ROOT / "outputs" / "width_experiment"
ROADS_PATH = ROOT / "outputs" / "roads.geojson"
CENTERLINE_PATH = ROOT / "outputs" / "roads_analysis.geojson"

SPEC = importlib.util.spec_from_file_location(
    "analyze_road_widths", WIDTH_ANALYZER
)
arw = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(arw)


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def load_document(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def run_width_analysis(output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-B",
                str(WIDTH_ANALYZER),
                "--output",
                str(output_path),
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError(
            "Width analyzer failed."
            f"\nstdout:\n{error.stdout}\nstderr:\n{error.stderr}"
        ) from error
    for line in completed.stdout.strip().splitlines()[-14:]:
        print(line)


def status_compare(centerline: dict, width: dict) -> dict:
    changed = []
    label_changed = 0
    for index, (before, after) in enumerate(
        zip(centerline["features"], width["features"])
    ):
        old_status = before["properties"]["flood_status"]
        new_status = after["properties"]["buffer_flood_status"]
        if old_status != new_status:
            label_changed += 1
        old_affected = old_status == "POTENTIALLY_AFFECTED"
        new_affected = new_status == "POTENTIALLY_AFFECTED"
        if old_affected != new_affected:
            changed.append(
                {
                    "index": index,
                    "osmid": before["properties"].get("osmid"),
                    "centerline_status": old_status,
                    "buffer_status": new_status,
                    "centerline_flooded_fraction": before["properties"][
                        "flooded_fraction"
                    ],
                    "buffer_flooded_fraction": after["properties"][
                        "buffer_flooded_fraction"
                    ],
                }
            )

    centerline_geometries = {
        arw.undirected_geometry_key(feature)
        for feature in centerline["features"]
        if feature["properties"]["flood_status"] == "POTENTIALLY_AFFECTED"
    }
    buffer_geometries = {
        arw.undirected_geometry_key(feature)
        for feature in width["features"]
        if feature["properties"]["buffer_flood_status"] == "POTENTIALLY_AFFECTED"
    }

    return {
        "feature_level_status_label_changed_count": label_changed,
        "feature_level_affected_classification_changed_count": len(changed),
        "feature_level_newly_affected_by_buffer": sum(
            1
            for item in changed
            if item["buffer_status"] == "POTENTIALLY_AFFECTED"
        ),
        "feature_level_no_longer_affected_by_buffer": sum(
            1
            for item in changed
            if item["centerline_status"] == "POTENTIALLY_AFFECTED"
        ),
        "deduplicated_geometry_level_centerline_affected": len(centerline_geometries),
        "deduplicated_geometry_level_buffer_affected": len(buffer_geometries),
        "deduplicated_geometry_level_newly_affected_by_buffer": len(
            buffer_geometries - centerline_geometries
        ),
        "deduplicated_geometry_level_no_longer_affected_by_buffer": len(
            centerline_geometries - buffer_geometries
        ),
        "changed_features": changed,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        default="outputs/width_experiment",
        help="directory for experiment outputs (default: outputs/width_experiment/)",
    )
    args = parser.parse_args(argv)

    output_dir = resolve_path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    hashes_before = {
        "roads_geojson": arw.sha256(ROADS_PATH),
        "centerline_analysis": arw.sha256(CENTERLINE_PATH),
    }

    width_output = output_dir / "roads_width_analysis.geojson"
    run_width_analysis(width_output)

    hashes_after = {
        "roads_geojson": arw.sha256(ROADS_PATH),
        "centerline_analysis": arw.sha256(CENTERLINE_PATH),
    }
    if hashes_before != hashes_after:
        raise RuntimeError("A baseline file changed during the width experiment")

    centerline = load_document(CENTERLINE_PATH)
    width = load_document(width_output)
    summary = arw.summarize(width)
    status = status_compare(centerline, width)

    report = {
        "generated_outputs": {
            "width_analysis": relative_path(width_output),
        },
        "baseline_hashes": {
            "roads_geojson": {
                "before": hashes_before["roads_geojson"],
                "after": hashes_after["roads_geojson"],
                "unchanged": (
                    hashes_before["roads_geojson"] == hashes_after["roads_geojson"]
                ),
            },
            "centerline_analysis": {
                "before": hashes_before["centerline_analysis"],
                "after": hashes_after["centerline_analysis"],
                "unchanged": (
                    hashes_before["centerline_analysis"]
                    == hashes_after["centerline_analysis"]
                ),
            },
        },
        "feature_level": {
            "centerline_features": len(centerline["features"]),
            "width_features": summary["feature_count"],
            "centerline_potentially_affected": summary[
                "centerline_affected_feature_count"
            ],
            "buffer_potentially_affected": summary["buffer_affected_feature_count"],
            "measured_width_features": summary["measured_width_feature_count"],
            "estimated_width_features": summary["estimated_width_feature_count"],
            "unknown_width_features": summary["unknown_width_feature_count"],
        },
        "deduplicated_geometry_level": {
            "centerline_geometries": summary["deduplicated_geometry_count"],
            "width_geometries": summary["deduplicated_geometry_count"],
            "centerline_potentially_affected": summary[
                "centerline_affected_deduplicated_geometry_count"
            ],
            "buffer_potentially_affected": summary[
                "buffer_affected_deduplicated_geometry_count"
            ],
        },
        "width_source_counts_feature_level": summary[
            "width_source_counts_feature_level"
        ],
        "status_comparison": status,
        "metadata": width["metadata"],
        "note": (
            "Widths from lanes and highway class are estimates. Buffer flood share "
            "comes from a binary historical mask; it does not prove a road is closed, "
            "safe, unsafe, or passable."
        ),
    }

    report_path = output_dir / "width_comparison.json"
    with report_path.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)

    print("\n=== WIDTH EXPERIMENT SUMMARY ===")
    print(f"Feature-level width sources: {report['width_source_counts_feature_level']}")
    print(
        "Feature-level measured / estimated / unknown: "
        f"{report['feature_level']['measured_width_features']} / "
        f"{report['feature_level']['estimated_width_features']} / "
        f"{report['feature_level']['unknown_width_features']}"
    )
    print(
        "Feature-level centerline affected / buffer affected: "
        f"{report['feature_level']['centerline_potentially_affected']} / "
        f"{report['feature_level']['buffer_potentially_affected']}"
    )
    print(
        "Deduplicated geometry-level centerline affected / buffer affected: "
        f"{report['deduplicated_geometry_level']['centerline_potentially_affected']} / "
        f"{report['deduplicated_geometry_level']['buffer_potentially_affected']}"
    )
    print(
        "Baseline hashes unchanged: "
        f"{report['baseline_hashes']['roads_geojson']['unchanged'] and report['baseline_hashes']['centerline_analysis']['unchanged']}"
    )
    print(f"Saved report: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
