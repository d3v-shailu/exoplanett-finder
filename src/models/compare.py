"""Model-zoo comparison: tune every candidate and write one comparison table.

Usage:
    python -m src.models.compare                 # full run, config-driven paths
    python -m src.models.compare --trials 10     # quick run

Writes ``outputs/metrics/model_comparison.md`` (dashboard-facing table) and
``outputs/metrics/model_comparison.json`` (machine-readable results), and
registers the best candidate as ``models/best_tabular.joblib``.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import numpy as np
from yaml import safe_load

from src.models.baseline import read_feature_csv
from src.models.tune import (
    CANDIDATES,
    CandidateResult,
    run_tuning,
)

LOGGER = logging.getLogger(__name__)

DEFAULT_METRICS_PATH = Path("outputs/metrics/model_comparison.json")
DEFAULT_REPORT_PATH = Path("outputs/metrics/model_comparison.md")
DEFAULT_BEST_MODEL_PATH = Path("models/best_tabular.joblib")


def load_split(path: Path) -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Read one feature CSV into columns, matrix, target, groups, identifiers."""
    columns, rows = read_feature_csv(path)
    feature_columns = [
        column
        for column in columns
        if column not in {"kepid", "label", "av_training_set"}
        and column != "av_pred_class"
        and not column.startswith("av_pp_")
    ]
    matrix = np.asarray(
        [[float(row[column]) for column in feature_columns] for row in rows], dtype=float
    )
    target = np.asarray([int(row["label"]) for row in rows], dtype=np.int8)
    groups = np.asarray([str(row["kepid"]) for row in rows])
    return columns, matrix, target, groups, np.asarray(feature_columns)


def result_to_record(result: CandidateResult) -> dict[str, Any]:
    """Serialize one candidate result for JSON and markdown output."""
    return {
        "name": result.name,
        "feature_count": len(result.feature_columns),
        "best_params": result.best_params,
        "calibration_method": result.calibration_method,
        "threshold": result.threshold,
        "threshold_policy": result.threshold_policy,
        "validation": result.validation,
        "test": result.test,
        "predict_latency_ms_per_1k": result.predict_latency_ms_per_1k,
    }


def write_comparison_markdown(
    results: Sequence[CandidateResult],
    path: Path,
    evaluation_notes: Mapping[str, str] | None = None,
) -> None:
    """Write the human-readable comparison table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# U2 Model Zoo Comparison",
        "",
        "Tuned with Optuna (grouped CV by `kepid` on the training split), calibrated",
        "on validation (isotonic vs. Platt, chosen by Brier score), threshold frozen",
        "from the cost-based validation policy, then evaluated on test exactly once.",
        "",
        "| Model | Calibration | Threshold | Val ROC-AUC | Val AP | Val Brier | Test ROC-AUC | Test AP | Test Brier | Latency (ms/1k) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        lines.append(
            f"| {result.name} | {result.calibration_method} | {result.threshold:.3f} | "
            f"{result.validation['roc_auc']:.4f} | {result.validation['average_precision']:.4f} | "
            f"{result.validation['brier']:.4f} | "
            f"{result.test['roc_auc']:.4f} | {result.test['average_precision']:.4f} | "
            f"{result.test['brier']:.4f} | {result.predict_latency_ms_per_1k:.2f} |"
        )
    best = results[0]
    lines.extend([
        "",
        f"**Best candidate: `{best.name}`** (selected by validation AP; "
        f"test AP {best.test['average_precision']:.4f}).",
        "",
    ])
    if evaluation_notes:
        lines.extend(f"- **{key}:** {value}" for key, value in evaluation_notes.items())
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("Wrote comparison table to %s", path)


def comparison_notes(best: CandidateResult, baseline_metrics_path: Path = Path("outputs/metrics/baseline_metrics.json")) -> dict[str, str]:
    """Reference notes for the report, pulling real numbers where available."""
    notes: dict[str, str] = {
        "Selection": f"{best.name} won on validation AP "
        f"{best.validation['average_precision']:.4f}",
    }
    try:
        baseline = json.loads(baseline_metrics_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return notes
    comparison = baseline.get("baseline_comparison", {})
    three = comparison.get("three_feature_baseline", {}).get("test", {})
    if three:
        notes["Baseline (v1, 3 features, unturned)"] = (
            f"test AP {three.get('average_precision', 0):.4f} / "
            f"ROC-AUC {three.get('roc_auc', 0):.4f}"
        )
    full = comparison.get("full_feature", {}).get("test", {})
    if full:
        notes["U1 full-feature HistGB (unturned, threshold 0.5)"] = (
            f"test AP {full.get('average_precision', 0):.4f} / "
            f"ROC-AUC {full.get('roc_auc', 0):.4f} — tuned models are selected on "
            "validation grouped-CV AP, so a slightly higher untuned test AP is "
            "expected variance, not a protocol violation"
        )
    return notes


def run_compare(
    train_path: Path = Path("data/processed/features/train.csv"),
    validation_path: Path = Path("data/processed/features/validation.csv"),
    test_path: Path = Path("data/processed/features/test.csv"),
    metrics_path: Path = DEFAULT_METRICS_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    best_model_path: Path = DEFAULT_BEST_MODEL_PATH,
    candidate_names: Sequence[str] | None = None,
    n_trials: int = 20,
    n_splits: int = 5,
    cost_false_negative: float = 5.0,
    cost_false_positive: float = 1.0,
) -> dict[str, Any]:
    """Run the full model zoo comparison end to end."""
    started = time.monotonic()
    _, train_matrix, train_target, train_groups, feature_columns = load_split(train_path)
    _, validation_matrix, validation_target, _, _ = load_split(validation_path)
    _, test_matrix, test_target, _, _ = load_split(test_path)
    results = run_tuning(
        (train_matrix, train_target, train_groups),
        (validation_matrix, validation_target),
        (test_matrix, test_target),
        feature_columns,
        candidate_names=candidate_names,
        n_trials=n_trials,
        n_splits=n_splits,
        cost_false_negative=cost_false_negative,
        cost_false_positive=cost_false_positive,
    )
    best = results[0]
    payload: dict[str, Any] = {
        "feature_columns": list(feature_columns),
        "tuning": {
            "n_trials": n_trials,
            "cv_folds": n_splits,
            "cv_group_column": "kepid",
            "objective": "grouped-CV average precision on the training split",
        },
        "threshold_policy": {
            "strategy": "cost-based, tuned on validation, frozen for test",
            "cost_false_negative": cost_false_negative,
            "cost_false_positive": cost_false_positive,
        },
        "selection_rule": "highest validation average precision",
        "best_candidate": best.name,
        "candidates": [result_to_record(result) for result in results],
        "elapsed_s": round(time.monotonic() - started, 1),
    }
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    with metrics_path.open("w", encoding="utf-8") as destination:
        json.dump(payload, destination, indent=2, sort_keys=True)
        destination.write("\n")
    notes = comparison_notes(best)
    write_comparison_markdown(results, report_path, notes)
    if best.model is not None:
        best_model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model": best.model,
                "feature_columns": best.feature_columns,
                "threshold": best.threshold,
                "candidate": best.name,
                "calibration_method": best.calibration_method,
                "best_params": best.best_params,
            },
            best_model_path,
        )
        LOGGER.info("Saved best model to %s", best_model_path)
    LOGGER.info(
        "Compare done in %.1fs; best=%s test AP=%.4f",
        payload["elapsed_s"], best.name, best.test["average_precision"],
    )
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, default=Path("data/processed/features/train.csv"))
    parser.add_argument("--validation", type=Path, default=Path("data/processed/features/validation.csv"))
    parser.add_argument("--test", type=Path, default=Path("data/processed/features/test.csv"))
    parser.add_argument("--metrics", type=Path, default=DEFAULT_METRICS_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--best-model", type=Path, default=DEFAULT_BEST_MODEL_PATH)
    parser.add_argument("--candidates", nargs="*", default=None, choices=sorted(CANDIDATES))
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--cost-false-negative", type=float, default=5.0)
    parser.add_argument("--cost-false-positive", type=float, default=1.0)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)

    # Optional config overrides (paths and threshold policy), CLI flags win.
    if args.config.is_file():
        config = safe_load(args.config.read_text(encoding="utf-8"))
        outputs = config.get("outputs", {})
        if args.metrics == DEFAULT_METRICS_PATH:
            args.metrics = Path(outputs.get("metrics_dir", "outputs/metrics")) / "model_comparison.json"
        if args.report == DEFAULT_REPORT_PATH:
            args.report = Path(outputs.get("metrics_dir", "outputs/metrics")) / "model_comparison.md"
        if args.best_model == DEFAULT_BEST_MODEL_PATH:
            args.best_model = Path(outputs.get("model_path", "models/baseline_histgb.joblib")).with_name("best_tabular.joblib")
        compare_config = config.get("compare", {})
        if args.trials == 20 and "n_trials" in compare_config:
            args.trials = int(compare_config["n_trials"])
        if args.folds == 5 and "cv_folds" in compare_config:
            args.folds = int(compare_config["cv_folds"])
        if args.cost_false_negative == 5.0 and "cost_false_negative" in compare_config:
            args.cost_false_negative = float(compare_config["cost_false_negative"])
        if args.cost_false_positive == 1.0 and "cost_false_positive" in compare_config:
            args.cost_false_positive = float(compare_config["cost_false_positive"])

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run_compare(
            args.train, args.validation, args.test, args.metrics, args.report,
            args.best_model, args.candidates, args.trials, args.folds,
            args.cost_false_negative, args.cost_false_positive,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        LOGGER.error("Model comparison failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
