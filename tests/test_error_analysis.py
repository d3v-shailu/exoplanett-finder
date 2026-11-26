"""Tests for baseline error analysis."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.evaluation.error_analysis import (
    run_error_analysis,
    threshold_comparison,
)
from src.models.baseline import FEATURE_COLUMNS


def rows(count: int = 20) -> list[dict[str, str]]:
    """Create deterministic feature rows with both classes."""
    return [
        {
            "kepid": str(index + 1),
            "tce_period": str(index + 1),
            "tce_duration": str(2 + index % 3),
            "tce_depth": str(10 + index * 2),
            "av_training_set": "PC" if index % 2 else "AFP",
            "label": str(index % 2),
        }
        for index in range(count)
    ]


def write_rows(path: Path, values: list[dict[str, str]]) -> None:
    """Write feature rows."""
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(values[0]))
        writer.writeheader()
        writer.writerows(values)


class ErrorAnalysisTests(unittest.TestCase):
    """Cover threshold selection, leakage prevention, and end-to-end analysis."""

    def test_threshold_selection_uses_validation_only(self) -> None:
        table, selected = threshold_comparison(
            np.asarray([0, 0, 1, 1]), np.asarray([0.1, 0.3, 0.6, 0.9]), thresholds=(0.2, 0.5, 0.8)
        )
        self.assertEqual(len(table), 3)
        self.assertEqual(selected, 0.5)

    def test_end_to_end_outputs_and_no_identifier_feature(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_rows = rows()
            train = root / "train.csv"
            validation = root / "validation.csv"
            test = root / "test.csv"
            for path in (train, validation, test):
                write_rows(path, source_rows)
            metadata = root / "metadata.json"
            metadata.write_text(json.dumps({"feature_columns": list(FEATURE_COLUMNS), "preprocessing": {"fit_on": "train", "imputation": "median"}}), encoding="utf-8")
            from src.models.baseline import run_baseline
            model = root / "model.joblib"
            predictions = root / "predictions.csv"
            run_baseline(train, validation, test, metadata, model, root / "baseline.json", root / "cm.png", root / "roc.png", predictions)
            result = run_error_analysis(
                model, validation, test, predictions,
                root / "error.json", root / "thresholds.json", root / "explainability.json", root / "figures",
            )
            self.assertFalse(result["test_threshold_selection"]["used_test_labels"])
            self.assertIn("classification_report", result["validation"])
            report = json.loads((root / "explainability.json").read_text(encoding="utf-8"))
            self.assertEqual({item["feature"] for item in report["feature_importance"]}, set(FEATURE_COLUMNS))
            self.assertNotIn("kepid", {item["feature"] for item in report["feature_importance"]})
            self.assertTrue((root / "figures" / "error_analysis_precision_recall_curve.png").exists())


if __name__ == "__main__":
    unittest.main()
