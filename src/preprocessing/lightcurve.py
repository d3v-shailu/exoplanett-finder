"""Leakage-safe Kepler light-curve cleaning, masking, and flattening."""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from src.data.lightcurve_loader import TceRecord

LOGGER = logging.getLogger(__name__)
DEFAULT_WINDOW_LENGTH_CADENCES = 401
KEPLER_CADENCE_DAYS = 29.4244 / 1440.0


@dataclass(frozen=True)
class PreprocessedLightCurve:
    """Finite, sorted, deduplicated and transit-preserving light curve."""

    time_bkjd: np.ndarray
    flux: np.ndarray
    transit_mask: np.ndarray
    diagnostics: dict[str, Any]


def clean_observations(
    time_bkjd: np.ndarray, flux: np.ndarray
) -> tuple[np.ndarray, np.ndarray, dict[str, int]]:
    """Remove invalid points, sort by time, and median-aggregate duplicate timestamps."""
    time = np.asarray(time_bkjd, dtype=float).reshape(-1)
    values = np.asarray(flux, dtype=float).reshape(-1)
    if time.size != values.size:
        raise ValueError("Time and flux arrays must have equal length")
    finite = np.isfinite(time) & np.isfinite(values)
    removed = int(np.sum(~finite))
    time, values = time[finite], values[finite]
    if time.size == 0:
        raise ValueError("No finite light-curve observations remain")
    order = np.argsort(time, kind="stable")
    time, values = time[order], values[order]
    unique_time, inverse = np.unique(time, return_inverse=True)
    unique_flux = np.asarray(
        [np.median(values[inverse == index]) for index in range(unique_time.size)],
        dtype=float,
    )
    return unique_time, unique_flux, {
        "input_observations": int(len(time) + removed),
        "invalid_removed": removed,
        "duplicate_timestamps_collapsed": int(time.size - unique_time.size),
    }


def tce_epoch_to_bkjd(epoch_bkjd: float) -> float:
    """Convert the TCE BKJD epoch to Lightkurve's Kepler BKJD time scale.

    Lightkurve Kepler light curves expose time as BKJD (BJD - 2454833),
    matching the NASA DR24 ``tce_time0bk`` field. No numeric offset is applied.
    """
    if not math.isfinite(epoch_bkjd):
        raise ValueError("TCE epoch must be finite")
    return float(epoch_bkjd)


def build_transit_mask(time_bkjd: np.ndarray, tce: TceRecord) -> np.ndarray:
    """Mask points within half a TCE duration of each periodic transit."""
    if tce.period_days <= 0 or tce.duration_hours <= 0:
        raise ValueError("TCE period and duration must be positive")
    phase = ((np.asarray(time_bkjd) - tce_epoch_to_bkjd(tce.epoch_bkjd) + 0.5 * tce.period_days) % tce.period_days) - 0.5 * tce.period_days
    half_duration_days = tce.duration_hours / 48.0
    return np.abs(phase) <= half_duration_days


def flatten_flux(
    time_bkjd: np.ndarray,
    flux: np.ndarray,
    transit_mask: np.ndarray,
    window_length_cadences: int = DEFAULT_WINDOW_LENGTH_CADENCES,
) -> np.ndarray:
    """Divide by a rolling-median baseline fit with transit points excluded.

    The default 401-cadence window is approximately 8.25 days for Kepler
    long cadence. Transit points are replaced by interpolated non-transit
    values before baseline estimation, so flattening does not absorb transits.
    """
    if window_length_cadences < 3 or window_length_cadences % 2 == 0:
        raise ValueError("window_length_cadences must be an odd integer >= 3")
    time = np.asarray(time_bkjd, dtype=float)
    values = np.asarray(flux, dtype=float)
    mask = np.asarray(transit_mask, dtype=bool)
    if not (time.size == values.size == mask.size):
        raise ValueError("Time, flux, and transit mask lengths must match")
    if np.sum(~mask) < 3:
        raise ValueError("Insufficient out-of-transit observations for flattening")
    baseline_input = values.copy()
    baseline_input[mask] = np.interp(time[mask], time[~mask], values[~mask])
    half_window = window_length_cadences // 2
    baseline = np.empty_like(values)
    for index in range(values.size):
        left = max(0, index - half_window)
        right = min(values.size, index + half_window + 1)
        baseline[index] = np.median(baseline_input[left:right])
    if np.any(~np.isfinite(baseline)) or np.any(baseline == 0):
        raise ValueError("Unable to construct a finite non-zero flattening baseline")
    return values / baseline


def preprocess_lightcurve(
    time_bkjd: np.ndarray,
    flux: np.ndarray,
    tce: TceRecord,
    window_length_cadences: int = DEFAULT_WINDOW_LENGTH_CADENCES,
) -> PreprocessedLightCurve:
    """Clean, transit-mask, and flatten one light curve using its TCE parameters."""
    clean_time, clean_flux, diagnostics = clean_observations(time_bkjd, flux)
    mask = build_transit_mask(clean_time, tce)
    if int(np.sum(~mask)) < 3:
        raise ValueError("Insufficient out-of-transit observations after transit masking")
    flattened = flatten_flux(clean_time, clean_flux, mask, window_length_cadences)
    diagnostics = {
        **diagnostics,
        "finite_observations": int(clean_time.size),
        "transit_masked_observations": int(np.sum(mask)),
        "out_of_transit_observations": int(np.sum(~mask)),
        "window_length_cadences": window_length_cadences,
        "window_length_days_approx": window_length_cadences * KEPLER_CADENCE_DAYS,
        "time_reference": "BKJD = BJD - 2454833; no epoch offset applied",
    }
    return PreprocessedLightCurve(clean_time, flattened, mask, diagnostics)


def write_preprocessing_diagnostics(
    diagnostics: dict[str, Any], path: Path = Path("outputs/metrics/lightcurve_preprocessing_report.json")
) -> None:
    """Persist preprocessing diagnostics without writing model data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(diagnostics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
