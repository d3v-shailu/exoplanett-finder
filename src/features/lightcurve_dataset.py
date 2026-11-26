"""Generate training-only phase-folded Kepler light-curve datasets and figures."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any, Sequence

import matplotlib.pyplot as plt
import numpy as np

from src.data.lightcurve_loader import (
    DEFAULT_CACHE_DIR,
    TceRecord,
    cache_path,
    load_cached_lightcurve,
    read_training_tces,
)
from src.preprocessing.lightcurve import clean_observations, preprocess_lightcurve
from src.preprocessing.phase_fold import make_phase_views, normalize_flux

LOGGER = logging.getLogger(__name__)
DEFAULT_OUTPUT_DIR = Path("data/processed/lightcurves")
DEFAULT_FIGURE_DIR = Path("outputs/figures/lightcurves")
DEFAULT_REPORT = Path("outputs/metrics/lightcurve_dataset_report.json")


def _save_plot(path: Path, x: np.ndarray, y: np.ndarray, title: str, xlabel: str) -> None:
    """Save one deterministic line plot, omitting non-finite points."""
    path.parent.mkdir(parents=True, exist_ok=True)
    finite = np.isfinite(x) & np.isfinite(y)
    figure, axis = plt.subplots(figsize=(10, 4))
    axis.plot(x[finite], y[finite], linewidth=0.8)
    axis.set(title=title, xlabel=xlabel, ylabel="Normalized flux")
    axis.grid(alpha=0.25)
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def _plot_views(
    kepid: str,
    raw_time: np.ndarray,
    raw_flux: np.ndarray,
    clean_time: np.ndarray,
    clean_flux: np.ndarray,
    flattened: np.ndarray,
    global_view: Any,
    local_view: Any,
    figure_dir: Path,
) -> list[str]:
    """Write raw, cleaned, flattened, global, and local plots for one KIC."""
    names = [
        f"kic_{kepid}_raw.png",
        f"kic_{kepid}_cleaned.png",
        f"kic_{kepid}_flattened.png",
        f"kic_{kepid}_global_phase.png",
        f"kic_{kepid}_local_transit.png",
    ]
    _save_plot(figure_dir / names[0], raw_time, normalize_flux(raw_flux), f"KIC {kepid} raw", "BKJD")
    _save_plot(
        figure_dir / names[1],
        clean_time,
        normalize_flux(clean_flux),
        f"KIC {kepid} cleaned",
        "BKJD",
    )
    _save_plot(
        figure_dir / names[2],
        clean_time,
        flattened - np.nanmedian(flattened),
        f"KIC {kepid} flattened",
        "BKJD",
    )
    _save_plot(
        figure_dir / names[3],
        global_view.phase,
        global_view.flux,
        f"KIC {kepid} global phase fold",
        "Phase (days)",
    )
    _save_plot(
        figure_dir / names[4],
        local_view.phase,
        local_view.flux,
        f"KIC {kepid} local transit view",
        "Phase (days)",
    )
    return [str(figure_dir / name) for name in names]


def build_training_dataset(
    training_path: Path = Path("data/processed/train.csv"),
    cache_dir: Path = DEFAULT_CACHE_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    figure_dir: Path = DEFAULT_FIGURE_DIR,
    report_path: Path = DEFAULT_REPORT,
    sample_size: int = 5,
) -> dict[str, Any]:
    """Build phase-folded arrays and plots from cached training light curves only."""
    records = read_training_tces(training_path, sample_size)
    successful: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    for tce in records:
        try:
            cached = load_cached_lightcurve(cache_path(cache_dir, tce.kepid))
            if cached.kepid != tce.kepid:
                raise ValueError("Cache KIC ID does not match training metadata")
            clean_time, clean_flux, cleaning = clean_observations(
                cached.time_bkjd, cached.flux
            )
            processed = preprocess_lightcurve(clean_time, clean_flux, tce)
            global_view, local_view = make_phase_views(
                processed.time_bkjd, processed.flux, tce
            )
            output_dir.mkdir(parents=True, exist_ok=True)
            array_path = output_dir / f"kic_{tce.kepid}.npz"
            np.savez_compressed(
                array_path,
                kepid=np.asarray(tce.kepid),
                time_bkjd=processed.time_bkjd,
                flux_flattened=processed.flux,
                global_phase=global_view.phase,
                global_flux=global_view.flux,
                global_counts=global_view.counts,
                local_phase=local_view.phase,
                local_flux=local_view.flux,
                local_counts=local_view.counts,
            )
            figures = _plot_views(
                tce.kepid,
                cached.time_bkjd,
                cached.flux,
                processed.time_bkjd,
                clean_flux,
                processed.flux,
                global_view,
                local_view,
                figure_dir,
            )
            successful.append(
                {
                    "kepid": tce.kepid,
                    "period_days": tce.period_days,
                    "epoch_bkjd": tce.epoch_bkjd,
                    "duration_hours": tce.duration_hours,
                    "duration_days": global_view.duration_days,
                    "valid_point_count": int(processed.time_bkjd.size),
                    "global_bin_coverage": int(np.count_nonzero(global_view.counts)),
                    "local_bin_coverage": int(np.count_nonzero(local_view.counts)),
                    "array_path": str(array_path),
                    "figure_paths": figures,
                    "cleaning": cleaning,
                    "processing_status": "success",
                    "time_reference": "BKJD = BJD - 2454833; no epoch offset applied",
                    "normalization": global_view.normalization,
                    "empty_bin_strategy": global_view.empty_bin_strategy,
                }
            )
        except (OSError, ValueError, RuntimeError) as error:
            failed.append({"kepid": tce.kepid, "error": str(error)})
            LOGGER.error("KIC %s failed: %s", tce.kepid, error)
    report = {
        "training_input": str(training_path),
        "sample_size_requested": sample_size,
        "successful": successful,
        "failed": failed,
        "successful_count": len(successful),
        "failed_count": len(failed),
        "validation_test_data_used": False,
        "phase_formula": "((time - epoch + period/2) % period) - period/2",
        "global_bins": 2001,
        "local_bins": 201,
        "local_range": "[-4 * duration_days, 4 * duration_days]",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """Run the training-only light-curve dataset pipeline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=Path("data/processed/train.csv"))
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--figure-dir", type=Path, default=DEFAULT_FIGURE_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--sample-size", type=int, default=5)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        report = build_training_dataset(
            args.training,
            args.cache_dir,
            args.output_dir,
            args.figure_dir,
            args.report,
            args.sample_size,
        )
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("Light-curve dataset generation failed: %s", error)
        return 1
    LOGGER.info(
        "Dataset generation complete: %d successful, %d failed",
        report["successful_count"],
        report["failed_count"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
