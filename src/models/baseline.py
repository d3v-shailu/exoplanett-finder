"""Train and evaluate a reproducible HistGradientBoosting baseline."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

LOGGER = logging.getLogger(__name__)
FEATURE_COLUMNS = ("tce_period", "tce_duration", "tce_depth")
GROUP_COLUMN = "kepid"
TARGET_COLUMN = "label"
AUDIT_LABEL_COLUMN = "av_training_set"
FIXED_THRESHOLD = 0.5
MODEL_PARAMETERS: dict[str, Any] = {
    "learning_rate": 0.1,
    "max_iter": 100,
    "max_leaf_nodes": 31,
    "l2_regularization": 0.0,
    "random_state": 42,
}


def read_feature_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read a processed feature CSV and require a non-empty schema."""
    if not path.is_file():
        raise FileNotFoundError(f"Feature CSV does not exist: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    if not columns or not rows:
        raise ValueError(f"Feature CSV must contain a header and rows: {path}")
    return columns, rows


def validate_feature_schema(
    columns: Sequence[str], expected_features: Sequence[str] | None = None
) -> None:
    """Validate feature, target, audit, and leakage-exclusion columns."""
    expected_features = tuple(expected_features or [
        column for column in columns
        if column not in {GROUP_COLUMN, TARGET_COLUMN, AUDIT_LABEL_COLUMN}
        and column != "av_pred_class" and not column.startswith("av_pp_")
    ])
    required = {*expected_features, GROUP_COLUMN, TARGET_COLUMN}
    missing = sorted(required.difference(columns))
    if missing:
        raise ValueError(f"Feature CSV is missing required columns: {', '.join(missing)}")
    forbidden = [
        column
        for column in columns
        if column == GROUP_COLUMN
        or column == TARGET_COLUMN
        or column == "av_pred_class"
        or column.startswith("av_pp_")
    ]
    if set(expected_features).intersection(forbidden):
        raise ValueError("Identifier, target, or AutoVetter column selected as a feature")


def _parse_matrix(
    rows: Sequence[Mapping[str, str]], feature_columns: Sequence[str]
) -> np.ndarray:
    """Parse model features and reject missing, non-numeric, or non-finite values."""
    matrix = np.empty((len(rows), len(feature_columns)), dtype=float)
    for row_index, row in enumerate(rows):
        for feature_index, column in enumerate(feature_columns):
            raw = (row.get(column) or "").strip()
            try:
                value = float(raw)
            except ValueError as error:
                raise ValueError(
                    f"Invalid {column} at feature row {row_index + 2}: {raw!r}"
                ) from error
            if not math.isfinite(value):
                raise ValueError(
                    f"Non-finite {column} at feature row {row_index + 2}"
                )
            matrix[row_index, feature_index] = value
    return matrix


def _parse_target(rows: Sequence[Mapping[str, str]]) -> np.ndarray:
    """Parse and validate binary labels."""
    values: list[int] = []
    for row_index, row in enumerate(rows, start=2):
        raw = (row.get(TARGET_COLUMN) or "").strip()
        if raw not in {"0", "1"}:
            raise ValueError(f"Invalid binary label at feature row {row_index}: {raw!r}")
        values.append(int(raw))
    target = np.asarray(values, dtype=np.int8)
    if set(target.tolist()) != {0, 1}:
        raise ValueError("Each split must contain both binary target classes")
    return target


def prepare_split(
    columns: Sequence[str],
    rows: Sequence[Mapping[str, str]],
    feature_columns: Sequence[str] = FEATURE_COLUMNS,
) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Validate a split and return model matrix, target, and audit identifiers."""
    validate_feature_schema(columns, feature_columns)
    matrix = _parse_matrix(rows, feature_columns)
    target = _parse_target(rows)
    identifiers = [(row.get(GROUP_COLUMN) or "").strip() for row in rows]
    if any(not identifier for identifier in identifiers):
        raise ValueError("Feature split contains an empty kepid")
    return matrix, target, identifiers


def class_summary(target: np.ndarray) -> dict[str, Any]:
    """Summarize class counts and positive prevalence."""
    counts = {str(label): int(np.sum(target == label)) for label in (0, 1)}
    return {
        "counts": counts,
        "row_count": int(target.size),
        "positive_class_prevalence": float(np.mean(target)),
    }


def calculate_metrics(target: np.ndarray, probabilities: np.ndarray) -> dict[str, Any]:
    """Calculate classification metrics at the fixed baseline threshold."""
    predictions = (probabilities >= FIXED_THRESHOLD).astype(np.int8)
    matrix = confusion_matrix(target, predictions, labels=[0, 1])
    return {
        "roc_auc": float(roc_auc_score(target, probabilities)),
        "average_precision": float(average_precision_score(target, probabilities)),
        "precision": float(precision_score(target, predictions, zero_division=0)),
        "recall": float(recall_score(target, predictions, zero_division=0)),
        "f1": float(f1_score(target, predictions, zero_division=0)),
        "accuracy": float(accuracy_score(target, predictions)),
        "confusion_matrix": matrix.astype(int).tolist(),
        "threshold": FIXED_THRESHOLD,
        "class_distribution": class_summary(target),
    }


def _plot_confusion_matrix(matrix: Sequence[Sequence[int]], path: Path) -> None:
    """Save a labeled confusion-matrix figure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    figure, axis = plt.subplots(figsize=(5, 4))
    image = axis.imshow(matrix, cmap="Blues")
    figure.colorbar(image, ax=axis)
    axis.set(
        xticks=[0, 1],
        yticks=[0, 1],
        xticklabels=["non-PC", "PC"],
        yticklabels=["non-PC", "PC"],
        xlabel="Predicted label",
        ylabel="True label",
        title="Baseline confusion matrix",
    )
    for row_index in range(2):
        for column_index in range(2):
            axis.text(column_index, row_index, matrix[row_index][column_index], ha="center", va="center")
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _plot_roc_curve(target: np.ndarray, probabilities: np.ndarray, path: Path) -> None:
    """Save the ROC curve using combined validation and test predictions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    false_positive_rate, true_positive_rate, _ = roc_curve(target, probabilities)
    area = roc_auc_score(target, probabilities)
    figure, axis = plt.subplots(figsize=(5, 4))
    axis.plot(false_positive_rate, true_positive_rate, label=f"ROC-AUC = {area:.4f}")
    axis.plot([0, 1], [0, 1], linestyle="--", color="grey", label="Chance")
    axis.set(xlabel="False positive rate", ylabel="True positive rate", title="Baseline ROC curve")
    axis.legend(loc="lower right")
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def write_predictions(
    identifiers: Sequence[str],
    target: np.ndarray,
    probabilities: np.ndarray,
    path: Path,
) -> None:
    """Write untouched-test predictions with audit identifiers and labels."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(
            destination,
            fieldnames=[GROUP_COLUMN, TARGET_COLUMN, "predicted_probability", "predicted_label"],
        )
        writer.writeheader()
        writer.writerows(
            {
                GROUP_COLUMN: identifier,
                TARGET_COLUMN: int(actual),
                "predicted_probability": float(probability),
                "predicted_label": int(probability >= FIXED_THRESHOLD),
            }
            for identifier, actual, probability in zip(identifiers, target, probabilities)
        )


def run_baseline(
    train_path: Path = Path("data/processed/features/train.csv"),
    validation_path: Path = Path("data/processed/features/validation.csv"),
    test_path: Path = Path("data/processed/features/test.csv"),
    metadata_path: Path = Path("outputs/metrics/feature_report.json"),
    model_path: Path = Path("models/baseline_histgb.joblib"),
    metrics_path: Path = Path("outputs/metrics/baseline_metrics.json"),
    confusion_path: Path = Path("outputs/figures/baseline_confusion_matrix.png"),
    roc_path: Path = Path("outputs/figures/baseline_roc_curve.png"),
    predictions_path: Path = Path("outputs/predictions/test_predictions.csv"),
    baseline_dir: Path | None = None,
    comparison_path: Path | None = None,
) -> dict[str, Any]:
    """Train on train, evaluate validation, then evaluate test exactly once."""
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata_features = tuple(metadata.get("feature_columns", ()))
    if not metadata_features:
        raise ValueError("Feature metadata contains no model features")
    loaded = [read_feature_csv(path) for path in (train_path, validation_path, test_path)]
    audit_columns = {GROUP_COLUMN, TARGET_COLUMN, AUDIT_LABEL_COLUMN}
    if any(
        tuple(column for column in columns if column not in audit_columns) != metadata_features
        for columns, _ in loaded
    ):
        raise ValueError("Feature split schema does not match feature metadata")
    matrices_targets_ids = [prepare_split(columns, rows, metadata_features) for columns, rows in loaded]
    train_matrix, train_target, _ = matrices_targets_ids[0]
    validation_matrix, validation_target, _ = matrices_targets_ids[1]
    test_matrix, test_target, test_ids = matrices_targets_ids[2]
    model = HistGradientBoostingClassifier(**MODEL_PARAMETERS)
    model.fit(train_matrix, train_target)
    validation_probabilities = model.predict_proba(validation_matrix)[:, 1]
    test_probabilities = model.predict_proba(test_matrix)[:, 1]
    validation_metrics = calculate_metrics(validation_target, validation_probabilities)
    test_metrics = calculate_metrics(test_target, test_probabilities)
    metrics: dict[str, Any] = {
        "model": "sklearn.ensemble.HistGradientBoostingClassifier",
        "model_parameters": MODEL_PARAMETERS,
        "feature_columns": list(metadata_features),
        "baseline_comparison": _compare_feature_sets(loaded, metadata_features, baseline_dir),
        "excluded_model_columns": [GROUP_COLUMN, TARGET_COLUMN, AUDIT_LABEL_COLUMN, "av_pred_class", "av_pp_*"],
        "preprocessing": {
            "source": str(metadata_path),
            "fit_on": metadata["preprocessing"].get("fit_on"),
            "strategy": metadata["preprocessing"].get("imputation"),
            "reused_without_refitting": True,
        },
        "validation": validation_metrics,
        "test": test_metrics,
        "evaluation_policy": {
            "threshold": FIXED_THRESHOLD,
            "test_used_for_tuning": False,
            "test_evaluated_once_after_configuration_fixed": True,
        },
    }
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {"model": model, "feature_columns": list(metadata_features), "threshold": FIXED_THRESHOLD},
        model_path,
    )
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    with metrics_path.open("w", encoding="utf-8") as destination:
        json.dump(metrics, destination, indent=2, sort_keys=True)
        destination.write("\n")
    comparison_path = comparison_path or metrics_path.parent / "feature_comparison.md"
    write_comparison_markdown(metrics["baseline_comparison"], comparison_path)
    _plot_confusion_matrix(test_metrics["confusion_matrix"], confusion_path)
    _plot_roc_curve(test_target, test_probabilities, roc_path)
    write_predictions(test_ids, test_target, test_probabilities, predictions_path)
    LOGGER.info("Baseline validation ROC-AUC=%.4f", validation_metrics["roc_auc"])
    LOGGER.info("Baseline test ROC-AUC=%.4f", test_metrics["roc_auc"])
    return metrics


def _compare_feature_sets(
    loaded: Sequence[tuple[list[str], list[dict[str, str]]]], all_features: Sequence[str], baseline_dir: Path | None = None
) -> dict[str, Any]:
    """Compare baseline and full-feature HistGB on the fixed splits (test scored once)."""
    results: dict[str, Any] = {}
    full_prepared = [prepare_split(columns, rows, all_features) for columns, rows in loaded]
    baseline_dir = baseline_dir or Path("data/processed/features/baseline")
    baseline_paths = [baseline_dir / name for name in ("train.csv", "validation.csv", "test.csv")]
    has_baseline_artifacts = all(path.is_file() for path in baseline_paths)
    baseline_loaded = [read_feature_csv(path) for path in baseline_paths] if has_baseline_artifacts else loaded
    baseline_feature_candidates = tuple(
        column
        for column in baseline_loaded[0][0]
        if column not in {GROUP_COLUMN, TARGET_COLUMN, AUDIT_LABEL_COLUMN, "av_pred_class"}
        and not column.startswith("av_pp_")
    )
    baseline_feature_candidates = tuple(
        feature for feature in FEATURE_COLUMNS if feature in baseline_feature_candidates
    )
    if not baseline_feature_candidates:
        raise ValueError("No valid features available for baseline comparison")
    comparison_sets = (
        ("three_feature_baseline", baseline_feature_candidates),
        ("full_feature", tuple(all_features)),
    )
    for name, features in comparison_sets:
        comparison_rows = baseline_loaded if name == "three_feature_baseline" else loaded
        prepared = [
            prepare_split(columns, rows, features)
            for columns, rows in comparison_rows
        ]
        model = HistGradientBoostingClassifier(**MODEL_PARAMETERS)
        model.fit(prepared[0][0], prepared[0][1])
        validation = calculate_metrics(prepared[1][1], model.predict_proba(prepared[1][0])[:, 1])
        test = calculate_metrics(prepared[2][1], model.predict_proba(prepared[2][0])[:, 1])
        results[name] = {
            "feature_count": len(features),
            "feature_columns": list(features),
            "validation": {key: validation[key] for key in ("roc_auc", "average_precision")},
            "test": {key: test[key] for key in ("roc_auc", "average_precision")},
        }
    return results


def write_comparison_markdown(comparison: Mapping[str, Any], path: Path) -> None:
    """Write the three-feature versus expanded-feature metrics table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# U1 Tabular Feature Comparison", "",
        "Both models use HistGradientBoosting with the same fixed parameters. "
        "The test split is reported for comparison only and was not used for selection.", "",
        "| Feature set | Features | Validation ROC-AUC | Validation AP | Test ROC-AUC | Test AP |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name in ("three_feature_baseline", "full_feature"):
        result = comparison[name]
        lines.append(
            f"| {name} | {result['feature_count']} | "
            f"{result['validation']['roc_auc']:.4f} | {result['validation']['average_precision']:.4f} | "
            f"{result['test']['roc_auc']:.4f} | {result['test']['average_precision']:.4f} |"
        )
    lines.extend(["", "Feature columns in the expanded set: " + ", ".join(comparison["full_feature"]["feature_columns"]), ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the baseline model CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, default=Path("data/processed/features/train.csv"))
    parser.add_argument("--validation", type=Path, default=Path("data/processed/features/validation.csv"))
    parser.add_argument("--test", type=Path, default=Path("data/processed/features/test.csv"))
    parser.add_argument("--metadata", type=Path, default=Path("outputs/metrics/feature_report.json"))
    parser.add_argument("--model", type=Path, default=Path("models/baseline_histgb.joblib"))
    parser.add_argument("--metrics", type=Path, default=Path("outputs/metrics/baseline_metrics.json"))
    parser.add_argument("--confusion", type=Path, default=Path("outputs/figures/baseline_confusion_matrix.png"))
    parser.add_argument("--roc", type=Path, default=Path("outputs/figures/baseline_roc_curve.png"))
    parser.add_argument("--predictions", type=Path, default=Path("outputs/predictions/test_predictions.csv"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run_baseline(
            args.train, args.validation, args.test, args.metadata, args.model,
            args.metrics, args.confusion, args.roc, args.predictions,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        LOGGER.error("Baseline training failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
