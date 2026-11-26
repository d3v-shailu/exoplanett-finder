"""Offline tests for cached light-curve dataset generation."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.data.lightcurve_loader import RetrievalResult, save_cached_lightcurve
from src.features.lightcurve_dataset import build_training_dataset


class LightCurveDatasetTests(unittest.TestCase):
    """Verify training-only array, metadata, and figure generation."""

    def test_builds_arrays_figures_and_report_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            training = root / "train.csv"
            training.write_text(
                "kepid,tce_period,tce_time0bk,tce_duration,label\n"
                "123,5,10,2,1\n",
                encoding="utf-8",
            )
            time = np.linspace(0.0, 20.0, 1001)
            flux = np.ones_like(time)
            phase = ((time - 10.0 + 2.5) % 5.0) - 2.5
            flux[np.abs(phase) < 0.04] = 0.98
            save_cached_lightcurve(
                RetrievalResult("123", time, flux, (1,), "synthetic"),
                root / "cache" / "kic_123.npz",
            )
            report_path = root / "report.json"
            report = build_training_dataset(
                training,
                root / "cache",
                root / "arrays",
                root / "figures",
                report_path,
                sample_size=1,
            )
            self.assertEqual(report["successful_count"], 1)
            self.assertEqual(report["failed_count"], 0)
            self.assertTrue((root / "arrays" / "kic_123.npz").is_file())
            self.assertEqual(len(list((root / "figures").glob("*.png"))), 5)
            with np.load(root / "arrays" / "kic_123.npz") as saved:
                self.assertEqual(saved["global_phase"].size, 2001)
                self.assertEqual(saved["local_phase"].size, 201)
                self.assertNotIn("label", saved.files)
            self.assertEqual(json.loads(report_path.read_text())["validation_test_data_used"], False)

    def test_missing_cache_is_reported_as_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            training = root / "train.csv"
            training.write_text(
                "kepid,tce_period,tce_time0bk,tce_duration,label\n"
                "999,5,10,2,0\n",
                encoding="utf-8",
            )
            report = build_training_dataset(
                training,
                root / "cache",
                root / "arrays",
                root / "figures",
                root / "report.json",
                sample_size=1,
            )
            self.assertEqual(report["successful_count"], 0)
            self.assertEqual(report["failed_count"], 1)
            self.assertIn("cache", report["failed"][0]["error"])


if __name__ == "__main__":
    unittest.main()
