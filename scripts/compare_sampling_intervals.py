"""Compare road flood analysis at 0.25 m and 0.10 m centerline sampling.

The comparison runs the real ``analyze_roads.py`` CLI twice into separate
experiment directories, verifies that the baseline analysis file is untouched,
and writes a JSON report with feature/status counts and changed features.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
ANALYZER = HERE / "analyze_roads.py"
DEFAULT_OUTPUT_DIR = ROOT / "outputs" / "sampling_experiment"
BASELINE_PATH = ROOT / "outputs" / "roads_analysis.geojson"
INTERVALS = (0.25, 0.10)


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def relative_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_analysis(sample_interval: float, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ANALYZER),
            "--sample-interval",
            str(sample_interval),
            "--output",
            str(output_path),
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    lines = completed.stdout.strip().splitlines()
    print(f"--- interval {sample_interval} m ---")
    for line in lines[-5:]:
        print(line)


def load_document(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def feature_key(feature: dict):
    osmid = feature["properties"]["osmid"]
    ids = tuple(osmid) if isinstance(osmid, (list, tuple)) else (osmid,)
    geometry = json.dumps(feature["geometry"], sort_keys=True)
    return ids, geometry


def status_of(feature: dict) -> str:
    return feature["properties"]["flood_status"]


def fraction_of(feature: dict) -> float:
    return feature["properties"]["flooded_fraction"]


def summarize(document: dict) -> dict:
    features = document["features"]
    return {
        "total_analyzed_features": len(features),
        "potentially_affected_features": sum(
            1 for feature in features if status_of(feature) == "POTENTIALLY_AFFECTED"
        ),
        "sample_interval_m": document.get("metadata", {}).get("sample_interval_m"),
    }


def without_interval_metadata(document: dict) -> str:
    """Canonical form for checking that 0.25 m output still equals the baseline."""
    features = []
    for feature in document["features"]:
        props = {
            key: value
            for key, value in feature["properties"].items()
            if key != "sample_interval_m"
        }
        features.append(
            {
                "type": feature["type"],
                "geometry": feature["geometry"],
                "properties": props,
            }
        )
    comparable = {"type": document["type"], "features": features}
    return json.dumps(comparable, sort_keys=True)


def compare(coarse: dict, dense: dict) -> dict:
    coarse_by_key = {feature_key(feature): feature for feature in coarse["features"]}
    dense_by_key = {feature_key(feature): feature for feature in dense["features"]}
    common = set(coarse_by_key) & set(dense_by_key)

    status_changes = []
    fraction_changes = []
    sample_count_changes = []

    for key in common:
        before = coarse_by_key[key]
        after = dense_by_key[key]
        before_props = before["properties"]
        after_props = after["properties"]

        if status_of(before) != status_of(after):
            status_changes.append(
                {
                    "osmid": list(key[0]) if len(key[0]) > 1 else key[0][0],
                    "status_0_25": status_of(before),
                    "status_0_10": status_of(after),
                    "flooded_fraction_0_25": fraction_of(before),
                    "flooded_fraction_0_10": fraction_of(after),
                    "flooded_samples_0_25": before_props["flooded_samples"],
                    "flooded_samples_0_10": after_props["flooded_samples"],
                    "total_samples_0_25": before_props["total_samples"],
                    "total_samples_0_10": after_props["total_samples"],
                }
            )
        if fraction_of(before) != fraction_of(after):
            fraction_changes.append(
                {
                    "osmid": list(key[0]) if len(key[0]) > 1 else key[0][0],
                    "fraction_0_25": fraction_of(before),
                    "fraction_0_10": fraction_of(after),
                }
            )
        if before_props["total_samples"] != after_props["total_samples"]:
            sample_count_changes.append(
                {
                    "osmid": list(key[0]) if len(key[0]) > 1 else key[0][0],
                    "total_samples_0_25": before_props["total_samples"],
                    "total_samples_0_10": after_props["total_samples"],
                }
            )

    status_changes.sort(key=lambda item: str(item["osmid"]))
    fraction_changes.sort(key=lambda item: str(item["osmid"]))
    sample_count_changes.sort(key=lambda item: str(item["osmid"]))

    return {
        "features_compared": len(common),
        "features_only_in_0_25": len(set(coarse_by_key) - set(dense_by_key)),
        "features_only_in_0_10": len(set(dense_by_key) - set(coarse_by_key)),
        "flood_status_changed_feature_count": len(status_changes),
        "newly_potentially_affected": sum(
            1
            for item in status_changes
            if item["status_0_25"] != "POTENTIALLY_AFFECTED"
            and item["status_0_10"] == "POTENTIALLY_AFFECTED"
        ),
        "no_longer_potentially_affected": sum(
            1
            for item in status_changes
            if item["status_0_25"] == "POTENTIALLY_AFFECTED"
            and item["status_0_10"] != "POTENTIALLY_AFFECTED"
        ),
        "flooded_fraction_changed_feature_count": len(fraction_changes),
        "total_samples_changed_feature_count": len(sample_count_changes),
        "changed_features": status_changes,
        "fraction_changes": fraction_changes,
        "sample_count_changes": sample_count_changes,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        default="outputs/sampling_experiment",
        help="directory for experiment outputs (default: outputs/sampling_experiment/)",
    )
    parser.add_argument(
        "--baseline",
        default="outputs/roads_analysis.geojson",
        help="baseline analysis file to verify as untouched",
    )
    args = parser.parse_args(argv)

    output_dir = resolve_path(args.output_dir)
    baseline_path = resolve_path(args.baseline)
    output_dir.mkdir(parents=True, exist_ok=True)

    baseline_hash_before = sha256(baseline_path)

    run_paths = {}
    documents = {}
    for interval in INTERVALS:
        run_path = output_dir / f"interval_{interval:.2f}" / "roads_analysis.geojson"
        run_analysis(interval, run_path)
        run_paths[interval] = run_path
        documents[interval] = load_document(run_path)

    baseline_hash_after = sha256(baseline_path)
    if baseline_hash_after != baseline_hash_before:
        raise RuntimeError("Baseline roads_analysis.geojson changed during the experiment")

    baseline_document = load_document(baseline_path)
    comparison = compare(documents[0.25], documents[0.10])

    report = {
        "sample_intervals_m": list(INTERVALS),
        "generated_outputs": {
            "0.25": relative_path(run_paths[0.25]),
            "0.10": relative_path(run_paths[0.10]),
        },
        "total_analyzed_road_features": {
            "0.25": summarize(documents[0.25])["total_analyzed_features"],
            "0.10": summarize(documents[0.10])["total_analyzed_features"],
        },
        "potentially_affected_feature_count": {
            "0.25": summarize(documents[0.25])["potentially_affected_features"],
            "0.10": summarize(documents[0.10])["potentially_affected_features"],
        },
        "flood_status_changed_feature_count": comparison[
            "flood_status_changed_feature_count"
        ],
        "runs": {
            "0.25": summarize(documents[0.25]),
            "0.10": summarize(documents[0.10]),
        },
        "comparison": comparison,
        "baseline": {
            "path": relative_path(baseline_path),
            "sha256_before": baseline_hash_before,
            "sha256_after": baseline_hash_after,
            "unchanged": baseline_hash_before == baseline_hash_after,
            "matches_0_25_experiment_ignoring_interval_metadata": (
                without_interval_metadata(baseline_document)
                == without_interval_metadata(documents[0.25])
            ),
        },
        "note": (
            "Flooded fraction is the share of sampled centerline points in flood class 1; "
            "it is not confirmed flooded road length or proof of road safety/passability."
        ),
    }

    report_path = output_dir / "sampling_comparison.json"
    with report_path.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)

    print("\n=== SAMPLING COMPARISON ===")
    print(f"0.25 m analyzed features: {report['total_analyzed_road_features']['0.25']}")
    print(f"0.10 m analyzed features: {report['total_analyzed_road_features']['0.10']}")
    print(
        "0.25 m potentially affected: "
        f"{report['potentially_affected_feature_count']['0.25']}"
    )
    print(
        "0.10 m potentially affected: "
        f"{report['potentially_affected_feature_count']['0.10']}"
    )
    print(
        "Features with changed flood_status: "
        f"{report['flood_status_changed_feature_count']}"
    )
    print(f"Baseline unchanged: {report['baseline']['unchanged']}")
    print(f"Saved report: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
