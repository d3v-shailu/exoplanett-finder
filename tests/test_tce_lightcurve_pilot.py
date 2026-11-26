"""Offline tests for the TCE-level light-curve retrieval pilot."""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from src.data.lightcurve_loader import RetrievalResult
from src.features.tce_lightcurve_pilot import build_tce_pilot, select_pilot_kics


def manifest_record(
    sample_id: str,
    kepid: str,
    planet: str,
    period: float,
    epoch: float,
    duration: float,
    *,
    split: str = "train",
    original_conflict: bool = False,
    binary_conflict: bool = False,
    tce_count: int = 1,
) -> dict[str, object]:
    """Create a minimal manifest record for offline tests."""
    return {
        "sample_id": sample_id,
        "kepid": kepid,
        "tce_plnt_num": planet,
        "split": split,
        "tce_period": period,
        "tce_time0bk": epoch,
        "tce_duration": duration,
        "original_label_conflict_with_kic": original_conflict,
        "binary_label_conflict_with_kic": binary_conflict,
        "tce_count_for_kic": tce_count,
    }


def write_manifest(path: Path, records: list[dict[str, object]]) -> None:
    """Write JSONL manifest fixture."""
    path.write_text(
        "\n".join(json.dumps(record, sort_keys=True) for record in records) + "\n",
        encoding="utf-8",
    )


def synthetic_curve(kepid: str) -> RetrievalResult:
    """Create a deterministic light curve with a transit-like dip."""
    time = np.arange(0.0, 40.0, 0.02)
    flux = np.ones_like(time)
    phase = ((time - 10.0 + 2.5) % 5.0) - 2.5
    flux[np.abs(phase) < 0.04] = 0.98
    return RetrievalResult(kepid, time, flux, (1, 2), "synthetic")


class TceLightCurvePilotTests(unittest.TestCase):
    """Verify selection, cache reuse, folding, and failure isolation."""

    def test_selection_is_deterministic_and_covers_categories(self) -> None:
        records = [
            manifest_record("a", "1", "1", 5, 10, 2, tce_count=2),
            manifest_record("b", "1", "2", 7, 11, 3, tce_count=2),
            manifest_record("c", "2", "1", 5, 10, 2, original_conflict=True),
            manifest_record("d", "3", "1", 5, 10, 2, binary_conflict=True, split="validation"),
            manifest_record("e", "4", "1", 5, 10, 2, split="test"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            selected_one, samples_one = select_pilot_kics(records, Path(directory), 4)
            selected_two, samples_two = select_pilot_kics(records, Path(directory), 4)
        self.assertEqual(selected_one, selected_two)
        self.assertEqual(samples_one, samples_two)
        self.assertEqual(len(selected_one), 4)

    def test_multiple_tces_reuse_one_cache_and_keep_ephemerides(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            records = [
                manifest_record("sample-1", "123", "1", 5.0, 10.0, 2.0, tce_count=2),
                manifest_record("sample-2", "123", "2", 7.0, 12.0, 3.0, tce_count=2),
            ]
            write_manifest(manifest, records)
            with patch(
                "src.features.tce_lightcurve_pilot.retrieve_lightcurve",
                return_value=synthetic_curve("123"),
            ) as retrieve:
                report = build_tce_pilot(
                    manifest,
                    root / "cache",
                    root / "output",
                    root / "selection.json",
                    root / "report.json",
                    pilot_size=1,
                )
            retrieve.assert_called_once_with("123", root / "cache")
            self.assertEqual(report["successful_tce_count"], 2)
            outputs = sorted((root / "output" / "train").glob("*.npz"))
            self.assertEqual(len(outputs), 2)
            with np.load(outputs[0]) as saved:
                self.assertIn(saved["global_phase"].size, (2001,))
                self.assertEqual(saved["local_phase"].size, 201)
                self.assertTrue(np.all(np.isfinite(saved["global_counts"])))
                self.assertIn(float(saved["tce_period"]), (5.0, 7.0))

    def test_existing_cache_hit_and_missing_cache_are_distinguished(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            write_manifest(
                manifest,
                [manifest_record("sample-1", "123", "1", 5, 10, 2)],
            )
            cache = root / "cache"
            cache.mkdir()
            np.savez_compressed(
                cache / "kic_123.npz",
                kepid=np.asarray("123"),
                time_bkjd=synthetic_curve("123").time_bkjd,
                flux=synthetic_curve("123").flux,
                quarters=np.asarray([1, 2]),
            )
            with patch("src.features.tce_lightcurve_pilot.retrieve_lightcurve") as retrieve:
                retrieve.return_value = synthetic_curve("123")
                report = build_tce_pilot(
                    manifest, cache, root / "output", root / "selection.json", root / "report.json", 1
                )
            self.assertEqual(report["kic_status_counts"], {"cache_hit": 1})
            retrieve.assert_called_once()

            missing_manifest = root / "missing.jsonl"
            write_manifest(
                missing_manifest,
                [manifest_record("sample-2", "999", "1", 5, 10, 2)],
            )
            with patch(
                "src.features.tce_lightcurve_pilot.retrieve_lightcurve",
                side_effect=RuntimeError("network unavailable"),
            ):
                failed = build_tce_pilot(
                    missing_manifest,
                    cache,
                    root / "output-missing",
                    root / "selection-missing.json",
                    root / "report-missing.json",
                    1,
                )
            self.assertEqual(failed["kic_status_counts"], {"download_failure": 1})
            self.assertEqual(failed["tce_status_counts"], {"kic_retrieval_failure": 1})

    def test_one_tce_failure_does_not_stop_other_tces(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            write_manifest(
                manifest,
                [
                    manifest_record("bad", "123", "1", 0, 10, 2, tce_count=2),
                    manifest_record("good", "123", "2", 5, 10, 2, tce_count=2),
                ],
            )
            with patch(
                "src.features.tce_lightcurve_pilot.retrieve_lightcurve",
                return_value=synthetic_curve("123"),
            ):
                report = build_tce_pilot(
                    manifest, root / "cache", root / "output", root / "selection.json", root / "report.json", 1
                )
            self.assertEqual(report["successful_tce_count"], 1)
            self.assertEqual(report["failed_tce_count"], 1)
            statuses = {item["sample_id"]: item["status"] for item in report["tce_outcomes"]}
            self.assertEqual(statuses["good"], "success")
            self.assertEqual(statuses["bad"], "invalid_ephemeris")

    def test_transit_dip_and_output_shapes_are_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            write_manifest(manifest, [manifest_record("sample", "123", "1", 5, 10, 2)])
            with patch(
                "src.features.tce_lightcurve_pilot.retrieve_lightcurve",
                return_value=synthetic_curve("123"),
            ):
                report = build_tce_pilot(
                    manifest, root / "cache", root / "output", root / "selection.json", root / "report.json", 1
                )
            self.assertEqual(report["successful_tce_count"], 1)
            array_path = Path(report["tce_outcomes"][0]["array_path"])
            with np.load(array_path) as saved:
                self.assertEqual(saved["global_flux"].shape, (2001,))
                self.assertEqual(saved["local_flux"].shape, (201,))
                self.assertLess(float(np.nanmin(saved["local_flux"])), -0.01)


if __name__ == "__main__":
    unittest.main()
