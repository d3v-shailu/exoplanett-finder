"""Retrieve and cache training-only Kepler long-cadence light curves."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

from src.features.atomic_io import exclusive_publish

LOGGER = logging.getLogger(__name__)
DEFAULT_SAMPLE_SIZE = 5
DEFAULT_CACHE_DIR = Path("data/raw/lightcurves")
DEFAULT_DIAGNOSTICS = Path("outputs/metrics/lightcurve_retrieval_report.json")


@dataclass(frozen=True)
class TceRecord:
    """TCE parameters required for transit masking."""

    kepid: str
    period_days: float
    epoch_bkjd: float
    duration_hours: float


@dataclass(frozen=True)
class RetrievalResult:
    """Cached or newly downloaded light-curve arrays and quarter metadata."""

    kepid: str
    time_bkjd: np.ndarray
    flux: np.ndarray
    quarters: tuple[int, ...]
    source: str


def read_training_tces(path: Path, sample_size: int = DEFAULT_SAMPLE_SIZE) -> list[TceRecord]:
    """Read the first unique KIC IDs from training data only."""
    if sample_size <= 0:
        raise ValueError("sample_size must be positive")
    if not path.is_file():
        raise FileNotFoundError(f"Training split does not exist: {path}")
    records: list[TceRecord] = []
    seen: set[str] = set()
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            kepid = (row.get("kepid") or "").strip()
            if not kepid or kepid in seen:
                continue
            try:
                record = TceRecord(
                    kepid=kepid,
                    period_days=float(row["tce_period"]),
                    epoch_bkjd=float(row["tce_time0bk"]),
                    duration_hours=float(row["tce_duration"]),
                )
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Invalid TCE parameters for KIC {kepid}") from error
            if record.period_days <= 0 or record.duration_hours <= 0:
                raise ValueError(f"Non-positive TCE period/duration for KIC {kepid}")
            records.append(record)
            seen.add(kepid)
            if len(records) == sample_size:
                break
    if not records:
        raise ValueError("Training split contains no usable TCE records")
    return records


def cache_path(cache_dir: Path, kepid: str) -> Path:
    """Return the deterministic NPZ cache path for a KIC."""
    return cache_dir / f"kic_{kepid}.npz"


def save_cached_lightcurve(result: RetrievalResult, path: Path) -> None:
    """Persist time, flux, and quarter arrays without modifying source data."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if result.time_bkjd.size == 0 or result.time_bkjd.size != result.flux.size:
        raise ValueError("Cannot cache empty or mismatched light-curve arrays")
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", suffix=".npz", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        np.savez_compressed(
            temporary_path,
            kepid=np.asarray(result.kepid),
            time_bkjd=result.time_bkjd,
            flux=result.flux,
            quarters=np.asarray(result.quarters, dtype=int),
        )
        with np.load(temporary_path, allow_pickle=False) as archive:
            required = {"kepid", "time_bkjd", "flux", "quarters"}
            if not required.issubset(archive.files):
                raise ValueError("Temporary cache failed schema validation")
            if str(archive["kepid"].item()) != result.kepid:
                raise ValueError("Temporary cache failed KIC validation")
            if archive["time_bkjd"].size != archive["flux"].size:
                raise ValueError("Temporary cache failed length validation")
        exclusive_publish(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def load_cached_lightcurve(path: Path) -> RetrievalResult:
    """Load a cached light curve and validate its arrays."""
    with np.load(path, allow_pickle=False) as archive:
        required = {"kepid", "time_bkjd", "flux", "quarters"}
        if not required.issubset(archive.files):
            raise ValueError(f"Invalid light-curve cache schema: {path}")
        return RetrievalResult(
            kepid=str(archive["kepid"].item()),
            time_bkjd=np.asarray(archive["time_bkjd"], dtype=float),
            flux=np.asarray(archive["flux"], dtype=float),
            quarters=tuple(int(value) for value in archive["quarters"].tolist()),
            source="cache",
        )


def _collection_to_result(kepid: str, collection: Any) -> RetrievalResult:
    """Stitch a Lightkurve collection and extract finite arrays."""
    if len(collection) == 0:
        raise ValueError(f"MAST returned no light curves for KIC {kepid}")
    quarters = tuple(
        sorted(
            {
                int(getattr(item, "quarter"))
                for item in collection
                if getattr(item, "quarter", None) is not None
            }
        )
    )
    stitched = collection.stitch()
    time = np.asarray(stitched.time.value, dtype=float)
    flux = np.asarray(stitched.flux.value, dtype=float)
    return RetrievalResult(kepid, time, flux, quarters, "mast")


def validate_fits_download(download_dir: Path) -> list[Path]:
    """Validate every downloaded FITS file in an isolated directory."""
    try:
        from astropy.io import fits
    except ImportError as error:
        raise RuntimeError("Astropy is required to validate downloaded FITS files") from error
    fits_paths = sorted(download_dir.rglob("*.fits"))
    if not fits_paths:
        raise ValueError(f"No FITS files were downloaded to {download_dir}")
    for path in fits_paths:
        try:
            with fits.open(
                path,
                mode="readonly",
                memmap=False,
                checksum=True,
                verify="exception",
            ) as hdul:
                if len(hdul) < 2:
                    raise ValueError("FITS file has fewer than two HDUs")
                if not any(hdu.data is not None for hdu in hdul):
                    raise ValueError("FITS file contains no readable data HDU")
                for hdu in hdul:
                    if hdu.data is not None:
                        _ = hdu.data.shape
        except Exception as error:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            raise ValueError(
                f"Invalid FITS download {path} (size={path.stat().st_size}, "
                f"sha256={digest}): {type(error).__name__}: {error}"
            ) from error
    return fits_paths


def retrieve_lightcurve(
    kepid: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    download_dir: Path | None = None,
) -> RetrievalResult:
    """Retrieve Kepler long-cadence observations through Lightkurve and cache them."""
    path = cache_path(cache_dir, kepid)
    if path.is_file():
        return load_cached_lightcurve(path)
    try:
        from lightkurve import search_lightcurve
    except ImportError as error:
        raise RuntimeError(
            "Lightkurve is required for MAST retrieval; install requirements.txt"
        ) from error
    try:
        search_result = search_lightcurve(f"KIC {kepid}", mission="Kepler", cadence="long")
        collection = search_result.download_all(
            download_dir=str(download_dir) if download_dir is not None else None
        )
        if download_dir is not None:
            validate_fits_download(download_dir)
        result = _collection_to_result(kepid, collection)
        save_cached_lightcurve(result, path)
        return result
    except Exception as error:
        raise RuntimeError(
            f"Failed to retrieve Kepler long-cadence data for KIC {kepid}: {error}"
        ) from error


def retrieve_training_sample(
    training_path: Path = Path("data/processed/train.csv"),
    cache_dir: Path = DEFAULT_CACHE_DIR,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    diagnostics_path: Path = DEFAULT_DIAGNOSTICS,
) -> dict[str, Any]:
    """Retrieve a small training-only sample and write retrieval diagnostics."""
    from src.preprocessing.lightcurve import preprocess_lightcurve

    records = read_training_tces(training_path, sample_size)
    successful: list[dict[str, Any]] = []
    failed: list[dict[str, str]] = []
    preprocessing: list[dict[str, Any]] = []
    for record in records:
        try:
            result = retrieve_lightcurve(record.kepid, cache_dir)
            processed = preprocess_lightcurve(
                result.time_bkjd,
                result.flux,
                record,
            )
            successful.append(
                {
                    "kepid": record.kepid,
                    "source": result.source,
                    "quarter_count": len(result.quarters),
                    "quarters": list(result.quarters),
                    "observation_count": int(result.time_bkjd.size),
                }
            )
            preprocessing.append(
                {
                    "kepid": record.kepid,
                    **processed.diagnostics,
                }
            )
            LOGGER.info("Retrieved KIC %s (%d quarters)", record.kepid, len(result.quarters))
        except (OSError, RuntimeError, ValueError) as error:
            failed.append({"kepid": record.kepid, "error": str(error)})
            LOGGER.error("KIC %s failed: %s", record.kepid, error)
    report: dict[str, Any] = {
        "training_input": str(training_path),
        "sample_size_requested": sample_size,
        "kic_ids_requested": [record.kepid for record in records],
        "successful": successful,
        "failed": failed,
        "preprocessing": preprocessing,
        "successful_count": len(successful),
        "failed_count": len(failed),
        "quarter_counts": {item["kepid"]: item["quarter_count"] for item in successful},
        "validation_test_data_used": False,
    }
    diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
    diagnostics_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    preprocessing_path = diagnostics_path.with_name("lightcurve_preprocessing_report.json")
    preprocessing_path.write_text(
        json.dumps(
            {
                "training_input": str(training_path),
                "preprocessing": preprocessing,
                "validation_test_data_used": False,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """Run training-only light-curve retrieval."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=Path("data/processed/train.csv"))
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--diagnostics", type=Path, default=DEFAULT_DIAGNOSTICS)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        report = retrieve_training_sample(
            args.training, args.cache_dir, args.sample_size, args.diagnostics
        )
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("Light-curve retrieval failed: %s", error)
        return 1
    LOGGER.info(
        "Light-curve retrieval complete: %d successful, %d failed",
        report["successful_count"],
        report["failed_count"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
