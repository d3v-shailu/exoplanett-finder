"""Offline tests for phase folding and robust binning."""

import unittest

import numpy as np

from src.data.lightcurve_loader import TceRecord
from src.preprocessing.phase_fold import (
    duration_hours_to_days,
    fold_time,
    make_phase_views,
    median_bin,
    normalize_flux,
)


class PhaseFoldTests(unittest.TestCase):
    """Verify scientific phase and normalization contracts."""

    def test_fold_formula_and_duration_conversion(self) -> None:
        phase = fold_time(np.array([9.0, 10.0, 11.0]), 4.0, 10.0)
        np.testing.assert_allclose(phase, [-1.0, 0.0, 1.0])
        self.assertAlmostEqual(duration_hours_to_days(2.4), 0.1)

    def test_median_bins_have_nan_empty_bins_and_counts(self) -> None:
        centers, values, counts = median_bin(
            np.array([-0.9, -0.9, 0.9]),
            np.array([1.0, 3.0, 5.0]),
            -1.0,
            1.0,
            4,
        )
        self.assertEqual(len(centers), 4)
        self.assertTrue(np.isnan(values[1]))
        self.assertEqual(counts.tolist(), [2, 0, 0, 1])
        self.assertEqual(values[0], 2.0)

    def test_views_have_required_shapes_and_normalization(self) -> None:
        time = np.linspace(0.0, 20.0, 2001)
        flux = np.ones_like(time)
        tce = TceRecord("1", 5.0, 10.0, 2.0)
        global_view, local_view = make_phase_views(time, flux, tce)
        self.assertEqual(global_view.phase.size, 2001)
        self.assertEqual(local_view.phase.size, 201)
        self.assertEqual(global_view.normalization, "flux / median(finite flux) - 1")
        self.assertTrue(np.all(np.isfinite(normalize_flux(flux))))

    def test_transit_dip_remains_in_local_view(self) -> None:
        time = np.linspace(0.0, 20.0, 5001)
        flux = np.ones_like(time)
        tce = TceRecord("1", 5.0, 10.0, 2.0)
        phase = fold_time(time, tce.period_days, tce.epoch_bkjd)
        flux[np.abs(phase) < 0.02] = 0.98
        _, local_view = make_phase_views(time, flux, tce)
        self.assertLess(float(np.nanmin(local_view.flux)), -0.01)


if __name__ == "__main__":
    unittest.main()
