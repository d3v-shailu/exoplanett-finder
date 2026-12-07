"""Ingest and validate the NASA Kepler DR24 TCE catalogue."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Sequence

LOGGER = logging.getLogger(__name__)

REQUIRED_COLUMNS = (
    "kepid",
    "tce_period",
    "tce_time0bk",
    "tce_duration",
    "tce_depth",
    "av_training_set",
)
FEATURE_COLUMNS = ("kepid", "tce_period", "tce_time0bk", "tce_duration", "tce_depth")
AUDIT_COLUMNS = ("tce_depth_err",)
OPTIONAL_SCIENCE_COLUMNS = (
    "tce_period_err", "tce_duration_err", "tce_model_snr",
    "tce_mesmad", "tce_maxmes", "tce_minmes",
    "tce_prad", "tce_sma", "tce_eqt",
    "tce_steff", "tce_sradius", "tce_slogg",
)
LABEL_COLUMN = "av_training_set"
ENCODED_LABEL_COLUMN = "label"
LABEL_MAPPING = {"PC": 1, "AFP": 0, "NTP": 0}
FORBIDDEN_FEATURE_PREFIXES = ("av_pred_class", "av_pp_")


@dataclass(frozen=True)
class CleanedRow:
    """A validated row with the original and encoded training labels."""

    kepid: int
    tce_period: float
    tce_time0bk: float
    tce_duration: float
    tce_depth: float
    tce_depth_err: float | None
    av_training_set: str
    label: int
    optional_science: Mapping[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, int | float | str]:
        """Return the row in the serialized output shape."""
        return {
            "kepid": self.kepid,
            "tce_period": self.tce_period,
            "tce_time0bk": self.tce_time0bk,
            "tce_duration": self.tce_duration,
            "tce_depth": self.tce_depth,
            "tce_depth_err": self.tce_depth_err if self.tce_depth_err is not None else "",
            "av_training_set": self.av_training_set,
            "label": self.label,
            **self.optional_science,
        }


@dataclass
class QualityReport:
    """Data-quality measurements collected during ingestion."""

    input_path: str
    output_path: str
    input_rows: int
    output_rows: int
    required_columns: list[str]
    source_columns: list[str]
    missing_values: dict[str, int]
    label_counts: dict[str, int]
    retained_label_counts: dict[str, int]
    discarded_row_count: int
    discarded_reason_counts: dict[str, int]
    discarded_rows: list[dict[str, int | list[str]]]
    feature_columns: list[str]
    forbidden_feature_columns: list[str]

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-compatible report."""
        return {
            "input_path": self.input_path,
            "output_path": self.output_path,
            "input_rows": self.input_rows,
            "output_rows": self.output_rows,
            "required_columns": self.required_columns,
            "source_columns": self.source_columns,
            "missing_values": self.missing_values,
            "label_counts": self.label_counts,
            "retained_label_counts": self.retained_label_counts,
            "discarded_row_count": self.discarded_row_count,
            "discarded_reason_counts": self.discarded_reason_counts,
            "discarded_rows": self.discarded_rows,
            "feature_columns": self.feature_columns,
            "forbidden_feature_columns": self.forbidden_feature_columns,
        }


def _data_lines(path: Path) -> Iterable[str]:
    """Yield non-empty, non-comment lines from a NASA export."""
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        for line in source:
            if line.strip() and not line.lstrip().startswith("#"):
                yield line


def read_source_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read the CSV header and rows while ignoring NASA metadata comments."""
    if not path.is_file():
        raise FileNotFoundError(f"Input CSV does not exist: {path}")
    reader = csv.DictReader(_data_lines(path))
    columns = list(reader.fieldnames or [])
    if not columns:
        raise ValueError(f"Input CSV has no header: {path}")
    rows = [dict(row) for row in reader]
    return columns, rows


def validate_schema(columns: Sequence[str]) -> None:
    """Ensure every required source column exists exactly once."""
    duplicates = [column for column, count in Counter(columns).items() if count > 1]
    missing = [column for column in REQUIRED_COLUMNS if column not in columns]
    if duplicates or missing:
        details = []
        if missing:
            details.append(f"missing columns: {', '.join(missing)}")
        if duplicates:
            details.append(f"duplicate columns: {', '.join(duplicates)}")
        raise ValueError("Invalid TCE schema; " + "; ".join(details))


def inspect_missing_values(
    rows: Iterable[Mapping[str, str]], columns: Sequence[str] = REQUIRED_COLUMNS
) -> dict[str, int]:
    """Count blank or absent values for each requested column."""
    missing = {column: 0 for column in columns}
    for row in rows:
        for column in columns:
            value = row.get(column)
            if value is None or not value.strip():
                missing[column] += 1
    return missing


def _parse_finite(value: str | None, field: str, reasons: list[str]) -> float | None:
    """Parse a finite float, appending a stable reason when invalid."""
    if value is None or not value.strip():
        reasons.append(f"missing_{field}")
        return None
    try:
        parsed = float(value)
    except ValueError:
        reasons.append(f"non_numeric_{field}")
        return None
    if not math.isfinite(parsed):
        reasons.append(f"non_finite_{field}")
        return None
    return parsed


def _parse_optional_finite(
    value: str | None, field: str, reasons: list[str]
) -> float | None:
    """Parse an optional finite float without rejecting an absent value."""
    if value is None or not value.strip():
        return None
    return _parse_finite(value, field, reasons)


def validate_and_clean_row(
    row: Mapping[str, str], source_row_number: int
) -> tuple[CleanedRow | None, dict[str, int | list[str]] | None]:
    """Validate one source row and return either a cleaned row or rejection details."""
    reasons: list[str] = []
    kepid_value = _parse_finite(row.get("kepid"), "kepid", reasons)
    period = _parse_finite(row.get("tce_period"), "tce_period", reasons)
    time0bk = _parse_finite(row.get("tce_time0bk"), "tce_time0bk", reasons)
    duration = _parse_finite(row.get("tce_duration"), "tce_duration", reasons)
    depth = _parse_finite(row.get("tce_depth"), "tce_depth", reasons)
    depth_err = _parse_optional_finite(row.get("tce_depth_err"), "tce_depth_err", reasons)
    label = (row.get(LABEL_COLUMN) or "").strip()

    if kepid_value is not None:
        if kepid_value <= 0 or not kepid_value.is_integer():
            reasons.append("invalid_kepid")
    if period is not None and period <= 0:
        reasons.append("non_positive_tce_period")
    if duration is not None and duration <= 0:
        reasons.append("non_positive_tce_duration")
    if depth is not None and depth < 0:
        reasons.append("negative_tce_depth")
    if depth_err is not None and depth_err < 0:
        reasons.append("negative_tce_depth_err")
    if label not in LABEL_MAPPING:
        reasons.append("unsupported_av_training_set")

    if reasons:
        return None, {"source_row": source_row_number, "reasons": reasons}
    return (
        CleanedRow(
            kepid=int(kepid_value),
            tce_period=period,
            tce_time0bk=time0bk,
            tce_duration=duration,
            tce_depth=depth,
            tce_depth_err=depth_err,
            av_training_set=label,
            label=LABEL_MAPPING[label],
            optional_science={
                column: (row.get(column) or "").strip()
                for column in OPTIONAL_SCIENCE_COLUMNS
                if column in row
            },
        ),
        None,
    )


def clean_rows(
    rows: Sequence[Mapping[str, str]],
) -> tuple[list[CleanedRow], list[dict[str, int | list[str]]], Counter[str], Counter[str]]:
    """Validate all rows and return cleaned rows, rejections, and label counts."""
    cleaned: list[CleanedRow] = []
    discarded: list[dict[str, int | list[str]]] = []
    labels: Counter[str] = Counter()
    retained_labels: Counter[str] = Counter()
    for source_row_number, row in enumerate(rows, start=2):
        label = (row.get(LABEL_COLUMN) or "").strip()
        labels[label] += 1
        cleaned_row, discarded_row = validate_and_clean_row(row, source_row_number)
        if discarded_row is not None:
            discarded.append(discarded_row)
        else:
            assert cleaned_row is not None
            cleaned.append(cleaned_row)
            retained_labels[cleaned_row.av_training_set] += 1
    return cleaned, discarded, labels, retained_labels


def write_cleaned_csv(rows: Sequence[CleanedRow], path: Path) -> None:
    """Write cleaned rows without modifying the raw input."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(
            destination,
            fieldnames=[
                *FEATURE_COLUMNS,
                *AUDIT_COLUMNS,
                *[column for column in OPTIONAL_SCIENCE_COLUMNS if column not in AUDIT_COLUMNS],
                LABEL_COLUMN,
                ENCODED_LABEL_COLUMN,
            ],
        )
        writer.writeheader()
        writer.writerows(row.as_dict() for row in rows)


def write_quality_report(report: QualityReport, path: Path) -> None:
    """Write the quality report as deterministic, human-readable JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as destination:
        json.dump(report.as_dict(), destination, indent=2, sort_keys=True)
        destination.write("\n")


def ingest(
    input_path: Path,
    output_path: Path,
    report_path: Path,
) -> QualityReport:
    """Ingest, validate, clean, and report a Kepler DR24 TCE CSV."""
    columns, rows = read_source_rows(input_path)
    validate_schema(columns)
    missing_columns = [*REQUIRED_COLUMNS, *[column for column in AUDIT_COLUMNS if column in columns]]
    missing_values = inspect_missing_values(rows, missing_columns)
    cleaned, discarded, labels, retained_labels = clean_rows(rows)

    forbidden = [
        column
        for column in columns
        if any(column.startswith(prefix) for prefix in FORBIDDEN_FEATURE_PREFIXES)
    ]
    reason_counts: Counter[str] = Counter(
        reason
        for discarded_row in discarded
        for reason in discarded_row["reasons"]  # type: ignore[index]
    )
    report = QualityReport(
        input_path=str(input_path),
        output_path=str(output_path),
        input_rows=len(rows),
        output_rows=len(cleaned),
        required_columns=list(REQUIRED_COLUMNS),
        source_columns=columns,
        missing_values=missing_values,
        label_counts=dict(sorted(labels.items())),
        retained_label_counts=dict(sorted(retained_labels.items())),
        discarded_row_count=len(discarded),
        discarded_reason_counts=dict(sorted(reason_counts.items())),
        discarded_rows=discarded,
        feature_columns=list(FEATURE_COLUMNS),
        forbidden_feature_columns=forbidden,
    )
    write_cleaned_csv(cleaned, output_path)
    write_quality_report(report, report_path)
    LOGGER.info("Retained %d/%d rows; discarded %d", len(cleaned), len(rows), len(discarded))
    return report


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the command-line parser for module execution."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/raw/tce/q1_q17_dr24_tce.csv"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/cleaned_tce.csv"))
    parser.add_argument("--report", type=Path, default=Path("outputs/metrics/data_quality_report.json"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run ingestion from the command line."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_argument_parser().parse_args(argv)
    try:
        report = ingest(args.input, args.output, args.report)
    except (OSError, ValueError, csv.Error) as error:
        LOGGER.error("Ingestion failed: %s", error)
        return 1
    LOGGER.info("Wrote %d cleaned rows to %s", report.output_rows, args.output)
    LOGGER.info("Wrote quality report to %s", args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
