"""Unit tests for NASA Kepler DR24 ingestion."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from src.data.ingest import (
    REQUIRED_COLUMNS,
    clean_rows,
    ingest,
    inspect_missing_values,
    read_source_rows,
    validate_and_clean_row,
    validate_schema,
)


class IngestTests(unittest.TestCase):
    """Cover schema, validation, label mapping, and output reporting."""

    def test_schema_and_comments_are_read(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.csv"
            path.write_text(
                "# metadata\nkepid,tce_period,tce_time0bk,tce_duration,tce_depth,tce_depth_err,av_training_set\n"
                "1,2.5,100.0,3.0,25.0,2.0,PC\n",
                encoding="utf-8",
            )
            columns, rows = read_source_rows(path)
        validate_schema(columns)
        self.assertEqual(rows[0]["kepid"], "1")

    def test_missing_values_are_counted(self) -> None:
        rows = [{"kepid": "", "tce_period": "1", "tce_time0bk": "2", "tce_duration": "3", "tce_depth": "4", "av_training_set": ""}]
        self.assertEqual(inspect_missing_values(rows), {"kepid": 1, "tce_period": 0, "tce_time0bk": 0, "tce_duration": 0, "tce_depth": 0, "av_training_set": 1})

    def test_labels_are_preserved_and_mapped(self) -> None:
        cleaned, discarded, _, _ = clean_rows(
            [
                {"kepid": "1", "tce_period": "2", "tce_time0bk": "3", "tce_duration": "4", "tce_depth": "5", "av_training_set": "PC"},
                {"kepid": "2", "tce_period": "2", "tce_time0bk": "3", "tce_duration": "4", "tce_depth": "6", "av_training_set": "AFP"},
                {"kepid": "3", "tce_period": "2", "tce_time0bk": "3", "tce_duration": "4", "tce_depth": "7", "av_training_set": "NTP"},
            ]
        )
        self.assertEqual([row.av_training_set for row in cleaned], ["PC", "AFP", "NTP"])
        self.assertEqual([row.label for row in cleaned], [1, 0, 0])
        self.assertEqual(discarded, [])

    def test_invalid_values_are_discarded_with_reasons(self) -> None:
        row, discarded = validate_and_clean_row(
            {"kepid": "0", "tce_period": "-1", "tce_time0bk": "nan", "tce_duration": "0", "tce_depth": "nan", "av_training_set": "UNK"},
            source_row_number=8,
        )
        self.assertIsNone(row)
        self.assertIsNotNone(discarded)
        self.assertEqual(discarded["source_row"], 8)
        self.assertIn("invalid_kepid", discarded["reasons"])
        self.assertIn("non_finite_tce_time0bk", discarded["reasons"])

    def test_invalid_depth_is_discarded(self) -> None:
        row, discarded = validate_and_clean_row(
            {"kepid": "1", "tce_period": "2", "tce_time0bk": "3", "tce_duration": "4", "tce_depth": "invalid", "av_training_set": "PC"},
            source_row_number=4,
        )
        self.assertIsNone(row)
        self.assertIsNotNone(discarded)
        self.assertIn("non_numeric_tce_depth", discarded["reasons"])

    def test_depth_and_uncertainty_are_retained(self) -> None:
        row, discarded = validate_and_clean_row(
            {"kepid": "1", "tce_period": "2", "tce_time0bk": "3", "tce_duration": "4", "tce_depth": "5.5", "tce_depth_err": "0.5", "av_training_set": "PC"},
            source_row_number=2,
        )
        self.assertIsNone(discarded)
        self.assertIsNotNone(row)
        self.assertEqual(row.tce_depth, 5.5)
        self.assertEqual(row.tce_depth_err, 0.5)

    def test_ingest_writes_clean_csv_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "input.csv"
            output_path = root / "nested" / "cleaned.csv"
            report_path = root / "nested" / "report.json"
            input_path.write_text(
                ",".join((*REQUIRED_COLUMNS[:5], "tce_depth_err", REQUIRED_COLUMNS[5])) + "\n"
                "10,1.5,20,2,5,0.5,PC\n"
                "11,1.5,20,2,6,0.6,UNK\n",
                encoding="utf-8",
            )
            report = ingest(input_path, output_path, report_path)
            with output_path.open(newline="", encoding="utf-8") as stream:
                output_rows = list(csv.DictReader(stream))
            saved_report = json.loads(report_path.read_text(encoding="utf-8"))
            input_exists = input_path.exists()
        self.assertEqual(report.input_rows, 2)
        self.assertEqual(report.output_rows, 1)
        self.assertEqual(output_rows[0]["av_training_set"], "PC")
        self.assertEqual(output_rows[0]["label"], "1")
        self.assertEqual(output_rows[0]["tce_depth"], "5.0")
        self.assertEqual(output_rows[0]["tce_depth_err"], "0.5")
        self.assertEqual(saved_report["discarded_reason_counts"], {"unsupported_av_training_set": 1})
        self.assertEqual(saved_report["feature_columns"], ["kepid", "tce_period", "tce_time0bk", "tce_duration", "tce_depth"])
        self.assertTrue(input_exists)


if __name__ == "__main__":
    unittest.main()
