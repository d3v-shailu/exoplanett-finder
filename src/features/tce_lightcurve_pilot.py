"""Retrieve and phase-fold a deterministic, small TCE-level pilot."""

from __future__ import annotations

import argparse
import json
import logging
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from src.data.lightcurve_loader import (
    DEFAULT_CACHE_DIR,
    TceRecord,
    cache_path,
    retrieve_lightcurve,
)
from src.preprocessing.lightcurve import preprocess_lightcurve
from src.preprocessing.phase_fold import make_phase_views

LOGGER = logging.getLogger(__name__)
DEFAULT_MANIFEST = Path("data/processed/lightcurves_tce/tce_manifest.jsonl")
DEFAULT_OUTPUT_DIR = Path("data/processed/lightcurves_tce/pilot")
DEFAULT_SELECTION_REPORT = Path("outputs/metrics/tce_lightcurve_pilot_selection.json")
DEFAULT_REPORT = Path("outputs/metrics/tce_lightcurve_pilot_report.json")
DEFAULT_PILOT_SIZE = 12


def _read_manifest(path: Path) -> list[dict[str, Any]]:
    """Read and validate the JSONL TCE manifest."""
    if not path.is_file():
        raise FileNotFoundError(f"TCE manifest does not exist: {path}")
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError(f"TCE manifest is empty: {path}")
    return records


def _selection_priority(
    record: Mapping[str, Any], cache_dir: Path
) -> tuple[int, str]:
    """Order candidates so pilot coverage includes scientifically useful cases."""
    kepid = str(record["kepid"])
    cache_exists = cache_path(cache_dir, kepid).is_file()
    if cache_exists:
        priority = 0
    elif record.get("binary_label_conflict_with_kic"):
        priority = 1
    elif record.get("original_label_conflict_with_kic"):
        priority = 2
    elif int(record.get("tce_count_for_kic", 1)) > 1:
        priority = 3
    else:
        priority = 4
    return priority, kepid


def select_pilot_kics(
    records: Sequence[Mapping[str, Any]],
    cache_dir: Path = DEFAULT_CACHE_DIR,
    pilot_size: int = DEFAULT_PILOT_SIZE,
) -> tuple[list[str], dict[str, list[str]]]:
    """Select deterministic KICs covering cache, multiplicity, conflicts, and splits."""
    if pilot_size <= 0:
        raise ValueError("pilot_size must be positive")
    by_kic: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_kic[str(record["kepid"])].append(dict(record))
    if pilot_size > len(by_kic):
        raise ValueError("pilot_size exceeds the number of manifest KICs")

    ordered_kics = sorted(
        by_kic,
        key=lambda kepid: _selection_priority(by_kic[kepid][0], cache_dir),
    )
    selected: list[str] = []

    def add_first(predicate: Any) -> None:
        for kepid in ordered_kics:
            if kepid not in selected and predicate(by_kic[kepid]):
                selected.append(kepid)
                return

    add_first(lambda rows: any(cache_path(cache_dir, rows[0]["kepid"]).is_file() for _ in rows))
    add_first(lambda rows: any(int(row.get("tce_count_for_kic", 1)) > 1 for row in rows))
    add_first(lambda rows: any(row.get("original_label_conflict_with_kic") for row in rows))
    add_first(lambda rows: any(row.get("binary_label_conflict_with_kic") for row in rows))
    for split in ("train", "validation", "test"):
        add_first(lambda rows, split=split: any(row.get("split") == split for row in rows))
    add_first(lambda rows: any(not cache_path(cache_dir, rows[0]["kepid"]).is_file() for _ in rows))

    for kepid in ordered_kics:
        if len(selected) >= pilot_size:
            break
        if kepid not in selected:
            selected.append(kepid)

    selected = sorted(selected)
    selection = {
        kepid: sorted(
            str(row["sample_id"])
            for row in by_kic[kepid]
            if str(row["kepid"]) == kepid
        )
        for kepid in selected
    }
    return selected, selection


def _safe_sample_name(sample_id: str) -> str:
    """Encode a sample ID into a collision-safe deterministic filename."""
    return sample_id.replace(":", "__") + ".npz"


def _finite_ephemeris(record: Mapping[str, Any]) -> TceRecord:
    """Construct and validate the exact ephemeris used for one TCE."""
    values = {
        "period": float(record["tce_period"]),
        "epoch": float(record["tce_time0bk"]),
        "duration": float(record["tce_duration"]),
    }
    if not all(math.isfinite(value) for value in values.values()):
        raise ValueError("TCE ephemeris contains non-finite values")
    if values["period"] <= 0 or values["duration"] <= 0:
        raise ValueError("TCE period and duration must be positive")
    return TceRecord(
        kepid=str(record["kepid"]),
        period_days=values["period"],
        epoch_bkjd=values["epoch"],
        duration_hours=values["duration"],
    )


def _save_tce_views(
    record: Mapping[str, Any],
    global_view: Any,
    local_view: Any,
    output_dir: Path,
) -> Path:
    """Save one collision-safe TCE array with identity and ephemeris metadata."""
    split_dir = output_dir / str(record["split"])
    path = split_dir / _safe_sample_name(str(record["sample_id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        sample_id=np.asarray(str(record["sample_id"])),
        kepid=np.asarray(str(record["kepid"])),
        tce_plnt_num=np.asarray(str(record["tce_plnt_num"])),
        tce_period=np.asarray(float(record["tce_period"])),
        tce_time0bk=np.asarray(float(record["tce_time0bk"])),
        tce_duration=np.asarray(float(record["tce_duration"])),
        global_phase=global_view.phase,
        global_flux=global_view.flux,
        global_counts=global_view.counts,
        local_phase=local_view.phase,
        local_flux=local_view.flux,
        local_counts=local_view.counts,
    )
    return path


def build_tce_pilot(
    manifest_path: Path = DEFAULT_MANIFEST,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    selection_report_path: Path = DEFAULT_SELECTION_REPORT,
    report_path: Path = DEFAULT_REPORT,
    pilot_size: int = DEFAULT_PILOT_SIZE,
) -> dict[str, Any]:
    """Retrieve each selected KIC once and fold every selected TCE independently."""
    records = _read_manifest(manifest_path)
    selected_kics, selected_samples = select_pilot_kics(records, cache_dir, pilot_size)
    selected_set = set(selected_kics)
    selected_records = [record for record in records if str(record["kepid"]) in selected_set]
    selected_records.sort(key=lambda record: str(record["sample_id"]))
    selection_payload = {
        "manifest_path": str(manifest_path),
        "pilot_size_requested": pilot_size,
        "selection_method": (
            "deterministic coverage priority: existing cache, binary conflict, "
            "original-label conflict, multiple TCEs, split categories, missing cache; "
            "then sample_id-sorted fill"
        ),
        "selected_kics": selected_kics,
        "selected_samples": selected_samples,
        "selected_tce_count": len(selected_records),
    }
    selection_report_path.parent.mkdir(parents=True, exist_ok=True)
    selection_report_path.write_text(
        json.dumps(selection_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    kic_outcomes: list[dict[str, Any]] = []
    tce_outcomes: list[dict[str, Any]] = []
    records_by_kic: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in selected_records:
        records_by_kic[str(record["kepid"])].append(record)

    for kepid in selected_kics:
        kic_records = records_by_kic[kepid]
        cache_hit = cache_path(cache_dir, kepid).is_file()
        try:
            result = retrieve_lightcurve(kepid, cache_dir)
            if result.kepid != kepid:
                raise ValueError("Retrieved cache KIC ID does not match manifest KIC")
            if result.time_bkjd.size == 0 or result.flux.size == 0:
                raise ValueError("Retrieved light curve has no observations")
            kic_outcomes.append(
                {
                    "kepid": kepid,
                    "status": "cache_hit" if cache_hit else "download_success",
                    "source": result.source,
                    "quarter_count": len(result.quarters),
                    "observation_count": int(result.time_bkjd.size),
                    "tce_count": len(kic_records),
                }
            )
        except (OSError, RuntimeError, ValueError) as error:
            kic_outcomes.append(
                {
                    "kepid": kepid,
                    "status": "download_failure" if not cache_hit else "invalid_or_unusable_cache",
                    "error": str(error),
                    "tce_count": len(kic_records),
                }
            )
            for record in kic_records:
                tce_outcomes.append(
                    {
                        "sample_id": record["sample_id"],
                        "kepid": kepid,
                        "status": "kic_retrieval_failure",
                        "failure_reason": str(error),
                    }
                )
            LOGGER.error("KIC %s failed; %d TCEs isolated: %s", kepid, len(kic_records), error)
            continue

        for record in kic_records:
            outcome = {
                "sample_id": record["sample_id"],
                "kepid": kepid,
                "split": record["split"],
            }
            try:
                tce = _finite_ephemeris(record)
                processed = preprocess_lightcurve(result.time_bkjd, result.flux, tce)
                global_view, local_view = make_phase_views(
                    processed.time_bkjd, processed.flux, tce
                )
                array_path = _save_tce_views(record, global_view, local_view, output_dir)
                outcome.update(
                    {
                        "status": "success",
                        "array_path": str(array_path),
                        "global_shape": list(global_view.flux.shape),
                        "local_shape": list(local_view.flux.shape),
                        "global_bin_coverage": int(np.count_nonzero(global_view.counts)),
                        "local_bin_coverage": int(np.count_nonzero(local_view.counts)),
                        "valid_point_count": int(processed.time_bkjd.size),
                        "period_days": tce.period_days,
                        "epoch_bkjd": tce.epoch_bkjd,
                        "duration_hours": tce.duration_hours,
                        "normalization": global_view.normalization,
                        "empty_bin_strategy": global_view.empty_bin_strategy,
                        "preprocessing": processed.diagnostics,
                    }
                )
            except (OSError, ValueError, RuntimeError) as error:
                outcome.update(
                    {
                        "status": (
                            "invalid_ephemeris"
                            if "TCE" in str(error) or "period" in str(error)
                            else "phase_fold_failure"
                        ),
                        "failure_reason": str(error),
                    }
                )
                LOGGER.error("TCE %s failed: %s", record["sample_id"], error)
            tce_outcomes.append(outcome)

    report = {
        "manifest_path": str(manifest_path),
        "selection_report_path": str(selection_report_path),
        "output_dir": str(output_dir),
        "pilot_size_requested": pilot_size,
        "selected_kic_count": len(selected_kics),
        "selected_tce_count": len(selected_records),
        "kic_outcomes": kic_outcomes,
        "tce_outcomes": tce_outcomes,
        "kic_status_counts": _count_statuses(kic_outcomes),
        "tce_status_counts": _count_statuses(tce_outcomes),
        "successful_tce_count": sum(item["status"] == "success" for item in tce_outcomes),
        "failed_tce_count": sum(item["status"] != "success" for item in tce_outcomes),
        "global_bins": 2001,
        "local_bins": 201,
        "phase_formula": "((time - epoch + period/2) % period) - period/2",
        "time_reference": "BKJD = BJD - 2454833; no epoch offset applied",
        "validation_test_data_used": False,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def _count_statuses(items: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Count outcome statuses deterministically."""
    counts: dict[str, int] = {}
    for item in items:
        status = str(item["status"])
        counts[status] = counts.get(status, 0) + 1
    return dict(sorted(counts.items()))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the TCE light-curve retrieval and phase-folding pilot."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--selection-report", type=Path, default=DEFAULT_SELECTION_REPORT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--pilot-size", type=int, default=DEFAULT_PILOT_SIZE)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        report = build_tce_pilot(
            args.manifest,
            args.cache_dir,
            args.output_dir,
            args.selection_report,
            args.report,
            args.pilot_size,
        )
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("TCE light-curve pilot failed: %s", error)
        return 1
    LOGGER.info(
        "TCE pilot complete: %d KICs, %d successful TCEs, %d failed TCEs",
        report["selected_kic_count"],
        report["successful_tce_count"],
        report["failed_tce_count"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
