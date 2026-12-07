"""Tests for leakage-safe feature construction."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from src.features.build_features import (
    FeaturePreprocessor,
    build_features,
    transform_split,
    _derive_physics_features,
)


def rows() -> list[dict[str, str]]:
    """Return a fixture containing missing and invalid feature values."""
    return [
        {"kepid": "1", "tce_period": "1", "tce_duration": "2", "av_training_set": "PC", "label": "1"},
        {"kepid": "2", "tce_period": "", "tce_duration": "4", "av_training_set": "AFP", "label": "0"},
        {"kepid": "3", "tce_period": "nan", "tce_duration": "6", "av_training_set": "NTP", "label": "0"},
        {"kepid": "4", "tce_period": "4", "tce_duration": "8", "av_training_set": "PC", "label": "1"},
    ]


class FeatureTests(unittest.TestCase):
    """Cover feature selection, preprocessing, leakage, and persistence."""

    def test_expected_features_and_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = []
            for name in ("train", "validation", "test"):
                path = root / f"{name}.csv"
                with path.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows()[0]))
                    writer.writeheader()
                    writer.writerows(rows())
                paths.append(path)
            report = build_features(
                *paths,
                root / "features",
                root / "report.json",
                requested_features=["tce_period", "tce_duration", "tce_depth"],
            )
            self.assertEqual(report["feature_columns"], ["tce_period", "tce_duration"])
            self.assertIn("tce_depth", report["missing_requested_features"])
            self.assertEqual(report["target_column"], "label")

    def test_no_leakage_columns(self) -> None:
        preprocessor = FeaturePreprocessor(["tce_period"])
        transformed, _ = transform_split(rows(), ["tce_period"], preprocessor, fit=True)
        self.assertEqual(set(transformed[0]), {"kepid", "tce_period", "av_training_set", "label"})
        self.assertNotIn("av_pred_class", transformed[0])
        self.assertNotIn("av_pp_pc", transformed[0])

    def test_consistent_output_schemas_and_missing_handling(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = []
            for name in ("train", "validation", "test"):
                path = root / f"{name}.csv"
                with path.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows()[0]))
                    writer.writeheader()
                    writer.writerows(rows())
                paths.append(path)
            build_features(
                *paths,
                root / "features",
                root / "report.json",
                requested_features=["tce_period", "tce_duration"],
            )
            headers = []
            for name in ("train", "validation", "test"):
                with (root / "features" / f"{name}.csv").open(newline="", encoding="utf-8") as stream:
                    headers.append(next(csv.reader(stream)))
            self.assertEqual(headers[0], headers[1])
            self.assertEqual(headers[1], headers[2])
            report = json.loads((root / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["quality"]["train"]["missing_values"]["tce_period"], 1)
            self.assertEqual(report["quality"]["train"]["invalid_numeric_values"]["tce_period"], 1)

    def test_preprocessing_is_fitted_only_on_train(self) -> None:
        preprocessor = FeaturePreprocessor(["tce_period"])
        train_values, _ = transform_split(rows(), ["tce_period"], preprocessor, fit=True)
        train_statistic = preprocessor.metadata()["imputer_statistics"]["tce_period"]
        validation_values, _ = transform_split(
            [{"kepid": "9", "tce_period": "100", "av_training_set": "AFP", "label": "0"}],
            ["tce_period"],
            preprocessor,
        )
        self.assertEqual(train_statistic, 2.5)
        self.assertNotEqual(train_values[0]["tce_period"], validation_values[0]["tce_period"])
        with self.assertRaises(RuntimeError):
            FeaturePreprocessor(["tce_period"]).transform(
                __import__("numpy").array([[1.0]])
            )

    def test_physics_features_and_missing_stellar_inputs(self) -> None:
        result = _derive_physics_features([{
            "tce_period": "365.25", "tce_depth": "10000", "tce_duration": "2",
            "tce_depth_err": "5", "tce_sradius": "1", "tce_slogg": "4.438", "tce_steff": "5772",
        }])[0]
        self.assertAlmostEqual(float(result["planet_radius_est"]), 0.1)
        self.assertAlmostEqual(float(result["stellar_mass_est"]), 1.0, places=3)
        self.assertAlmostEqual(float(result["semi_major_axis"]), 1.0)
        self.assertAlmostEqual(float(result["insolation"]), 1.0)
        self.assertEqual(float(result["depth_duration_ratio"]), 5000.0)
        self.assertEqual(float(result["snr_proxy"]), 2000.0)
        absent = _derive_physics_features([{"tce_period": "2", "tce_depth": "5", "tce_duration": "1"}])[0]
        self.assertEqual(absent["semi_major_axis"], "")
        self.assertEqual(absent["stellar_mass_est"], "")


if __name__ == "__main__":
    unittest.main()
