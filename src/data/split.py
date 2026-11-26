"""Create reproducible star-grouped train, validation, and test datasets."""

from __future__ import annotations

import argparse
import csv
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Mapping, Sequence

from sklearn.model_selection import GroupShuffleSplit

LOGGER = logging.getLogger(__name__)
GROUP_COLUMN = "kepid"
TARGET_COLUMN = "label"
RANDOM_STATE = 42
REQUIRED_COLUMNS = (GROUP_COLUMN, TARGET_COLUMN)


def read_cleaned_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read the cleaned CSV and validate that it has a header and rows."""
    if not path.is_file():
        raise FileNotFoundError(f"Cleaned CSV does not exist: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    if not columns or not rows:
        raise ValueError(f"Cleaned CSV must contain a header and rows: {path}")
    missing = [column for column in REQUIRED_COLUMNS if column not in columns]
    if missing:
        raise ValueError(f"Cleaned CSV is missing required columns: {', '.join(missing)}")
    return columns, rows


def validate_rows(rows: Sequence[Mapping[str, str]]) -> None:
    """Validate positive star IDs and binary targets before splitting."""
    if not rows:
        raise ValueError("Cannot split an empty dataset")
    for row_number, row in enumerate(rows, start=2):
        kepid = row.get(GROUP_COLUMN, "").strip()
        label = row.get(TARGET_COLUMN, "").strip()
        try:
            if int(kepid) <= 0:
                raise ValueError
        except ValueError as error:
            raise ValueError(f"Row {row_number} has invalid {GROUP_COLUMN}: {kepid!r}") from error
        if label not in {"0", "1"}:
            raise ValueError(f"Row {row_number} has non-binary {TARGET_COLUMN}: {label!r}")


def _group_split(
    rows: Sequence[Mapping[str, str]],
    train_size: float,
    test_size: float,
    random_state: int,
) -> tuple[list[int], list[int]]:
    """Return a grouped partition whose two sides contain both classes."""
    splitter = GroupShuffleSplit(
        n_splits=100,
        train_size=train_size,
        test_size=test_size,
        random_state=random_state,
    )
    groups = [row[GROUP_COLUMN] for row in rows]
    for train_indices, held_out_indices in splitter.split(rows, groups=groups):
        train_labels = {rows[index][TARGET_COLUMN] for index in train_indices}
        held_out_labels = {rows[index][TARGET_COLUMN] for index in held_out_indices}
        if train_labels == {"0", "1"} and held_out_labels == {"0", "1"}:
            return train_indices.tolist(), held_out_indices.tolist()
    raise ValueError("GroupShuffleSplit could not preserve both classes in both partitions")


def split_rows(rows: Sequence[dict[str, str]], random_state: int = RANDOM_STATE) -> dict[str, list[dict[str, str]]]:
    """Split rows into approximately 80/10/10 star-disjoint partitions."""
    validate_rows(rows)
    train_indices, held_out_indices = _group_split(rows, 0.8, 0.2, random_state)
    held_out_rows = [rows[index] for index in held_out_indices]
    validation_relative, test_relative = _group_split(held_out_rows, 0.5, 0.5, random_state)
    validation_indices = [held_out_indices[index] for index in validation_relative]
    test_indices = [held_out_indices[index] for index in test_relative]
    splits = {
        "train": [rows[index] for index in train_indices],
        "validation": [rows[index] for index in validation_indices],
        "test": [rows[index] for index in test_indices],
    }
    validate_split_integrity(splits, len(rows))
    return splits


def validate_split_integrity(
    splits: Mapping[str, Sequence[Mapping[str, str]]], input_row_count: int
) -> None:
    """Ensure exact row accounting, zero star overlap, and both classes per split."""
    if set(splits) != {"train", "validation", "test"}:
        raise ValueError("Expected train, validation, and test splits")
    if sum(len(rows) for rows in splits.values()) != input_row_count:
        raise ValueError("Split row counts do not account for every input row")
    star_sets = [{row[GROUP_COLUMN] for row in rows} for rows in splits.values()]
    for index, stars in enumerate(star_sets):
        if any(stars.intersection(other) for other in star_sets[index + 1 :]):
            raise ValueError("A kepid occurs in more than one split")
    for name, rows in splits.items():
        if {row[TARGET_COLUMN] for row in rows} != {"0", "1"}:
            raise ValueError(f"{name} split does not contain both binary classes")


def summarize_split(rows: Sequence[Mapping[str, str]]) -> dict[str, object]:
    """Report rows, unique stars, signals, and PC/non-PC distributions."""
    labels = Counter(row[TARGET_COLUMN] for row in rows)
    original_labels = Counter(row.get("av_training_set", "") for row in rows)
    return {
        "row_count": len(rows),
        "unique_star_count": len({row[GROUP_COLUMN] for row in rows}),
        "signal_count": labels.get("1", 0),
        "non_signal_count": labels.get("0", 0),
        "pc_non_pc_distribution": {
            "PC": original_labels.get("PC", 0),
            "non_PC": sum(count for label, count in original_labels.items() if label != "PC"),
        },
        "label_distribution": dict(sorted(labels.items())),
        "original_label_distribution": dict(sorted(original_labels.items())),
    }


def write_split_csv(
    rows: Sequence[Mapping[str, str]], columns: Sequence[str], path: Path
) -> None:
    """Write a split while preserving the cleaned CSV columns."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def write_report(report: Mapping[str, object], path: Path) -> None:
    """Write a deterministic JSON split report."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as destination:
        json.dump(report, destination, indent=2, sort_keys=True)
        destination.write("\n")


def split_dataset(
    input_path: Path,
    train_path: Path,
    validation_path: Path,
    test_path: Path,
    report_path: Path,
    random_state: int = RANDOM_STATE,
) -> dict[str, object]:
    """Read, group-split, persist, and report a cleaned Kepler dataset."""
    columns, rows = read_cleaned_csv(input_path)
    splits = split_rows(rows, random_state=random_state)
    for name, path in (
        ("train", train_path),
        ("validation", validation_path),
        ("test", test_path),
    ):
        write_split_csv(splits[name], columns, path)
    report: dict[str, object] = {
        "input_path": str(input_path),
        "random_state": random_state,
        "group_column": GROUP_COLUMN,
        "target_column": TARGET_COLUMN,
        "split_method": "sklearn.model_selection.GroupShuffleSplit",
        "input_row_count": len(rows),
        "input_unique_star_count": len({row[GROUP_COLUMN] for row in rows}),
        "splits": {name: summarize_split(values) for name, values in splits.items()},
    }
    write_report(report, report_path)
    LOGGER.info(
        "Created grouped splits: train=%d, validation=%d, test=%d",
        len(splits["train"]),
        len(splits["validation"]),
        len(splits["test"]),
    )
    return report


def build_argument_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/processed/cleaned_tce.csv"))
    parser.add_argument("--train", type=Path, default=Path("data/processed/train.csv"))
    parser.add_argument("--validation", type=Path, default=Path("data/processed/validation.csv"))
    parser.add_argument("--test", type=Path, default=Path("data/processed/test.csv"))
    parser.add_argument("--report", type=Path, default=Path("outputs/metrics/split_report.json"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the grouped split pipeline from the command line."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_argument_parser().parse_args(argv)
    try:
        split_dataset(args.input, args.train, args.validation, args.test, args.report)
    except (OSError, ValueError, csv.Error) as error:
        LOGGER.error("Split failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
