"""Phase-fold Kepler light curves and robustly bin transit views."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from src.data.lightcurve_loader import TceRecord


@dataclass(frozen=True)
class PhaseFoldedView:
    """A normalized, median-binned phase-folded light-curve view."""

    phase: np.ndarray
    flux: np.ndarray
    counts: np.ndarray
    period_days: float
    duration_days: float
    phase_min: float
    phase_max: float
    normalization: str
    empty_bin_strategy: str


def duration_hours_to_days(duration_hours: float) -> float:
    """Convert TCE duration from hours to days."""
    if not math.isfinite(duration_hours) or duration_hours <= 0:
        raise ValueError("Transit duration must be finite and positive")
    return float(duration_hours) / 24.0


def fold_time(time_bkjd: np.ndarray, period_days: float, epoch_bkjd: float) -> np.ndarray:
    """Fold BKJD observations with the documented centered phase formula."""
    if not math.isfinite(period_days) or period_days <= 0:
        raise ValueError("Period must be finite and positive")
    if not math.isfinite(epoch_bkjd):
        raise ValueError("Epoch must be finite")
    time = np.asarray(time_bkjd, dtype=float)
    if np.any(~np.isfinite(time)):
        raise ValueError("Time values must be finite before phase folding")
    return ((time - epoch_bkjd + period_days / 2.0) % period_days) - period_days / 2.0


def normalize_flux(flux: np.ndarray) -> np.ndarray:
    """Normalize flux as ``flux / median(finite_flux) - 1``."""
    values = np.asarray(flux, dtype=float)
    finite = np.isfinite(values)
    if not np.any(finite):
        raise ValueError("Cannot normalize an array without finite flux values")
    median = float(np.median(values[finite]))
    if not math.isfinite(median) or median == 0:
        raise ValueError("Flux normalization median must be finite and non-zero")
    return values / median - 1.0


def median_bin(
    phase: np.ndarray,
    flux: np.ndarray,
    phase_min: float,
    phase_max: float,
    bin_count: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Median-bin phase/flux values; empty bins contain NaN and count zero."""
    if phase_max <= phase_min or bin_count <= 0:
        raise ValueError("Invalid phase range or bin count")
    phase_values = np.asarray(phase, dtype=float)
    flux_values = np.asarray(flux, dtype=float)
    if phase_values.size != flux_values.size:
        raise ValueError("Phase and flux arrays must have equal length")
    finite = np.isfinite(phase_values) & np.isfinite(flux_values)
    edges = np.linspace(phase_min, phase_max, bin_count + 1)
    centers = (edges[:-1] + edges[1:]) / 2.0
    indices = np.searchsorted(edges, phase_values[finite], side="right") - 1
    indices[phase_values[finite] == phase_max] = bin_count - 1
    valid = (indices >= 0) & (indices < bin_count)
    binned = np.full(bin_count, np.nan, dtype=float)
    counts = np.zeros(bin_count, dtype=int)
    finite_flux = flux_values[finite][valid]
    for index in range(bin_count):
        values = finite_flux[indices[valid] == index]
        if values.size:
            binned[index] = float(np.median(values))
            counts[index] = int(values.size)
    return centers, binned, counts


def make_phase_views(
    time_bkjd: np.ndarray,
    flux: np.ndarray,
    tce: TceRecord,
) -> tuple[PhaseFoldedView, PhaseFoldedView]:
    """Create global (2001-bin) and local (201-bin) normalized views."""
    duration_days = duration_hours_to_days(tce.duration_hours)
    phase = fold_time(time_bkjd, tce.period_days, tce.epoch_bkjd)
    normalized = normalize_flux(flux)
    global_phase, global_flux, global_counts = median_bin(
        phase, normalized, -tce.period_days / 2.0, tce.period_days / 2.0, 2001
    )
    local_limit = 4.0 * duration_days
    local_phase, local_flux, local_counts = median_bin(
        phase, normalized, -local_limit, local_limit, 201
    )
    strategy = "empty bins are NaN; counts records finite observations per bin"
    normalization = "flux / median(finite flux) - 1"
    return (
        PhaseFoldedView(
            global_phase,
            global_flux,
            global_counts,
            tce.period_days,
            duration_days,
            -tce.period_days / 2.0,
            tce.period_days / 2.0,
            normalization,
            strategy,
        ),
        PhaseFoldedView(
            local_phase,
            local_flux,
            local_counts,
            tce.period_days,
            duration_days,
            -local_limit,
            local_limit,
            normalization,
            strategy,
        ),
    )
