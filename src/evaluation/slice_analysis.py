"""Slice analysis: model metrics broken down by physically meaningful bins.

U4 deliverable: metrics (ROC-AUC, AP, accuracy at the operating threshold)
per bin of orbital period, transit depth, and stellar radius, computed on the
untouched test split using its already-written predictions. Raw values come
from the split CSVs (row order identical to the feature and prediction CSVs).

Stellar magnitude is not part of the DR24 TCE table we ingest, so stellar
radius (tce_sradius) stands in for the stellar-property slice; the report
notes this.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any, Sequence

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

LOGGER = logging.getLogger(__name__)
DEFAULT_SPLITS_DIR = Path("data/processed")
DEFAULT_PREDICTIONS = Path("outputs/predictions/test_predictions.csv")
DEFAULT_JSON = Path("outputs/metrics/slice_report.json")
DEFAULT_MD = Path("outputs/metrics/slice_report.md")

SLICES: dict[str, tuple[str, list[float]]] = {
    "orbital_period_days": ("tce_period", [0.0, 1.0, 5.0, 20.0, 100.0, float("inf")]),
    "transit_depth_ppm": ("tce_depth", [0.0, 100.0, 500.0, 2000.0, 10000.0, float("inf")]),
    "stellar_radius_rsun": ("tce_sradius", [0.0, 0.9, 1.5, 3.0, float("inf")]),
}


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required CSV not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        return [dict(row) for row in csv.DictReader(source)]


def _bin_label(value: float, edges: Sequence[float]) -> str:
    for lo, hi in zip(edges[:-1], edges[1:]):
        if lo <= value < hi:
            hi_text = "+" if hi == float("inf") else f" – {hi:g}"
            return f"{lo:g}{hi_text}"
    return "unknown"


def _metrics(target: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, Any]:
    predictions = (probabilities >= threshold).astype(int)
    out: dict[str, Any] = {
        "rows": int(target.size),
        "positives": int(target.sum()),
        "prevalence": float(target.mean()) if target.size else None,
        "accuracy_at_threshold": float((predictions == target).mean()) if target.size else None,
        "recall_at_threshold": (
            float(np.sum((target == 1) & (predictions == 1)) / max(np.sum(target == 1), 1))
            if target.size else None
        ),
    }
    if target.size and len(set(target.tolist())) == 2:
        out["roc_auc"] = float(roc_auc_score(target, probabilities))
        out["average_precision"] = float(average_precision_score(target, probabilities))
    return out


def run_slice_analysis(
    splits_dir: Path = DEFAULT_SPLITS_DIR,
    predictions_path: Path = DEFAULT_PREDICTIONS,
    json_path: Path = DEFAULT_JSON,
    md_path: Path = DEFAULT_MD,
) -> dict[str, Any]:
    """Compute per-bin metrics on the test split and persist the report."""
    raw_rows = _read_csv(splits_dir / "test.csv")
    prediction_rows = _read_csv(predictions_path)
    if len(raw_rows) != len(prediction_rows):
        raise ValueError(
            f"Test rows ({len(raw_rows)}) != prediction rows ({len(prediction_rows)}); "
            "reports must describe the same split"
        )
    target = np.array([int(r["label"]) for r in prediction_rows], dtype=np.int8)
    probabilities = np.array([float(r["predicted_probability"]) for r in prediction_rows])
    # the operating threshold comes from the baseline metrics bundle
    threshold = 0.5
    threshold_path = Path("outputs/metrics/baseline_metrics.json")
    if threshold_path.is_file():
        threshold = float(json.loads(threshold_path.read_text(encoding="utf-8"))["test"]["threshold"])

    report: dict[str, Any] = {
        "split": "test",
        "rows": int(target.size),
        "threshold": threshold,
        "slices": {},
        "notes": [
            "Metrics per bin on the untouched test split, using its written predictions.",
            "Stellar magnitude is not available in the ingested DR24 TCE table; "
            "stellar radius (tce_sradius) is used for the stellar-property slice.",
        ],
    }
    for slice_name, (column, edges) in SLICES.items():
        bins: dict[str, Any] = {}
        for raw, probability, label in zip(raw_rows, probabilities, target):
            try:
                value = float(raw.get(column) or 0)
            except ValueError:
                value = 0.0
            bins.setdefault(_bin_label(value, edges), {"target": [], "probabilities": []})
            bins[_bin_label(value, edges)]["target"].append(int(label))
            bins[_bin_label(value, edges)]["probabilities"].append(float(probability))
        ordered: dict[str, Any] = {}
        for label, b in sorted(
            bins.items(),
            key=lambda kv: float(kv[0].split(" ")[0].replace("+", "1e9")),
        ):
            ordered[label] = _metrics(
                np.array(b["target"], dtype=np.int8), np.array(b["probabilities"]), threshold
            )
        report["slices"][slice_name] = ordered

    json_path.parent.mkdir(parents=True, exist_ok=True)
    with json_path.open("w", encoding="utf-8") as destination:
        json.dump(report, destination, indent=2, sort_keys=True)
        destination.write("\n")
    _write_markdown(report, md_path)
    LOGGER.info("Slice report written to %s", json_path)
    return report


def _write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# U4 Slice Analysis — test split",
        "",
        f"Operating threshold: {report['threshold']:.2f} · {report['rows']} test TCEs",
        "",
        "> " + " ".join(report["notes"][1:]),
        "",
    ]
    for slice_name, bins in report["slices"].items():
        lines += [
            f"## {slice_name}",
            "",
            "| bin | rows | positives | prevalence | ROC-AUC | AP | accuracy | recall |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for label, m in bins.items():
            fmt = lambda v, d=4: f"{v:.{d}f}" if isinstance(v, float) else "n/a"  # noqa: E731
            lines.append(
                f"| {label} | {m['rows']} | {m['positives']} | {fmt(m['prevalence'], 3)} | "
                f"{fmt(m.get('roc_auc'))} | {fmt(m.get('average_precision'))} | "
                f"{fmt(m['accuracy_at_threshold'], 3)} | {fmt(m['recall_at_threshold'], 3)} |"
            )
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--splits-dir", type=Path, default=DEFAULT_SPLITS_DIR)
    parser.add_argument("--predictions", type=Path, default=DEFAULT_PREDICTIONS)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run_slice_analysis(args.splits_dir, args.predictions, args.json, args.md)
    except (OSError, ValueError) as error:
        LOGGER.error("Slice analysis failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
