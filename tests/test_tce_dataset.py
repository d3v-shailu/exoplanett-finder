"""Offline tests for deterministic TCE-level manifest generation."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from src.features.tce_dataset import build_tce_manifest


FIELDS = (
    "rowid",
    "kepid",
    "tce_plnt_num",
    "tce_delivname",
    "rowupdate",
    "tce_datalink_dvs",
    "tce_datalink_dvr",
    "tce_period",
    "tce_period_err",
    "tce_time0bk",
    "tce_time0bk_err",
    "tce_time0",
    "tce_time0_err",
    "tce_duration",
    "tce_duration_err",
    "tce_depth",
    "tce_depth_err",
    "tce_num_transits",
    "tce_quarters",
    "av_training_set",
    "av_pred_class",
    "av_pp_pc",
)


def raw_row(
    rowid: str,
    kepid: str,
    planet: str,
    label: str,
    period: str = "2.5",
    epoch: str = "132.5",
    duration: str = "2.0",
) -> dict[str, str]:
    """Create a source-like TCE row."""
    return {
        "rowid": rowid,
        "kepid": kepid,
        "tce_plnt_num": planet,
        "tce_delivname": "q1_q17_dr24_tce",
        "rowupdate": "2026-01-01",
        "tce_datalink_dvs": f"https://example/dvs/{rowid}",
        "tce_datalink_dvr": f"https://example/dvr/{rowid}",
        "tce_period": period,
        "tce_period_err": "",
        "tce_time0bk": epoch,
        "tce_time0bk_err": "",
        "tce_time0": "",
        "tce_time0_err": "",
        "tce_duration": duration,
        "tce_duration_err": "",
        "tce_depth": "50.0",
        "tce_depth_err": "",
        "tce_num_transits": "10",
        "tce_quarters": "1,2",
        "av_training_set": label,
        "av_pred_class": "PC",
        "av_pp_pc": "0.9",
    }


def write_raw(path: Path, rows: list[dict[str, str]]) -> None:
    """Write a synthetic NASA-style CSV."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        stream.write("# synthetic metadata\n")
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_split(path: Path, kepids: list[str]) -> None:
    """Write a minimal existing split file."""
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("kepid", "label"))
        writer.writeheader()
        writer.writerows({"kepid": kepid, "label": "1"} for kepid in kepids)


class TceDatasetTests(unittest.TestCase):
    """Verify manifest identity, joining, rejection, and determinism."""

    def setup_paths(self, root: Path, rows: list[dict[str, str]], splits: dict[str, list[str]]):
        raw = root / "raw.csv"
        write_raw(raw, rows)
        for name in ("train", "validation", "test"):
            write_split(root / f"{name}.csv", splits[name])
        return raw, root / "train.csv", root / "validation.csv", root / "test.csv"

    def build(self, root: Path, rows: list[dict[str, str]], splits: dict[str, list[str]]):
        paths = self.setup_paths(root, rows, splits)
        return build_tce_manifest(
            *paths,
            cache_dir=root / "cache",
            manifest_path=root / "manifest" / "tce_manifest.jsonl",
            report_path=root / "report.json",
            rejection_path=root / "rejections.json",
        )

    def test_one_kic_multiple_tces_and_split_inheritance(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = self.build(
                root,
                [
                    raw_row("1", "101", "1", "PC"),
                    raw_row("2", "101", "2", "AFP", "4.0", "140.0", "3.0"),
                    raw_row("3", "202", "1", "NTP"),
                ],
                {"train": ["101"], "validation": ["202"], "test": []},
            )
            records = [json.loads(line) for line in (root / "manifest" / "tce_manifest.jsonl").read_text().splitlines()]
            self.assertEqual(report["manifest_row_count"], 3)
            self.assertEqual([record["split"] for record in records], ["train", "train", "validation"])
            self.assertEqual(records[1]["tce_period"], 4.0)
            self.assertEqual(records[1]["raw_cache_path"], str(root / "cache" / "kic_101.npz"))
            self.assertEqual(records[0]["tce_count_for_kic"], 2)

    def test_conflicts_are_preserved_and_autovetter_fields_are_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build(
                root,
                [raw_row("1", "101", "1", "AFP"), raw_row("2", "101", "2", "NTP")],
                {"train": ["101"], "validation": [], "test": []},
            )
            record = json.loads((root / "manifest" / "tce_manifest.jsonl").read_text().splitlines()[0])
            self.assertTrue(record["original_label_conflict_with_kic"])
            self.assertFalse(record["binary_label_conflict_with_kic"])
            self.assertNotIn("av_pred_class", record)
            self.assertNotIn("av_pp_pc", record)

    def test_rejections_include_invalid_metadata_and_missing_split(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = self.build(
                root,
                [raw_row("1", "101", "1", "PC"), raw_row("2", "999", "1", "AFP", period="0")],
                {"train": ["101"], "validation": [], "test": []},
            )
            rejections = json.loads((root / "rejections.json").read_text())
            self.assertEqual(report["rejected_row_count"], 1)
            self.assertIn("must be positive", rejections[0]["reasons"][0])

    def test_missing_split_for_valid_tce_fails_safely(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.setup_paths(root, [raw_row("1", "999", "1", "PC")], {"train": [], "validation": [], "test": []})
            with self.assertRaisesRegex(ValueError, "no split assignment"):
                build_tce_manifest(*paths, manifest_path=root / "manifest.jsonl")
            self.assertFalse((root / "manifest.jsonl").exists())

    def test_partial_missing_split_assignment_fails_safely(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.setup_paths(
                root,
                [raw_row("1", "101", "1", "PC"), raw_row("2", "999", "1", "AFP")],
                {"train": ["101"], "validation": [], "test": []},
            )
            with self.assertRaisesRegex(ValueError, "no split assignment"):
                build_tce_manifest(
                    *paths,
                    manifest_path=root / "manifest.jsonl",
                    rejection_path=root / "rejections.json",
                )
            self.assertFalse((root / "manifest.jsonl").exists())
            rejected = json.loads((root / "rejections.json").read_text())
            self.assertEqual(rejected[0]["reasons"], ["missing_split_assignment"])

    def test_duplicate_sample_ids_fail_before_manifest_write(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rows = [raw_row("1", "101", "1", "PC"), raw_row("2", "101", "1", "AFP")]
            paths = self.setup_paths(root, rows, {"train": ["101"], "validation": [], "test": []})
            with self.assertRaisesRegex(ValueError, "Duplicate TCE sample_id"):
                build_tce_manifest(*paths, manifest_path=root / "manifest.jsonl")
            self.assertFalse((root / "manifest.jsonl").exists())

    def test_split_leakage_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            paths = self.setup_paths(root, [raw_row("1", "101", "1", "PC")], {"train": ["101"], "validation": ["101"], "test": []})
            with self.assertRaisesRegex(ValueError, "both train and validation"):
                build_tce_manifest(*paths, manifest_path=root / "manifest.jsonl")

    def test_deterministic_order_and_repeatable_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rows = [raw_row("2", "202", "1", "NTP"), raw_row("1", "101", "1", "PC")]
            splits = {"train": ["101"], "validation": ["202"], "test": []}
            first = self.build(root, rows, splits)
            first_manifest = (root / "manifest" / "tce_manifest.jsonl").read_text()
            first_report = json.dumps(first, sort_keys=True)
            second = self.build(root, rows, splits)
            self.assertEqual(first_manifest, (root / "manifest" / "tce_manifest.jsonl").read_text())
            self.assertEqual(first_report, json.dumps(second, sort_keys=True))

    def test_existing_kic_output_namespace_is_not_touched(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old_output = root / "data" / "processed" / "lightcurves" / "kic_101.npz"
            old_output.parent.mkdir(parents=True)
            old_output.write_bytes(b"sentinel")
            self.build(root, [raw_row("1", "101", "1", "PC")], {"train": ["101"], "validation": [], "test": []})
            self.assertEqual(old_output.read_bytes(), b"sentinel")


if __name__ == "__main__":
    unittest.main()
