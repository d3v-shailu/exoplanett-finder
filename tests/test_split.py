"""Unit tests for star-grouped dataset splitting."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from src.data.split import split_dataset, split_rows


def make_rows() -> list[dict[str, str]]:
    """Create a small multi-TCE, two-class grouped fixture."""
    rows = []
    for kepid in range(1, 101):
        label = str(kepid % 2)
        for tce in range(2):
            rows.append(
                {
                    "kepid": str(kepid),
                    "tce_period": str(1.0 + tce),
                    "tce_time0bk": str(10.0 + tce),
                    "tce_duration": "2.0",
                    "av_training_set": "PC" if label == "1" else "AFP",
                    "label": label,
                }
            )
    return rows


class SplitTests(unittest.TestCase):
    """Verify group isolation, reproducibility, accounting, and reporting."""

    def test_zero_star_overlap_and_exact_row_accounting(self) -> None:
        rows = make_rows()
        splits = split_rows(rows)
        star_sets = [{row["kepid"] for row in part} for part in splits.values()]
        self.assertEqual(len(set.union(*star_sets)), 100)
        self.assertEqual(sum(map(len, splits.values())), len(rows))
        for index, stars in enumerate(star_sets):
            self.assertTrue(all(not stars.intersection(other) for other in star_sets[index + 1 :]))
        self.assertTrue(all({row["label"] for row in part} == {"0", "1"} for part in splits.values()))

    def test_split_is_reproducible(self) -> None:
        self.assertEqual(split_rows(make_rows()), split_rows(make_rows()))

    def test_outputs_and_report_are_written(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "cleaned.csv"
            rows = make_rows()
            columns = list(rows[0])
            with input_path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)
            report_path = root / "metrics" / "split_report.json"
            split_dataset(
                input_path,
                root / "train.csv",
                root / "validation.csv",
                root / "test.csv",
                report_path,
            )
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["input_row_count"], 200)
            self.assertEqual(sum(item["row_count"] for item in report["splits"].values()), 200)
            self.assertEqual(report["group_column"], "kepid")
            self.assertEqual(report["random_state"], 42)
            self.assertTrue(input_path.exists())
            self.assertTrue((root / "train.csv").exists())


if __name__ == "__main__":
    unittest.main()
