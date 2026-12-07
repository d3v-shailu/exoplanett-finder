"""U4 discovery mode: score unvetted TCEs and publish a top-N candidate list.

The DR24 TCE catalog contains 4,630 rows whose disposition is ``UNK`` — TCEs
the vetting pipeline never classified. These are exactly the rows a discovery
search cares about. This module rebuilds the full 23-feature vector for those
rows (including the derived physics features), applies the *train-fitted*
preprocessing recorded in the feature report, scores them with the best
tabular model, and writes a ranked candidate list under outputs/metrics/.

This is a research artifact, not a classification claim: UNK rows never
contributed to training and carry no ground truth.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import numpy as np

from src.features.build_features import (
    _derive_physics_features,
    read_split,
)

LOGGER = logging.getLogger(__name__)
DEFAULT_RAW = Path("data/raw/tce/q1_q17_dr24_tce.csv")
DEFAULT_REPORT = Path("outputs/metrics/feature_report.json")
DEFAULT_BUNDLE = Path("models/best_tabular.joblib")
DEFAULT_CSV = Path("outputs/metrics/discovery_candidates.csv")
DEFAULT_MD = Path("outputs/metrics/discovery_candidates.md")
TOP_N = 50
UNSET_DISPOSITIONS = {"", "UNK", "UNVERIFIED", "UNKNOWN"}


def load_unvetted_rows(raw_path: Path = DEFAULT_RAW) -> list[dict[str, str]]:
    """Raw catalog rows with no human/autovetter disposition (the UNK set)."""
    if not raw_path.is_file():
        raise FileNotFoundError(f"Raw TCE catalog not found: {raw_path}")
    rows: list[dict[str, str]] = []
    with raw_path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(line for line in source if not line.startswith("#"))
        for row in reader:
            disposition = (row.get("av_training_set") or "").strip().upper()
            if disposition in UNSET_DISPOSITIONS:
                rows.append(row)
    if not rows:
        raise ValueError("No unvetted (UNK) TCE rows found in the catalog")
    return rows


def _transform_with_report(matrix: np.ndarray, columns: Sequence[str], metadata: Mapping[str, Any]) -> np.ndarray:
    """Apply the train-fitted median-impute + standardize transform exactly as
    recorded in the feature report (identical to FeaturePreprocessor.transform)."""
    preprocessing = metadata["preprocessing"]
    stats = np.array([float(preprocessing["imputer_statistics"][c]) for c in columns])
    mean = np.array([float(preprocessing["scaler_mean"][c]) for c in columns])
    scale = np.array([float(preprocessing["scaler_scale"][c]) for c in columns])
    imputed = np.where(np.isnan(matrix), stats, matrix)
    return (imputed - mean) / scale


def run_discovery(
    raw_path: Path = DEFAULT_RAW,
    feature_report_path: Path = DEFAULT_REPORT,
    bundle_path: Path = DEFAULT_BUNDLE,
    csv_path: Path = DEFAULT_CSV,
    md_path: Path = DEFAULT_MD,
    top_n: int = TOP_N,
) -> dict[str, Any]:
    """Score unvetted TCEs and write the ranked candidate list."""
    rows = load_unvetted_rows(raw_path)
    metadata = json.loads(feature_report_path.read_text(encoding="utf-8"))
    columns = list(metadata["feature_columns"])
    bundle = joblib.load(bundle_path)
    model = bundle["model"]
    bundle_columns = list(bundle.get("feature_columns", columns))
    if bundle_columns != columns:
        raise ValueError("Best-model bundle and feature report disagree on feature columns")

    derived = _derive_physics_features(rows)
    matrix, missing_counts, invalid_counts = _numeric_matrix(derived, columns)
    transformed = _transform_with_report(matrix, columns, metadata)

    probabilities = model.predict_proba(transformed)[:, 1]
    order = np.argsort(probabilities)[::-1][:top_n]
    candidates = []
    for i in order:
        row = derived[i]
        candidates.append({
            "kepid": row.get("kepid", ""),
            "tce_period": row.get("tce_period", ""),
            "tce_duration": row.get("tce_duration", ""),
            "tce_depth": row.get("tce_depth", ""),
            "tce_prad": row.get("tce_prad", ""),
            "tce_eqt": row.get("tce_eqt", ""),
            "probability": round(float(probabilities[i]), 6),
        })

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(candidates[0]))
        writer.writeheader()
        writer.writerows(candidates)

    score_summary = {
        "min": float(probabilities.min()),
        "median": float(np.median(probabilities)),
        "max": float(probabilities.max()),
        "above_0p5": int(np.sum(probabilities >= 0.5)),
    }
    report = {
        "mode": "discovery",
        "model": str(bundle_path),
        "unvetted_rows": len(rows),
        "quality": {
            "missing_values": missing_counts,
            "invalid_numeric_values": invalid_counts,
        },
        "probability_summary": score_summary,
        "candidates": candidates,
        "caveat": "UNK rows carry no ground truth; ranking reflects the model's "
                  "score only and must be followed up photometrically.",
    }
    with (csv_path.with_suffix(".json")).open("w", encoding="utf-8") as destination:
        json.dump(report, destination, indent=2, sort_keys=True)
        destination.write("\n")
    _write_markdown(report, md_path)
    LOGGER.info(
        "Discovery: %d unvetted TCEs scored; %d above 0.5; top candidate kepid %s (p=%.3f)",
        len(rows), score_summary["above_0p5"],
        candidates[0]["kepid"], candidates[0]["probability"],
    )
    return report


def _numeric_matrix(rows: list[dict[str, str]], columns: Sequence[str]) -> tuple[np.ndarray, dict[str, int], dict[str, int]]:
    """Same parsing contract as build_features._numeric_matrix."""
    from src.features.build_features import _numeric_matrix as _impl

    return _impl(rows, columns)


def _write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# U4 Discovery Mode — most planet-like unvetted TCEs",
        "",
        f"Scored {report['unvetted_rows']} unvetted (UNK) DR24 TCEs with the best tabular model.",
        "",
        f"- probability range: {report['probability_summary']['min']:.3f} – {report['probability_summary']['max']:.3f} "
        f"(median {report['probability_summary']['median']:.3f})",
        f"- candidates scoring >= 0.5: **{report['probability_summary']['above_0p5']}**",
        "",
        "## Top 20 candidates",
        "",
        "| kepid | period (d) | duration (h) | depth (ppm) | planet radius (R_E) | P(planet) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for c in report["candidates"][:20]:
        lines.append(
            f"| {c['kepid']} | {c['tce_period']} | {c['tce_duration']} | {c['tce_depth']} | "
            f"{c['tce_prad']} | {c['probability']:.4f} |"
        )
    lines += ["", "> " + report["caveat"], ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--feature-report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD)
    parser.add_argument("--top-n", type=int, default=TOP_N)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run_discovery(args.raw, args.feature_report, args.bundle, args.csv, args.md, args.top_n)
    except (OSError, ValueError, KeyError) as error:
        LOGGER.error("Discovery mode failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
