"""Error analysis and explainability for the saved baseline classifier."""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    confusion_matrix,
    accuracy_score,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

from src.models.baseline import (
    FEATURE_COLUMNS,
    GROUP_COLUMN,
    TARGET_COLUMN,
    prepare_split,
    read_feature_csv,
)

LOGGER = logging.getLogger(__name__)
DEFAULT_THRESHOLDS = tuple(round(value, 1) for value in np.arange(0.2, 0.81, 0.1))


def load_model(path: Path) -> tuple[Any, list[str], float]:
    """Load the saved estimator bundle and validate its feature contract."""
    if not path.is_file():
        raise FileNotFoundError(f"Saved model does not exist: {path}")
    bundle = joblib.load(path)
    if not isinstance(bundle, Mapping) or "model" not in bundle:
        raise ValueError("Saved model must be a mapping containing a model")
    features = list(bundle.get("feature_columns", ()))
    if not set(FEATURE_COLUMNS).issubset(features):
        raise ValueError(f"Saved model feature schema omits baseline columns: {features}")
    return bundle["model"], features, float(bundle.get("threshold", 0.5))


def read_predictions(path: Path) -> list[dict[str, str]]:
    """Read existing test predictions and require their audit schema."""
    if not path.is_file():
        raise FileNotFoundError(f"Prediction file does not exist: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    required = {GROUP_COLUMN, TARGET_COLUMN, "predicted_probability", "predicted_label"}
    columns = set(rows[0]) if rows else set()
    if not rows or not required.issubset(columns):
        raise ValueError("Prediction file is empty or has an invalid schema")
    return rows


def threshold_comparison(
    target: np.ndarray,
    probabilities: np.ndarray,
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> tuple[list[dict[str, float | int]], float]:
    """Compare thresholds and select the validation threshold with best F1."""
    results: list[dict[str, float | int]] = []
    for threshold in thresholds:
        predictions = (probabilities >= threshold).astype(np.int8)
        results.append(
            {
                "threshold": float(threshold),
                "precision": float(precision_score(target, predictions, zero_division=0)),
                "recall": float(recall_score(target, predictions, zero_division=0)),
                "f1": float(__import__("sklearn.metrics", fromlist=["f1_score"]).f1_score(target, predictions, zero_division=0)),
            }
        )
    selected = max(results, key=lambda item: (float(item["f1"]), -float(item["threshold"])))
    return results, float(selected["threshold"])


def _classification_summary(target: np.ndarray, probabilities: np.ndarray, threshold: float) -> dict[str, Any]:
    """Return metrics and a full classification report at a fixed threshold."""
    predictions = (probabilities >= threshold).astype(np.int8)
    metrics: dict[str, Any] = {
        "roc_auc": float(roc_auc_score(target, probabilities)),
        "average_precision": float(average_precision_score(target, probabilities)),
        "precision": float(precision_score(target, predictions, zero_division=0)),
        "recall": float(recall_score(target, predictions, zero_division=0)),
        "f1": float(f1_score(target, predictions, zero_division=0)),
        "accuracy": float(accuracy_score(target, predictions)),
        "confusion_matrix": confusion_matrix(target, predictions, labels=[0, 1]).tolist(),
        "threshold": threshold,
        "class_distribution": {
            "counts": {"0": int(np.sum(target == 0)), "1": int(np.sum(target == 1))},
            "row_count": int(target.size),
            "positive_class_prevalence": float(np.mean(target)),
        },
        "classification_report": classification_report(
        target, predictions, labels=[0, 1], target_names=["non_PC", "PC"], output_dict=True, zero_division=0
        ),
    }
    return metrics


def _audit_rows(
    rows: Sequence[Mapping[str, str]],
    target: np.ndarray,
    probabilities: np.ndarray,
    threshold: float,
    kind: str,
) -> list[dict[str, Any]]:
    """Return false-positive or false-negative rows with audit features."""
    predictions = (probabilities >= threshold).astype(np.int8)
    selected: list[dict[str, Any]] = []
    for row, actual, probability, predicted in zip(rows, target, probabilities, predictions):
        is_error = (kind == "false_positive" and actual == 0 and predicted == 1) or (
            kind == "false_negative" and actual == 1 and predicted == 0
        )
        if is_error:
            selected.append(
                {
                    GROUP_COLUMN: row[GROUP_COLUMN],
                    TARGET_COLUMN: int(actual),
                    "predicted_probability": float(probability),
                    "predicted_label": int(predicted),
                    **{column: row[column] for column in row if column not in {GROUP_COLUMN, TARGET_COLUMN, "av_training_set"}},
                }
            )
    return selected


def _save_curves(
    validation_target: np.ndarray,
    validation_probabilities: np.ndarray,
    test_target: np.ndarray,
    test_probabilities: np.ndarray,
    output_dir: Path,
) -> None:
    """Save separate validation/test precision-recall and ROC curves."""
    output_dir.mkdir(parents=True, exist_ok=True)
    figure, axis = plt.subplots(figsize=(6, 5))
    for target, probabilities, name in (
        (validation_target, validation_probabilities, "Validation"),
        (test_target, test_probabilities, "Test"),
    ):
        precision, recall, _ = precision_recall_curve(target, probabilities)
        axis.plot(recall, precision, label=f"{name} AP={average_precision_score(target, probabilities):.3f}")
    axis.set(xlabel="Recall", ylabel="Precision", title="Precision-recall curves")
    axis.legend()
    figure.tight_layout()
    figure.savefig(output_dir / "error_analysis_precision_recall_curve.png", dpi=150)
    plt.close(figure)

    figure, axis = plt.subplots(figsize=(6, 5))
    for target, probabilities, name in (
        (validation_target, validation_probabilities, "Validation"),
        (test_target, test_probabilities, "Test"),
    ):
        false_positive_rate, true_positive_rate, _ = roc_curve(target, probabilities)
        axis.plot(false_positive_rate, true_positive_rate, label=f"{name} AUC={roc_auc_score(target, probabilities):.3f}")
    axis.plot([0, 1], [0, 1], "--", color="grey")
    axis.set(xlabel="False-positive rate", ylabel="True-positive rate", title="ROC curves")
    axis.legend()
    figure.tight_layout()
    figure.savefig(output_dir / "error_analysis_roc_curve.png", dpi=150)
    plt.close(figure)


def _save_confusion_matrices(
    validation_matrix: Sequence[Sequence[int]], test_matrix: Sequence[Sequence[int]], output_dir: Path
) -> None:
    """Save validation and test confusion matrices side by side."""
    output_dir.mkdir(parents=True, exist_ok=True)
    figure, axes = plt.subplots(1, 2, figsize=(9, 4))
    for axis, matrix, title in zip(axes, (validation_matrix, test_matrix), ("Validation", "Test")):
        image = axis.imshow(matrix, cmap="Blues")
        axis.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["non-PC", "PC"], yticklabels=["non-PC", "PC"], title=title)
        for row_index in range(2):
            for column_index in range(2):
                axis.text(column_index, row_index, matrix[row_index][column_index], ha="center", va="center")
    figure.colorbar(image, ax=axes.ravel().tolist())
    figure.tight_layout()
    figure.savefig(output_dir / "error_analysis_confusion_matrix.png", dpi=150)
    plt.close(figure)


def run_error_analysis(
    model_path: Path = Path("models/baseline_histgb.joblib"),
    validation_path: Path = Path("data/processed/features/validation.csv"),
    test_path: Path = Path("data/processed/features/test.csv"),
    prediction_path: Path = Path("outputs/predictions/test_predictions.csv"),
    metrics_path: Path = Path("outputs/metrics/error_analysis_metrics.json"),
    threshold_path: Path = Path("outputs/metrics/threshold_comparison.json"),
    explainability_path: Path = Path("outputs/metrics/explainability_report.json"),
    figures_dir: Path = Path("outputs/figures"),
) -> dict[str, Any]:
    """Analyze saved validation/test predictions without retraining."""
    model, feature_columns, baseline_threshold = load_model(model_path)
    validation_columns, validation_rows = read_feature_csv(validation_path)
    test_columns, test_rows = read_feature_csv(test_path)
    validation_matrix, validation_target, _ = prepare_split(validation_columns, validation_rows, feature_columns)
    test_matrix, test_target, test_ids = prepare_split(test_columns, test_rows, feature_columns)
    validation_probabilities = model.predict_proba(validation_matrix)[:, 1]

    prediction_rows = read_predictions(prediction_path)
    if len(prediction_rows) != len(test_rows):
        raise ValueError("Existing test predictions do not match test row count")
    test_probabilities = np.asarray([float(row["predicted_probability"]) for row in prediction_rows], dtype=float)
    prediction_ids = [row[GROUP_COLUMN] for row in prediction_rows]
    if prediction_ids != test_ids or [int(row[TARGET_COLUMN]) for row in prediction_rows] != test_target.tolist():
        raise ValueError("Existing test predictions are not aligned with test rows")

    threshold_rows, selected_threshold = threshold_comparison(validation_target, validation_probabilities)
    validation_metrics = _classification_summary(validation_target, validation_probabilities, selected_threshold)
    test_metrics = _classification_summary(test_target, test_probabilities, selected_threshold)
    validation_errors = {
        "false_positives": _audit_rows(validation_rows, validation_target, validation_probabilities, selected_threshold, "false_positive"),
        "false_negatives": _audit_rows(validation_rows, validation_target, validation_probabilities, selected_threshold, "false_negative"),
    }
    test_errors = {
        "false_positives": _audit_rows(test_rows, test_target, test_probabilities, selected_threshold, "false_positive"),
        "false_negatives": _audit_rows(test_rows, test_target, test_probabilities, selected_threshold, "false_negative"),
    }

    importance = permutation_importance(
        model,
        validation_matrix,
        validation_target,
        scoring="roc_auc",
        n_repeats=10,
        random_state=42,
    )
    explainability = {
        "method": "sklearn.inspection.permutation_importance",
        "data_split": "validation",
        "scoring": "roc_auc",
        "n_repeats": 10,
        "random_state": 42,
        "feature_importance": [
            {
                "feature": feature,
                "mean": float(mean),
                "std": float(std),
            }
            for feature, mean, std in zip(feature_columns, importance.importances_mean, importance.importances_std)
        ],
        "excluded_columns": [GROUP_COLUMN, TARGET_COLUMN, "av_training_set", "av_pred_class", "av_pp_*"],
    }
    metrics = {
        "model_path": str(model_path),
        "baseline_threshold": baseline_threshold,
        "selected_threshold_from_validation": selected_threshold,
        "validation": {**validation_metrics, **validation_errors},
        "test": {**test_metrics, **test_errors},
        "test_threshold_selection": {"used_test_labels": False, "threshold_source": "validation"},
    }
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    threshold_path.parent.mkdir(parents=True, exist_ok=True)
    threshold_path.write_text(json.dumps({"thresholds": threshold_rows, "selected_threshold": selected_threshold, "selection_metric": "f1", "selection_split": "validation", "test_used_for_selection": False}, indent=2) + "\n", encoding="utf-8")
    explainability_path.parent.mkdir(parents=True, exist_ok=True)
    explainability_path.write_text(json.dumps(explainability, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _save_curves(validation_target, validation_probabilities, test_target, test_probabilities, figures_dir)
    _save_confusion_matrices(validation_metrics["confusion_matrix"], test_metrics["confusion_matrix"], figures_dir)
    LOGGER.info("Selected validation threshold %.2f; validation ROC-AUC %.4f", selected_threshold, validation_metrics["roc_auc"])
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    """Run error analysis from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=Path("models/baseline_histgb.joblib"))
    parser.add_argument("--validation", type=Path, default=Path("data/processed/features/validation.csv"))
    parser.add_argument("--test", type=Path, default=Path("data/processed/features/test.csv"))
    parser.add_argument("--predictions", type=Path, default=Path("outputs/predictions/test_predictions.csv"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run_error_analysis(args.model, args.validation, args.test, args.predictions)
    except (OSError, ValueError, KeyError) as error:
        LOGGER.error("Error analysis failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
