"""Build a deterministic metadata manifest with one record per valid TCE."""

from __future__ import annotations

import argparse
import csv
import json
import logging
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping, Sequence

from src.data.lightcurve_loader import DEFAULT_CACHE_DIR, cache_path
from src.data.tce_metadata import (
    TceMetadata,
    annotate_conflicts,
    validate_unique_sample_ids,
)

LOGGER = logging.getLogger(__name__)
DEFAULT_RAW_TCE = Path("data/raw/tce/q1_q17_dr24_tce.csv")
DEFAULT_TRAIN = Path("data/processed/train.csv")
DEFAULT_VALIDATION = Path("data/processed/validation.csv")
DEFAULT_TEST = Path("data/processed/test.csv")
DEFAULT_MANIFEST = Path("data/processed/lightcurves_tce/tce_manifest.jsonl")
DEFAULT_REPORT = Path("outputs/metrics/tce_manifest_report.json")
DEFAULT_REJECTIONS = Path("outputs/metrics/tce_manifest_rejections.json")
SPLIT_NAMES = ("train", "validation", "test")


def _read_nasa_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read a NASA CSV while ignoring leading metadata comments."""
    if not path.is_file():
        raise FileNotFoundError(f"CSV does not exist: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        lines = (line for line in source if line.strip() and not line.startswith("#"))
        reader = csv.DictReader(lines)
        columns = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    if not columns:
        raise ValueError(f"CSV has no header: {path}")
    return columns, rows


def _read_split_kics(paths: Mapping[str, Path]) -> dict[str, str]:
    """Read existing split membership and reject cross-split KIC leakage."""
    assignments: dict[str, str] = {}
    for split in SPLIT_NAMES:
        path = paths[split]
        _, rows = _read_nasa_csv(path)
        for row_number, row in enumerate(rows, start=2):
            kepid = (row.get("kepid") or "").strip()
            if not kepid:
                raise ValueError(f"{split} row {row_number} has missing kepid")
            previous = assignments.get(kepid)
            if previous is not None and previous != split:
                raise ValueError(
                    f"KIC {kepid} occurs in both {previous} and {split} splits"
                )
            assignments[kepid] = split
    return assignments


def _rejection(
    source_row: int, row: Mapping[str, str], reasons: Sequence[str]
) -> dict[str, Any]:
    """Create a stable rejection record without copying prediction columns."""
    return {
        "source_row": source_row,
        "kepid": (row.get("kepid") or "").strip(),
        "tce_plnt_num": (row.get("tce_plnt_num") or "").strip(),
        "tce_delivname": (row.get("tce_delivname") or "").strip(),
        "rowid": (row.get("rowid") or "").strip(),
        "reasons": sorted(set(reasons)),
    }


def _record_dict(record: TceMetadata, tce_count_for_kic: int) -> dict[str, Any]:
    """Serialize a record with manifest-level audit fields."""
    result = record.to_manifest_dict()
    result["tce_count_for_kic"] = tce_count_for_kic
    result["raw_cache_exists"] = Path(record.raw_cache_path).is_file()
    return result


def _write_json(payload: Mapping[str, Any] | Sequence[Any], path: Path) -> None:
    """Write deterministic JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _write_manifest(records: Sequence[Mapping[str, Any]], path: Path) -> None:
    """Write one deterministic JSON object per manifest line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as destination:
        for record in records:
            destination.write(json.dumps(record, sort_keys=True) + "\n")


def _build_report(
    raw_row_count: int,
    records: Sequence[TceMetadata],
    rejections: Sequence[Mapping[str, Any]],
    rejection_path: Path,
    manifest_path: Path,
    split_assignments: Mapping[str, str],
) -> dict[str, Any]:
    """Build validation statistics for the generated manifest."""
    split_counts = Counter(record.split for record in records)
    label_counts = Counter(record.original_label for record in records)
    binary_counts = Counter(str(record.binary_label) for record in records)
    original_conflicts = sum(
        record.original_label_conflict_with_kic for record in records
    )
    binary_conflicts = sum(record.binary_label_conflict_with_kic for record in records)
    return {
        "raw_row_count": raw_row_count,
        "manifest_row_count": len(records),
        "rejected_row_count": len(rejections),
        "unique_kic_count": len({record.kepid for record in records}),
        "split_kic_counts": {
            split: len({record.kepid for record in records if record.split == split})
            for split in SPLIT_NAMES
        },
        "split_row_counts": {split: split_counts.get(split, 0) for split in SPLIT_NAMES},
        "original_label_counts": dict(sorted(label_counts.items())),
        "binary_label_counts": dict(sorted(binary_counts.items())),
        "original_label_conflict_sample_count": original_conflicts,
        "binary_label_conflict_sample_count": binary_conflicts,
        "rejection_reason_counts": dict(
            sorted(
                Counter(
                    reason
                    for rejection in rejections
                    for reason in rejection["reasons"]
                ).items()
            )
        ),
        "duplicate_sample_id_check": {
            "checked": True,
            "passed": True,
            "scope": "complete_manifest",
        },
        "split_leakage_check": {
            "checked": True,
            "passed": True,
            "scope": "kepid",
        },
        "manifest_path": str(manifest_path),
        "rejection_report_path": str(rejection_path),
        "validation_test_data_used": False,
    }


def build_tce_manifest(
    raw_tce_path: Path = DEFAULT_RAW_TCE,
    train_path: Path = DEFAULT_TRAIN,
    validation_path: Path = DEFAULT_VALIDATION,
    test_path: Path = DEFAULT_TEST,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    manifest_path: Path = DEFAULT_MANIFEST,
    report_path: Path = DEFAULT_REPORT,
    rejection_path: Path = DEFAULT_REJECTIONS,
) -> dict[str, Any]:
    """Build and write a deterministic one-record-per-valid-TCE manifest."""
    split_assignments = _read_split_kics(
        {"train": train_path, "validation": validation_path, "test": test_path}
    )
    _, raw_rows = _read_nasa_csv(raw_tce_path)
    records: list[TceMetadata] = []
    rejections: list[dict[str, Any]] = []
    missing_split_assignments = False

    for source_row, row in enumerate(raw_rows, start=161):
        try:
            record = TceMetadata.from_mapping(
                row,
                split=split_assignments.get((row.get("kepid") or "").strip(), ""),
            )
        except ValueError as error:
            rejections.append(_rejection(source_row, row, [str(error)]))
            continue
        if not record.split:
            rejections.append(
                _rejection(source_row, row, ["missing_split_assignment"])
            )
            missing_split_assignments = True
            continue
        records.append(
            replace(
                record,
                raw_cache_path=str(cache_path(cache_dir, record.kepid)),
            )
        )

    if missing_split_assignments:
        _write_json(rejections, rejection_path)
        raise ValueError("One or more valid TCE records have no split assignment")
    if not records:
        _write_json(rejections, rejection_path)
        raise ValueError("No valid TCE records were assigned to an existing split")

    annotated = annotate_conflicts(records)
    annotated.sort(key=lambda record: record.sample_id)
    validate_unique_sample_ids(annotated)
    manifest_records = [
        _record_dict(
            record,
            sum(other.kepid == record.kepid for other in annotated),
        )
        for record in annotated
    ]
    report = _build_report(
        len(raw_rows),
        annotated,
        rejections,
        rejection_path,
        manifest_path,
        split_assignments,
    )
    _write_manifest(manifest_records, manifest_path)
    _write_json(rejections, rejection_path)
    _write_json(report, report_path)
    LOGGER.info(
        "Built TCE manifest: %d accepted, %d rejected",
        len(annotated),
        len(rejections),
    )
    return report


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-tce", type=Path, default=DEFAULT_RAW_TCE)
    parser.add_argument("--train", type=Path, default=DEFAULT_TRAIN)
    parser.add_argument("--validation", type=Path, default=DEFAULT_VALIDATION)
    parser.add_argument("--test", type=Path, default=DEFAULT_TEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--rejections", type=Path, default=DEFAULT_REJECTIONS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the deterministic TCE manifest builder."""
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        build_tce_manifest(
            args.raw_tce,
            args.train,
            args.validation,
            args.test,
            args.cache_dir,
            args.manifest,
            args.report,
            args.rejections,
        )
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("TCE manifest generation failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
