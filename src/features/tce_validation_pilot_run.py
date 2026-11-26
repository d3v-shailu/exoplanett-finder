"""Execute the approved isolated TCE validation pilot."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import multiprocessing
import os
import queue
import shutil
import tempfile
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from src.features.atomic_io import canonical_path, exclusive_publish, recovery_lock
from src.data.lightcurve_loader import (
    DEFAULT_CACHE_DIR,
    RetrievalResult,
    TceRecord,
    cache_path,
    load_cached_lightcurve,
    retrieve_lightcurve,
)
from src.features.tce_lightcurve_pilot import _safe_sample_name
from src.features.tce_validation_pilot import read_manifest
from src.preprocessing.lightcurve import preprocess_lightcurve
from src.preprocessing.phase_fold import make_phase_views

LOGGER = logging.getLogger(__name__)
DEFAULT_SELECTION = Path("outputs/metrics/tce_validation_pilot_selection.json")
DEFAULT_OUTPUT_DIR = Path("data/processed/lightcurves_tce/validation_pilot")
DEFAULT_REPORT_JSON = Path("outputs/metrics/tce_validation_pilot_report.json")
DEFAULT_REPORT_MD = Path("outputs/metrics/tce_validation_pilot_report.md")
DEFAULT_RETRIES = 3
DEFAULT_RETRY_DELAY_SECONDS = 2.0
DEFAULT_RETRIEVAL_TIMEOUT_SECONDS = 180.0
DEFAULT_LOCK_PATH = Path("outputs/metrics/.recovery.lock")


def _validate_selection(
    selection_path: Path, manifest_path: Path, cache_dir: Path
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Validate the approved KIC/TCE selection before any retrieval."""
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    if selection.get("selected_kic_count") != 120:
        raise ValueError("Approved selection must contain exactly 120 KICs")
    selected_kics = [str(value) for value in selection["selected_kics"]]
    if len(selected_kics) != len(set(selected_kics)):
        raise ValueError("Approved selection contains duplicate KICs")
    if selection.get("network_retrieval_performed") or selection.get("arrays_generated"):
        raise ValueError("Selection report is not a pre-retrieval proposal")
    manifest_records = read_manifest(manifest_path)
    by_kic: dict[str, list[dict[str, Any]]] = defaultdict(list)
    manifest_kics = {str(row["kepid"]) for row in manifest_records}
    unexpected = set(selected_kics) - manifest_kics
    if unexpected:
        raise ValueError(f"Selection contains unexpected KICs: {sorted(unexpected)}")
    for row in manifest_records:
        if str(row["kepid"]) in selected_kics:
            by_kic[str(row["kepid"])].append(row)
    selected_tce_ids = {
        str(row["sample_id"]) for rows in by_kic.values() for row in rows
    }
    if len(selected_tce_ids) != selection["selected_tce_count"]:
        raise ValueError("Selection TCE count does not match the manifest")
    for kepid, rows in by_kic.items():
        if len({str(row["split"]) for row in rows}) != 1:
            raise ValueError(f"Selected KIC {kepid} has split leakage")
    valid_cache_kics = {
        path.stem.removeprefix("kic_")
        for path in cache_dir.glob("kic_*.npz")
        if _validated_cache(cache_dir, path.stem.removeprefix("kic_"))
    }
    expected_hits = set(selection["cache_audit"]["valid_cache_kics_in_directory"])
    unexpected_cached_kics = valid_cache_kics - set(selected_kics)
    if unexpected_cached_kics:
        raise ValueError(
            "Current cache contains KICs outside the approved selection: "
            f"{sorted(unexpected_cached_kics)}"
        )
    if not expected_hits <= valid_cache_kics:
        raise ValueError("An approved pre-existing cache is no longer valid")
    return selection, by_kic


def _validated_cache(cache_dir: Path, kepid: str) -> bool:
    """Validate one cache without modifying it."""
    try:
        result = load_cached_lightcurve(cache_path(cache_dir, kepid))
    except (OSError, ValueError, TypeError, zipfile.BadZipFile):
        return False
    return (
        result.kepid == kepid
        and result.time_bkjd.size == result.flux.size
        and result.time_bkjd.size > 0
    )


def _cleanup_cache_temporary_files(cache_dir: Path, kepid: str) -> None:
    """Remove only temporary cache files belonging to one KIC."""
    cache_name = cache_path(cache_dir, kepid).name
    for path in cache_dir.glob(f".{cache_name}.*.npz"):
        try:
            path.unlink()
        except OSError:
            LOGGER.warning("Could not remove temporary cache file %s", path)


def _attempt_file_diagnostics(download_dir: Path) -> str:
    """Summarize attempt-owned FITS files without modifying them."""
    details: list[str] = []
    for path in sorted(download_dir.rglob("*.fits")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        details.append(f"{path.name}:size={path.stat().st_size}:sha256={digest}")
    return "; ".join(details) or "no FITS files found"


def _attempt_file_records(download_dir: Path) -> list[dict[str, Any]]:
    """Return immutable diagnostics for FITS files before attempt cleanup."""
    records: list[dict[str, Any]] = []
    for path in sorted(download_dir.rglob("*.fits")):
        records.append({
            "path": str(path),
            "size_bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
    return records


def _cleanup_attempt_directory(download_dir: Path) -> None:
    """Remove only the isolated directory created for one retrieval attempt."""
    shutil.rmtree(download_dir, ignore_errors=False)


def _output_path(output_dir: Path, row: Mapping[str, Any]) -> Path:
    """Return the stable output path for one approved sample."""
    return output_dir / str(row["split"]) / _safe_sample_name(str(row["sample_id"]))


def _validated_output(path: Path, sample_id: str) -> bool:
    """Validate an existing TCE array without modifying it."""
    required = {
        "sample_id",
        "global_phase",
        "global_flux",
        "global_counts",
        "local_phase",
        "local_flux",
        "local_counts",
    }
    try:
        with np.load(path, allow_pickle=False) as archive:
            if not required.issubset(archive.files):
                return False
            if str(archive["sample_id"].item()) != sample_id:
                return False
            if archive["global_flux"].shape != (2001,) or archive["local_flux"].shape != (201,):
                return False
            if archive["global_phase"].shape != (2001,) or archive["local_phase"].shape != (201,):
                return False
            if archive["global_counts"].shape != (2001,) or archive["local_counts"].shape != (201,):
                return False
            return True
    except (OSError, ValueError, TypeError, zipfile.BadZipFile):
        return False


def _write_array_atomically(path: Path, arrays: Mapping[str, Any]) -> None:
    """Validate and atomically publish one new TCE array."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if _validated_output(path, str(np.asarray(arrays["sample_id"]).item())):
            raise FileExistsError(f"Valid output already exists: {path}")
        raise ValueError(f"Existing output is invalid and cannot be replaced: {path}")
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", suffix=".npz", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        np.savez_compressed(temporary_path, **arrays)
        if not _validated_output(temporary_path, str(np.asarray(arrays["sample_id"]).item())):
            raise ValueError("Temporary TCE array failed validation")
        exclusive_publish(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _write_text_atomically(path: Path, text: str) -> None:
    """Atomically publish a report or remove the temporary file on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp",
            mode="w", encoding="utf-8", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _retrieval_status_for_source(source: str | None) -> str:
    """Map an observed retrieval source to an accurate status."""
    if source == "cache":
        return "cache_reuse"
    if source == "mast":
        return "download_success"
    return "retrieval_success"


def _retrieval_status_for_result(result: RetrievalResult) -> str:
    """Map a retrieval result to an accurate retrieval status."""
    return _retrieval_status_for_source(result.source)


def _retrieve_with_retries(
    kepid: str,
    cache_dir: Path,
    retries: int,
    retry_delay_seconds: float,
    retrieval_timeout_seconds: float,
    provenance: list[dict[str, Any]] | None = None,
    *,
    pre_attempt_gate: Any = None,
) -> tuple[RetrievalResult, str, int]:
    """Load a valid cache or retry retrieval for a missing KIC."""
    path = cache_path(cache_dir, kepid)
    if _validated_cache(cache_dir, kepid):
        return load_cached_lightcurve(path), "cache_hit", 0
    if path.is_file():
        raise ValueError(
            f"Existing cache is invalid and requires explicit authorization: {path}"
        )
    errors: list[str] = []
    for attempt in range(1, retries + 1):
        if pre_attempt_gate is not None:
            pre_attempt_gate()
        try:
            result = _retrieve_once_bounded(
                kepid, cache_dir, retrieval_timeout_seconds, provenance=provenance
            )
            if result.kepid != kepid or result.time_bkjd.size != result.flux.size:
                raise ValueError("Retrieved cache identity or array lengths are invalid")
            return result, _retrieval_status_for_result(result), attempt
        except (OSError, RuntimeError, ValueError, TypeError) as error:
            errors.append(f"attempt {attempt}: {error}")
            LOGGER.warning("KIC %s retrieval failed: %s", kepid, error)
            if attempt < retries:
                time.sleep(retry_delay_seconds)
    raise RuntimeError("; ".join(errors))


def _retrieve_worker_payload(
    kepid: str, cache_dir: Path, download_dir: Path
) -> dict[str, Any]:
    """Perform one retrieval and return a picklable provenance payload."""
    cache_file = cache_path(cache_dir, kepid)
    cache_preexisting = cache_file.is_file()
    try:
        result = retrieve_lightcurve(kepid, cache_dir, download_dir)
        fits_paths = sorted(download_dir.rglob("*.fits"))
        if result.source == "cache" or cache_preexisting:
            cache_publication = "reused"
        elif cache_file.is_file():
            cache_publication = "published"
        else:
            cache_publication = "not_published"
        return {
            "ok": True,
            "kepid": result.kepid,
            "source": result.source,
            "fits_validation": "passed" if fits_paths else "not_applicable",
            "cache_preexisting": cache_preexisting,
            "cache_publication": cache_publication,
        }
    except Exception as error:
        return {
            "ok": False,
            "error": f"{type(error).__name__}: {error}",
            "cache_preexisting": cache_preexisting,
            "cache_publication": "not_published",
        }


def _retrieve_worker(
    kepid: str, cache_dir: Path, download_dir: Path, result_channel: Any
) -> None:
    """Run one network retrieval and send one result over the supplied channel."""
    payload = _retrieve_worker_payload(kepid, cache_dir, download_dir)
    try:
        if hasattr(result_channel, "send"):
            result_channel.send(payload)
        else:
            result_channel.put(payload)
    finally:
        close = getattr(result_channel, "close", None)
        if close is not None:
            try:
                close()
            except Exception:
                pass

def _cleanup_attempt_directory_safe(download_dir: Path) -> tuple[str, str | None]:
    """Remove one attempt directory and return an explicit cleanup status."""
    try:
        _cleanup_attempt_directory(download_dir)
    except Exception as error:
        return "failure", f"{type(error).__name__}: {error}"
    return "success", None


def _astropy_status_for_error(error: BaseException | None) -> str:
    """Classify FITS validation state without claiming unperformed validation."""
    if error is None:
        return "not_applicable"
    message = str(error).lower()
    if "fits" in message:
        return "failed"
    return "not_completed"


def _retrieve_once_bounded(
    kepid: str,
    cache_dir: Path,
    timeout_seconds: float,
    *,
    provenance: list[dict[str, Any]] | None = None,
) -> RetrievalResult:
    """Retrieve one KIC with a hard timeout, validation, and cleanup evidence."""
    if timeout_seconds <= 0:
        raise ValueError("retrieval_timeout_seconds must be positive")
    download_dir = Path(
        tempfile.mkdtemp(prefix=f".lightkurve-{kepid}-", dir=cache_dir)
    )
    context = multiprocessing.get_context("spawn")
    use_pipe = hasattr(context, "Pipe")
    parent_connection: Any = None
    child_connection: Any = None
    result_queue: Any = None
    if use_pipe:
        parent_connection, child_connection = context.Pipe(duplex=False)
        result_channel = child_connection
    else:
        result_queue = context.Queue()
        result_channel = result_queue
    process = context.Process(
        target=_retrieve_worker,
        args=(kepid, cache_dir, download_dir, result_channel),
    )
    started = time.monotonic()
    record: dict[str, Any] = {
        "attempt": len(provenance) + 1 if provenance is not None else None,
        "download_dir": str(download_dir),
        "source_fits": [],
        "source_fits_error": None,
        "source": None,
        "fits_validation": "not_completed",
        "astropy_validation": "not_completed",
        "cache_validation": "not_attempted",
        "cache_preexisting": None,
        "cache_publication": "not_attempted",
        "worker_state": "not_started",
        "cleanup_status": "not_attempted",
        "cleanup_error": None,
        "status": "failure",
        "retrieval_status": "failure",
        "error": None,
        "duration_seconds": None,
    }
    result: RetrievalResult | None = None
    error: BaseException | None = None
    cleanup_status = "not_attempted"
    cleanup_error: str | None = None
    try:
        process.start()
        if child_connection is not None:
            try:
                child_connection.close()
            except Exception as close_error:
                record["child_channel_close_error"] = (
                    f"{type(close_error).__name__}: {close_error}"
                )
        process.join(timeout_seconds)
        if process.is_alive():
            process.terminate()
            process.join()
            error = TimeoutError(
                f"Retrieval timed out after {timeout_seconds:.1f} seconds"
            )
            record["worker_state"] = "timeout"
        else:
            payload = None
            if use_pipe:
                try:
                    if parent_connection.poll(5):
                        payload = parent_connection.recv()
                except (EOFError, OSError) as receive_error:
                    record["worker_receive_error"] = (
                        f"{type(receive_error).__name__}: {receive_error}"
                    )
            else:
                try:
                    payload = result_queue.get(timeout=5)
                except TypeError:
                    # Offline test doubles may expose a no-argument get().
                    payload = result_queue.get()
                except queue.Empty:
                    payload = None
            if not isinstance(payload, dict):
                record["worker_state"] = "missing"
                error = RuntimeError("Retrieval worker produced no result")
            elif not payload.get("ok"):
                record["worker_state"] = "exception"
                error = RuntimeError(str(payload.get("error", "Retrieval failed")))
            else:
                record["worker_state"] = "success"
                record["source"] = payload.get("source")
                record["fits_validation"] = payload.get(
                    "fits_validation", "not_completed"
                )
                record["cache_preexisting"] = payload.get("cache_preexisting")
                record["cache_publication"] = payload.get(
                    "cache_publication", "not_completed"
                )
                if not _validated_cache(cache_dir, kepid):
                    error = ValueError("Retrieval completed without a valid cache")
                    record["cache_validation"] = "failed"
                else:
                    record["cache_validation"] = "passed"
                    loaded = load_cached_lightcurve(cache_path(cache_dir, kepid))
                    # The cache loader always reports source="cache". Preserve
                    # the worker's observed source so a fresh download is not
                    # mislabeled as cache reuse.
                    if record["source"] in {"mast", "cache"}:
                        result = RetrievalResult(
                            loaded.kepid,
                            loaded.time_bkjd,
                            loaded.flux,
                            loaded.quarters,
                            str(record["source"]),
                        )
                    else:
                        result = loaded
    except Exception as caught:
        error = caught
        record["worker_state"] = "exception"
    finally:
        try:
            record["source_fits"] = _attempt_file_records(download_dir)
        except Exception as source_error:
            record["source_fits_error"] = (
                f"{type(source_error).__name__}: {source_error}"
            )
        cleanup_status, cleanup_error = _cleanup_attempt_directory_safe(download_dir)
        if parent_connection is not None:
            try:
                parent_connection.close()
            except Exception as close_error:
                record["result_channel_close_error"] = (
                    f"{type(close_error).__name__}: {close_error}"
                )
        if result_queue is not None:
            try:
                result_queue.close()
                result_queue.join_thread()
            except Exception as queue_error:
                record["queue_close_error"] = (
                    f"{type(queue_error).__name__}: {queue_error}"
                )

    if error is None and record["source"] == "cache":
        record["astropy_validation"] = "skipped_cache_reuse"
    elif error is None and record["source"] == "mast":
        record["astropy_validation"] = "passed"
    elif record["cache_validation"] == "failed":
        # FITS validation may have succeeded even though cache validation
        # failed; preserve that distinction instead of claiming it did not run.
        record["astropy_validation"] = (
            record["fits_validation"]
            if record["fits_validation"] in {"passed", "failed", "not_applicable"}
            else "not_completed"
        )
    else:
        record["astropy_validation"] = _astropy_status_for_error(error)

    diagnostics = _attempt_file_diagnostics(download_dir) if download_dir.exists() else (
        "attempt directory already removed"
    )
    if error is not None and "attempt files:" not in str(error):
        error = type(error)(
            f"{error}; attempt files: {diagnostics}"
        )
    if cleanup_error is not None:
        record["cleanup_status"] = "failure"
        record["cleanup_error"] = cleanup_error
    else:
        record["cleanup_status"] = cleanup_status
    record["status"] = (
        "success"
        if error is None and cleanup_error is None and result is not None
        else "failure"
    )
    record["error"] = str(error) if error is not None else None
    record["duration_seconds"] = time.monotonic() - started
    record["retrieval_status"] = (
        _retrieval_status_for_source(record["source"])
        if error is None and result is not None
        else "failure"
    )
    if provenance is not None:
        provenance.append(record)

    if error is not None:
        raise error
    if cleanup_error is not None:
        raise RuntimeError(f"Attempt cleanup failed: {cleanup_error}")
    assert result is not None
    return result


def _ephemeris(row: Mapping[str, Any]) -> TceRecord:
    """Build a finite TCE ephemeris from manifest metadata."""
    values = {
        "period": float(row["tce_period"]),
        "epoch": float(row["tce_time0bk"]),
        "duration": float(row["tce_duration"]),
    }
    if not math.isfinite(values["period"]) or values["period"] <= 0:
        raise ValueError("Invalid TCE period")
    if not math.isfinite(values["epoch"]):
        raise ValueError("Invalid TCE epoch")
    if not math.isfinite(values["duration"]) or values["duration"] <= 0:
        raise ValueError("Invalid TCE duration")
    return TceRecord(str(row["kepid"]), values["period"], values["epoch"], values["duration"])


def _metrics(
    processed: Any,
    result: RetrievalResult,
    row: Mapping[str, Any],
    local_view: Any,
) -> dict[str, Any]:
    """Calculate diagnostic coverage and robust-noise metrics."""
    tce = _ephemeris(row)
    duration_days = tce.duration_hours / 24.0
    time_values = processed.time_bkjd
    phase = (
        (time_values - tce.epoch_bkjd + tce.period_days / 2.0)
        % tce.period_days
    ) - tce.period_days / 2.0
    near = np.abs(phase) <= duration_days / 2.0
    start_cycle = math.ceil((time_values[0] - tce.epoch_bkjd) / tce.period_days)
    end_cycle = math.floor((time_values[-1] - tce.epoch_bkjd) / tce.period_days)
    expected_centers = max(0, end_cycle - start_cycle + 1)
    observed_centers = sum(
        bool(np.any(np.abs(time_values - (tce.epoch_bkjd + cycle * tce.period_days))
                    <= duration_days / 2.0))
        for cycle in range(start_cycle, end_cycle + 1)
    )
    out_of_transit = processed.flux[~processed.transit_mask]
    center_mask = np.isfinite(local_view.flux) & (
        np.abs(local_view.phase) <= duration_days / 2.0
    )
    outside_mask = np.isfinite(local_view.flux) & (
        np.abs(local_view.phase) >= 2.0 * duration_days
    )
    center = float(np.median(local_view.flux[center_mask])) if center_mask.any() else None
    outside = float(np.median(local_view.flux[outside_mask])) if outside_mask.any() else None
    central_difference = (
        abs(center - outside) if center is not None and outside is not None else None
    )
    noise_center = float(np.median(out_of_transit))
    mad = float(1.4826 * np.median(np.abs(out_of_transit - noise_center)))
    snr_proxy = (
        central_difference / mad if central_difference is not None and mad > 0 else None
    )
    empty_fraction = float(np.mean(local_view.counts == 0))
    threshold_flags = {
        "minimum_valid_observations": int(time_values.size) >= 40000,
        "minimum_time_baseline_days": float(time_values[-1] - time_values[0]) >= 1000.0,
        "minimum_local_populated_bins": int(np.count_nonzero(local_view.counts)) >= 150,
        "minimum_near_transit_observations": int(near.sum()) >= 20,
        "maximum_local_empty_fraction": empty_fraction <= 0.25,
        "maximum_robust_noise_mad_scaled": mad <= 0.006,
        "minimum_transit_center_coverage": (
            expected_centers > 0 and observed_centers / expected_centers >= 0.5
        ),
    }
    return {
        "valid_observations": int(time_values.size),
        "time_baseline_days": float(time_values[-1] - time_values[0]),
        "available_quarters": list(result.quarters),
        "quarter_count": len(result.quarters),
        "local_populated_bins": int(np.count_nonzero(local_view.counts)),
        "local_empty_fraction": empty_fraction,
        "near_transit_observations": int(near.sum()),
        "out_of_transit_observations": int((~processed.transit_mask).sum()),
        "predicted_transit_centers": expected_centers,
        "observed_transit_centers": observed_centers,
        "transit_center_coverage": (
            float(observed_centers / expected_centers) if expected_centers else None
        ),
        "robust_mad_noise": mad,
        "transit_contrast_proxy": central_difference,
        "snr_proxy_not_mes": snr_proxy,
        "near_transit_is_cadence_count_not_event_count": True,
        "threshold_flags": threshold_flags,
        "threshold_flag_count": sum(threshold_flags.values()),
    }


def _run_validation_pilot_unlocked(
    selection_path: Path = DEFAULT_SELECTION,
    manifest_path: Path = Path("data/processed/lightcurves_tce/tce_manifest.jsonl"),
    cache_dir: Path = DEFAULT_CACHE_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    report_json: Path = DEFAULT_REPORT_JSON,
    report_md: Path = DEFAULT_REPORT_MD,
    retries: int = DEFAULT_RETRIES,
    retry_delay_seconds: float = DEFAULT_RETRY_DELAY_SECONDS,
    retrieval_timeout_seconds: float = DEFAULT_RETRIEVAL_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Execute the approved 120-KIC pilot in an isolated output directory."""
    if retries <= 0:
        raise ValueError("retries must be positive")
    selection, by_kic = _validate_selection(selection_path, manifest_path, cache_dir)
    approved_kics = sorted(str(value) for value in selection["selected_kics"])
    output_dir.mkdir(parents=True, exist_ok=True)
    kic_outcomes: list[dict[str, Any]] = []
    tce_outcomes: list[dict[str, Any]] = []
    interrupted = False
    try:
        for kepid in approved_kics:
            records = sorted(by_kic[kepid], key=lambda row: str(row["sample_id"]))
            pending_records = [
                row for row in records
                if not _validated_output(
                    _output_path(output_dir, row), str(row["sample_id"])
                )
                and not _output_path(output_dir, row).exists()
            ]
            invalid_records = [
                row for row in records
                if _output_path(output_dir, row).exists()
                and not _validated_output(
                    _output_path(output_dir, row), str(row["sample_id"])
                )
            ]
            for row in invalid_records:
                tce_outcomes.append({
                    "sample_id": row["sample_id"],
                    "kepid": kepid,
                    "split": row["split"],
                    "status": "invalid_existing",
                    "failure_reason": "Existing output failed validation; authorization required",
                })
            for row in records:
                output_path = _output_path(output_dir, row)
                if output_path.exists() and _validated_output(output_path, str(row["sample_id"])):
                    tce_outcomes.append({
                        "sample_id": row["sample_id"],
                        "kepid": kepid,
                        "split": row["split"],
                        "original_label": row["original_label"],
                        "binary_label": row["binary_label"],
                        "original_label_conflict_with_kic": row[
                            "original_label_conflict_with_kic"
                        ],
                        "binary_label_conflict_with_kic": row[
                            "binary_label_conflict_with_kic"
                        ],
                        "status": "VALID_EXISTING",
                        "array_path": str(output_path),
                    })
            if not pending_records:
                continue
            try:
                result, retrieval_status, attempts = _retrieve_with_retries(
                    kepid,
                    cache_dir,
                    retries,
                    retry_delay_seconds,
                    retrieval_timeout_seconds,
                )
                kic_outcomes.append({
                    "kepid": kepid,
                    "status": retrieval_status,
                    "attempts": attempts,
                    "source": result.source,
                    "quarter_count": len(result.quarters),
                    "observation_count": int(result.time_bkjd.size),
                    "tce_count": len(records),
                })
            except Exception as error:
                kic_outcomes.append({
                    "kepid": kepid,
                    "status": "retrieval_failure",
                    "error": f"{type(error).__name__}: {error}",
                    "tce_count": len(records),
                })
                for row in pending_records:
                    tce_outcomes.append({
                        "sample_id": row["sample_id"],
                        "kepid": kepid,
                        "split": row["split"],
                        "original_label": row["original_label"],
                        "binary_label": row["binary_label"],
                        "status": "kic_retrieval_failure",
                        "stage": "retrieval",
                        "exception_type": type(error).__name__,
                        "failure_reason": str(error),
                    })
                continue
            for row in pending_records:
                outcome = {
                    "sample_id": row["sample_id"],
                    "kepid": kepid,
                    "split": row["split"],
                    "original_label": row["original_label"],
                    "binary_label": row["binary_label"],
                    "original_label_conflict_with_kic": row[
                        "original_label_conflict_with_kic"
                    ],
                    "binary_label_conflict_with_kic": row[
                        "binary_label_conflict_with_kic"
                    ],
                    "tce_period": row["tce_period"],
                    "tce_time0bk": row["tce_time0bk"],
                    "tce_duration": row["tce_duration"],
                    "raw_cache_path": row["raw_cache_path"],
                }
                try:
                    tce = _ephemeris(row)
                    processed = preprocess_lightcurve(result.time_bkjd, result.flux, tce)
                    global_view, local_view = make_phase_views(
                        processed.time_bkjd, processed.flux, tce
                    )
                    output_path = _output_path(output_dir, row)
                    arrays = {
                        "sample_id": np.asarray(str(row["sample_id"])),
                        "kepid": np.asarray(kepid),
                        "original_label": np.asarray(str(row["original_label"])),
                        "binary_label": np.asarray(int(row["binary_label"])),
                        "split": np.asarray(str(row["split"])),
                        "tce_period": np.asarray(tce.period_days),
                        "tce_time0bk": np.asarray(tce.epoch_bkjd),
                        "tce_duration": np.asarray(tce.duration_hours),
                        "global_phase": global_view.phase,
                        "global_flux": global_view.flux,
                        "global_counts": global_view.counts,
                        "local_phase": local_view.phase,
                        "local_flux": local_view.flux,
                        "local_counts": local_view.counts,
                    }
                    _write_array_atomically(output_path, arrays)
                    outcome.update({
                        "status": "success",
                        "array_path": str(output_path),
                        "global_shape": list(global_view.flux.shape),
                        "local_shape": list(local_view.flux.shape),
                        "cache_source": result.source,
                        "preprocessing": processed.diagnostics,
                        "metrics": _metrics(processed, result, row, local_view),
                    })
                except Exception as error:
                    outcome.update({
                        "status": "processing_failure",
                        "stage": "processing",
                        "exception_type": type(error).__name__,
                        "failure_reason": str(error),
                    })
                    LOGGER.error("TCE %s failed: %s", row["sample_id"], error)
                tce_outcomes.append(outcome)
    except Exception as error:
        interrupted = True
        LOGGER.exception("Validation pilot interrupted: %s", error)
        completed = {str(item["sample_id"]) for item in tce_outcomes}
        for kepid in approved_kics:
            for row in by_kic[kepid]:
                if str(row["sample_id"]) not in completed:
                    tce_outcomes.append({
                        "sample_id": row["sample_id"],
                        "kepid": kepid,
                        "split": row["split"],
                        "status": "interrupted",
                        "stage": "runner",
                        "exception_type": type(error).__name__,
                        "failure_reason": str(error),
                    })
    report = _build_report(selection, kic_outcomes, tce_outcomes, output_dir)
    report["runner_interrupted"] = interrupted
    baseline_cache_kics = set(
        selection["cache_audit"]["valid_cache_kics_in_directory"]
    )
    current_cache_kics = {
        path.stem.removeprefix("kic_")
        for path in cache_dir.glob("kic_*.npz")
        if _validated_cache(cache_dir, path.stem.removeprefix("kic_"))
    }
    report["approved_preexisting_cache_count"] = len(baseline_cache_kics)
    report["approved_preexisting_cache_kics"] = sorted(baseline_cache_kics)
    report["new_cache_count_since_approval"] = len(
        current_cache_kics - baseline_cache_kics
    )
    report["new_cache_kics_since_approval"] = sorted(
        current_cache_kics - baseline_cache_kics
    )
    report["current_valid_cache_count"] = len(current_cache_kics)
    report["cache_reuse_count"] = len(baseline_cache_kics)
    report["new_download_count"] = len(current_cache_kics - baseline_cache_kics)
    _write_text_atomically(
        report_json, json.dumps(report, indent=2, sort_keys=True) + "\n"
    )
    _write_text_atomically(report_md, _markdown_report(report) + "\n")
    return report


def run_validation_pilot(
    selection_path: Path = DEFAULT_SELECTION,
    manifest_path: Path = Path("data/processed/lightcurves_tce/tce_manifest.jsonl"),
    cache_dir: Path = DEFAULT_CACHE_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    report_json: Path = DEFAULT_REPORT_JSON,
    report_md: Path = DEFAULT_REPORT_MD,
    retries: int = DEFAULT_RETRIES,
    retry_delay_seconds: float = DEFAULT_RETRY_DELAY_SECONDS,
    retrieval_timeout_seconds: float = DEFAULT_RETRIEVAL_TIMEOUT_SECONDS,
    lock_path: Path | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Execute the pilot while holding the exclusive recovery lock."""
    with recovery_lock(canonical_path(lock_path or DEFAULT_LOCK_PATH, root)):
        return _run_validation_pilot_unlocked(
            selection_path,
            manifest_path,
            cache_dir,
            output_dir,
            report_json,
            report_md,
            retries,
            retry_delay_seconds,
            retrieval_timeout_seconds,
        )


def _build_report(
    selection: Mapping[str, Any],
    kic_outcomes: Sequence[Mapping[str, Any]],
    tce_outcomes: Sequence[Mapping[str, Any]],
    output_dir: Path,
) -> dict[str, Any]:
    """Aggregate pilot outcomes without excluding diagnostic flags."""
    def counts(items: Sequence[Mapping[str, Any]], field: str = "status") -> dict[str, int]:
        return dict(sorted(Counter(str(item[field]) for item in items).items()))

    successful = [
        item for item in tce_outcomes
        if item["status"] in {"success", "VALID_EXISTING"}
    ]
    split_counts: dict[str, Counter[str]] = defaultdict(Counter)
    label_counts: dict[str, Counter[str]] = defaultdict(Counter)
    multiplicity_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for item in successful:
        split_counts[str(item["split"])][str(item["status"])] += 1
        label_counts[str(item["original_label"])][str(item["status"])] += 1
    for item in successful:
        multiplicity = "multi" if sum(
            other["kepid"] == item["kepid"] for other in tce_outcomes
        ) > 1 else "single"
        multiplicity_counts[multiplicity][str(item["status"])] += 1
    flag_counts = Counter(
        key
        for item in successful
        for key, passed in item.get("metrics", {}).get("threshold_flags", {}).items()
        if not passed
    )
    failure_count = sum(
        item["status"] not in {"success", "VALID_EXISTING"}
        for item in tce_outcomes
    )
    return {
        "selection_report": str(DEFAULT_SELECTION),
        "output_dir": str(output_dir),
        "approved_kic_count": len(selection["selected_kics"]),
        "approved_tce_count": int(selection["selected_tce_count"]),
        "kic_outcomes": list(kic_outcomes),
        "tce_outcomes": list(tce_outcomes),
        "kic_status_counts": counts(kic_outcomes),
        "tce_status_counts": counts(tce_outcomes),
        "cache_reuse_count": sum(item["status"] == "cache_hit" for item in kic_outcomes),
        "new_download_count": sum(item["status"] == "download_success" for item in kic_outcomes),
        "retrieval_failure_count": sum(item["status"] == "retrieval_failure" for item in kic_outcomes),
        "successful_tce_count": len(successful),
        "failed_tce_count": failure_count,
        "results_by_split": {key: dict(value) for key, value in sorted(split_counts.items())},
        "results_by_original_label": {key: dict(value) for key, value in sorted(label_counts.items())},
        "results_by_kic_multiplicity": {
            key: dict(value) for key, value in sorted(multiplicity_counts.items())
        },
        "quality_threshold_flag_counts": dict(sorted(flag_counts.items())),
        "global_bins": 2001,
        "local_bins": 201,
        "diagnostic_thresholds_only": True,
        "network_retrieval_performed": True,
        "selection_was_modified": False,
        "has_failures": failure_count > 0
        or any(item["status"] == "retrieval_failure" for item in kic_outcomes),
    }


def _markdown_report(report: Mapping[str, Any]) -> str:
    """Render a concise human-readable validation report."""
    lines = [
        "# TCE Validation Pilot Report",
        "",
        f"- Approved KICs: **{report['approved_kic_count']}**",
        f"- Approved TCEs: **{report['approved_tce_count']}**",
        f"- Cache reuse: **{report['cache_reuse_count']}**",
        f"- New downloads: **{report['new_download_count']}**",
        f"- Successful TCE folds: **{report['successful_tce_count']}**",
        f"- Failed TCE folds: **{report['failed_tce_count']}**",
        "",
        "## Retrieval and processing counts",
        "",
        f"- KIC outcomes: `{json.dumps(report['kic_status_counts'], sort_keys=True)}`",
        f"- TCE outcomes: `{json.dumps(report['tce_status_counts'], sort_keys=True)}`",
        f"- Results by split: `{json.dumps(report['results_by_split'], sort_keys=True)}`",
        f"- Results by original label: `{json.dumps(report['results_by_original_label'], sort_keys=True)}`",
        f"- Results by KIC multiplicity: `{json.dumps(report['results_by_kic_multiplicity'], sort_keys=True)}`",
        "",
        "## Diagnostic quality flags",
        "",
        "Flags are diagnostic only; no sample was automatically excluded.",
        f"`{json.dumps(report['quality_threshold_flag_counts'], sort_keys=True)}`",
        "",
        "Near-transit counts are cadence counts, not independent transit-event counts. "
        "Transit contrast and SNR values are diagnostic proxies, not formal Kepler MES "
        "and do not establish confirmed detections.",
        "",
        "## Failed outcomes",
        "",
    ]
    failures = [
        item for item in report["tce_outcomes"] if item["status"] != "success"
    ]
    if failures:
        lines.extend(
            f"- `{item['sample_id']}`: {item.get('failure_reason', 'KIC retrieval failure')}"
            for item in failures
        )
    else:
        lines.append("- None")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the approved validation pilot."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION)
    parser.add_argument("--manifest", type=Path, default=Path("data/processed/lightcurves_tce/tce_manifest.jsonl"))
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report-json", type=Path, default=DEFAULT_REPORT_JSON)
    parser.add_argument("--report-md", type=Path, default=DEFAULT_REPORT_MD)
    parser.add_argument("--retries", type=int, default=DEFAULT_RETRIES)
    parser.add_argument("--retry-delay", type=float, default=DEFAULT_RETRY_DELAY_SECONDS)
    parser.add_argument(
        "--retrieval-timeout",
        type=float,
        default=DEFAULT_RETRIEVAL_TIMEOUT_SECONDS,
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Canonical project root for the shared recovery lock.",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        report = run_validation_pilot(
            args.selection,
            args.manifest,
            args.cache_dir,
            args.output_dir,
            args.report_json,
            args.report_md,
            args.retries,
            args.retry_delay,
            args.retrieval_timeout,
            root=args.root,
        )
    except (OSError, RuntimeError, ValueError, TypeError, json.JSONDecodeError) as error:
        LOGGER.error("Validation pilot failed before completion: %s", error)
        return 1
    LOGGER.info(
        "Validation pilot complete: %d KICs, %d successful TCEs, %d failed TCEs",
        report["approved_kic_count"],
        report["successful_tce_count"],
        report["failed_tce_count"],
    )
    return 1 if report["has_failures"] or report["runner_interrupted"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
