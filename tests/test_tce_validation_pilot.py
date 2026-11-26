"""Offline tests for deterministic TCE validation-pilot selection."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from src.features.tce_validation_pilot import (
    _kic_profiles,
    _period_bucket,
    build_selection_report,
    select_validation_kics,
)


def record(
    kepid: str,
    sample: str,
    label: str = "AFP",
    period: float = 3.0,
    duration: float = 3.0,
    split: str = "train",
    *,
    original_conflict: bool = False,
    binary_conflict: bool = False,
) -> dict[str, object]:
    """Create one synthetic manifest row."""
    return {
        "kepid": kepid,
        "sample_id": sample,
        "original_label": label,
        "tce_period": period,
        "tce_duration": duration,
        "split": split,
        "original_label_conflict_with_kic": original_conflict,
        "binary_label_conflict_with_kic": binary_conflict,
    }


def valid_cache(directory: Path, kepid: str) -> None:
    """Write the minimum valid raw-cache schema."""
    np.savez_compressed(
        directory / f"kic_{kepid}.npz",
        kepid=np.asarray(kepid),
        time_bkjd=np.asarray([1.0, 2.0]),
        flux=np.asarray([1.0, 1.0]),
        quarters=np.asarray([1]),
    )


class TceValidationPilotSelectionTests(unittest.TestCase):
    """Verify selection population, strata, labels, and cache semantics."""

    def test_selection_is_deterministic_unique_and_reproducible_after_reordering(self) -> None:
        rows = [
            record(str(index), f"s{index}", period=float(index + 1), duration=float(index + 2))
            for index in range(12)
        ]
        with tempfile.TemporaryDirectory() as directory:
            first = select_validation_kics(rows, Path(directory), 8, 42)
            second = select_validation_kics(list(reversed(rows)), Path(directory), 8, 42)
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[0], sorted(set(first[0])))
        self.assertEqual(len(first[0]), 8)

    def test_target_is_capped_at_200(self) -> None:
        rows = [record("1", "s1")]
        with self.assertRaises(ValueError):
            select_validation_kics(rows, Path("missing"), 201)

    def test_cache_hits_are_reserved_and_download_count_matches(self) -> None:
        rows = [record(str(index), f"s{index}") for index in range(4)]
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            valid_cache(cache, "1")
            selected, profiles, _ = select_validation_kics(rows, cache, 3, 42)
        self.assertIn("1", selected)
        self.assertEqual(sum(profiles[k]["cache_exists"] for k in selected), 1)
        self.assertEqual(sum(not profiles[k]["cache_exists"] for k in selected), 2)

    def test_invalid_or_missing_ephemeris_is_rejected(self) -> None:
        for field, value in (("tce_period", None), ("tce_duration", 0), ("tce_period", "bad")):
            row = record("1", "s1")
            row[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                _kic_profiles([row], Path("missing"))

    def test_quantile_boundaries_are_deterministic_and_ties_are_lower_bin(self) -> None:
        rows = [
            record(str(index), f"s{index}", period=float(index), duration=float(index + 1))
            for index in range(1, 7)
        ]
        with tempfile.TemporaryDirectory() as directory:
            profiles = _kic_profiles(rows, Path(directory))
        thresholds = (2.0, 4.0)
        self.assertEqual(_period_bucket(thresholds[0], thresholds), "short")
        self.assertEqual(_period_bucket(thresholds[1], thresholds), "medium")
        self.assertEqual(
            {profile["period_bucket"] for profile in profiles.values()},
            {"short", "medium", "long"},
        )
        self.assertEqual(
            {profile["duration_bucket"] for profile in profiles.values()},
            {"short", "medium", "long"},
        )

    def test_overlapping_labels_and_conflicts_are_reported_separately(self) -> None:
        rows = [
            record("1", "a", "AFP", original_conflict=True, binary_conflict=False),
            record("1", "b", "NTP", original_conflict=True, binary_conflict=False),
            record("2", "c", "PC", original_conflict=True, binary_conflict=True),
            record("2", "d", "AFP", original_conflict=True, binary_conflict=True),
            record("3", "e", "PC"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            manifest.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )
            report = build_selection_report(
                manifest, root / "cache", root / "report.json", root / "report.md", 3
            )
        membership = report["label_semantics"]["kics_with_at_least_one_label"]
        self.assertEqual(set(membership["AFP"]), {"1", "2"})
        self.assertEqual(set(membership["NTP"]), {"1"})
        self.assertEqual(set(membership["PC"]), {"2", "3"})
        self.assertEqual(report["label_semantics"]["multi_label_kic_count"], 2)
        self.assertEqual(report["distribution"]["tce_counts_by_original_label"], {
            "AFP": 2,
            "NTP": 1,
            "PC": 2,
        })

    def test_split_leakage_and_multi_tce_profile_are_rejected_or_preserved(self) -> None:
        rows = [
            record("1", "a", split="train"),
            record("1", "b", split="test"),
        ]
        with self.assertRaises(ValueError):
            _kic_profiles(rows, Path("missing"))
        rows[1]["split"] = "train"
        with tempfile.TemporaryDirectory() as directory:
            profiles = _kic_profiles(rows, Path(directory))
        self.assertEqual(profiles["1"]["multiplicity"], "multi")
        self.assertEqual(len(profiles["1"]["records"]), 2)

    def test_report_flags_underrepresented_strata_and_preserves_no_retrieval(self) -> None:
        rows = [record(str(index), f"s{index}") for index in range(4)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "manifest.jsonl"
            manifest.write_text(
                "\n".join(json.dumps(row) for row in rows) + "\n",
                encoding="utf-8",
            )
            report = build_selection_report(
                manifest, root / "cache", root / "report.json", root / "report.md", 3
            )
        self.assertTrue(report["inadequately_represented_strata"])
        self.assertFalse(report["network_retrieval_performed"])
        self.assertFalse(report["arrays_generated"])
        self.assertEqual(report["selected_kic_count"], 3)


if __name__ == "__main__":
    unittest.main()
