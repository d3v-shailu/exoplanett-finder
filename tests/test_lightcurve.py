"""Offline synthetic tests for Kepler light-curve retrieval and preprocessing."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.data.lightcurve_loader import (
    RetrievalResult,
    cache_path,
    load_cached_lightcurve,
    read_training_tces,
    save_cached_lightcurve,
)
from src.preprocessing.lightcurve import (
    build_transit_mask,
    clean_observations,
    flatten_flux,
    preprocess_lightcurve,
    tce_epoch_to_bkjd,
)
from src.data.lightcurve_loader import TceRecord


class LightCurveTests(unittest.TestCase):
    """Cover offline cache, cleaning, masking, flattening, and time reference."""

    def test_training_sample_is_unique_and_training_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "train.csv"
            path.write_text(
                "kepid,tce_period,tce_time0bk,tce_duration,label\n"
                "1,2,10,2,0\n1,2,10,2,0\n2,3,11,1,1\n",
                encoding="utf-8",
            )
            records = read_training_tces(path, sample_size=2)
        self.assertEqual([record.kepid for record in records], ["1", "2"])

    def test_cache_round_trip_preserves_arrays(self) -> None:
        result = RetrievalResult("123", np.array([1.0, 2.0]), np.array([0.9, 1.0]), (1, 2), "synthetic")
        with tempfile.TemporaryDirectory() as directory:
            path = cache_path(Path(directory), "123")
            save_cached_lightcurve(result, path)
            loaded = load_cached_lightcurve(path)
        np.testing.assert_array_equal(loaded.time_bkjd, result.time_bkjd)
        np.testing.assert_array_equal(loaded.flux, result.flux)
        self.assertEqual(loaded.quarters, (1, 2))

    def test_cleaning_removes_invalid_and_collapses_duplicates(self) -> None:
        time, flux, diagnostics = clean_observations(
            np.array([2.0, 1.0, 1.0, np.nan]), np.array([1.0, 0.9, 1.1, 2.0])
        )
        np.testing.assert_array_equal(time, [1.0, 2.0])
        np.testing.assert_array_equal(flux, [1.0, 1.0])
        self.assertEqual(diagnostics["invalid_removed"], 1)
        self.assertEqual(diagnostics["duplicate_timestamps_collapsed"], 1)

    def test_bkjd_reference_and_transit_mask(self) -> None:
        tce = TceRecord("1", 2.0, 100.0, 2.0)
        self.assertEqual(tce_epoch_to_bkjd(100.0), 100.0)
        mask = build_transit_mask(np.array([99.9, 100.0, 100.1, 101.0]), tce)
        self.assertEqual(mask.tolist(), [False, True, False, False])

    def test_flattening_preserves_transit_dip(self) -> None:
        time = np.arange(0.0, 20.0, 0.02)
        flux = np.ones_like(time)
        tce = TceRecord("1", 5.0, 10.0, 2.0)
        mask = build_transit_mask(time, tce)
        flux[mask] = 0.98
        flattened = flatten_flux(time, flux, mask, window_length_cadences=101)
        self.assertLess(float(np.median(flattened[mask])), 0.99)
        self.assertTrue(np.all(np.isfinite(flattened)))

    def test_preprocess_reports_diagnostics(self) -> None:
        time = np.arange(0.0, 20.0, 0.02)
        flux = np.ones_like(time)
        result = preprocess_lightcurve(time, flux, TceRecord("1", 5.0, 10.0, 2.0), 101)
        self.assertEqual(result.diagnostics["window_length_cadences"], 101)
        self.assertIn("time_reference", result.diagnostics)


if __name__ == "__main__":
    unittest.main()
