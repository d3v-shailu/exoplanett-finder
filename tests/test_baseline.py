"""Tests for the baseline HistGradientBoosting classifier."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.models.baseline import (
    FEATURE_COLUMNS,
    calculate_metrics,
    prepare_split,
    run_baseline,
    validate_feature_schema,
)


def make_rows(count: int = 20) -> list[dict[str, str]]:
    """Create deterministic feature rows with both binary classes."""
    return [
        {
            "kepid": str(index + 1),
            "tce_period": str(1.0 + index),
            "tce_duration": str(2.0 + (index % 3)),
            "tce_depth": str(10.0 + (index * 2 if index % 2 else 1)),
            "av_training_set": "PC" if index % 2 else "AFP",
            "label": str(index % 2),
        }
        for index in range(count)
    ]


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    """Write a feature fixture."""
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class BaselineTests(unittest.TestCase):
    """Cover schema, metrics, leakage, reproducibility, and split separation."""

    def test_feature_schema_validation_and_no_leakage(self) -> None:
        columns = ["kepid", *FEATURE_COLUMNS, "av_training_set", "label"]
        validate_feature_schema(columns)
        with self.assertRaises(ValueError):
            validate_feature_schema(["kepid", "tce_period", "tce_duration", "label"], FEATURE_COLUMNS)
        with self.assertRaises(ValueError):
            validate_feature_schema(["kepid", "tce_period", "av_pred_class", "label"], ("tce_period", "av_pred_class"))
        matrix, target, identifiers = prepare_split(columns, make_rows())
        self.assertEqual(matrix.shape, (20, 3))
        self.assertEqual(set(target), {0, 1})
        self.assertEqual(identifiers[0], "1")

    def test_schema_infers_expanded_numeric_features(self) -> None:
        rows = make_rows()
        for row in rows:
            row["snr_proxy"] = "2.5"
        columns = ["kepid", *FEATURE_COLUMNS, "snr_proxy", "av_training_set", "label"]
        matrix, _, _ = prepare_split(columns, rows, (*FEATURE_COLUMNS, "snr_proxy"))
        self.assertEqual(matrix.shape, (20, 4))

    def test_metric_calculation(self) -> None:
        target = np.asarray([0, 0, 1, 1])
        metrics = calculate_metrics(target, np.asarray([0.1, 0.4, 0.6, 0.9]))
        self.assertAlmostEqual(metrics["roc_auc"], 1.0)
        self.assertAlmostEqual(metrics["average_precision"], 1.0)
        self.assertEqual(metrics["confusion_matrix"], [[2, 0], [0, 2]])

    def test_training_outputs_and_prediction_schema(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = []
            for name in ("train", "validation", "test"):
                path = root / f"{name}.csv"
                write_csv(path, make_rows())
                paths.append(path)
            metadata = root / "feature_report.json"
            metadata.write_text(
                json.dumps({"feature_columns": list(FEATURE_COLUMNS), "preprocessing": {"fit_on": "train", "imputation": "median"}}),
                encoding="utf-8",
            )
            metrics = run_baseline(
                *paths,
                metadata,
                root / "model.joblib",
                root / "metrics.json",
                root / "confusion.png",
                root / "roc.png",
                root / "predictions.csv",
            )
            self.assertIn("roc_auc", metrics["validation"])
            self.assertIn("roc_auc", metrics["test"])
            with (root / "predictions.csv").open(newline="", encoding="utf-8") as stream:
                self.assertEqual(
                    next(csv.reader(stream)),
                    ["kepid", "label", "predicted_probability", "predicted_label"],
                )
            self.assertTrue((root / "model.joblib").exists())

    def test_reproducibility_and_test_separation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = []
            for name in ("train", "validation", "test"):
                path = root / f"{name}.csv"
                write_csv(path, make_rows())
                paths.append(path)
            metadata = root / "feature_report.json"
            metadata.write_text(
                json.dumps({"feature_columns": list(FEATURE_COLUMNS), "preprocessing": {"fit_on": "train", "imputation": "median"}}),
                encoding="utf-8",
            )
            first = run_baseline(*paths, metadata, root / "m1.joblib", root / "r1.json", root / "c1.png", root / "o1.png", root / "p1.csv")
            second = run_baseline(*paths, metadata, root / "m2.joblib", root / "r2.json", root / "c2.png", root / "o2.png", root / "p2.csv")
            self.assertEqual(first["validation"], second["validation"])
            self.assertEqual(first["test"], second["test"])
            self.assertFalse(first["evaluation_policy"]["test_used_for_tuning"])
            self.assertTrue(first["evaluation_policy"]["test_evaluated_once_after_configuration_fixed"])


if __name__ == "__main__":
    unittest.main()
