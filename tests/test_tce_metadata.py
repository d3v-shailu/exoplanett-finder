"""Tests for TCE-level identity and metadata utilities."""

import unittest

from src.data.tce_metadata import (
    TceMetadata,
    annotate_conflicts,
    build_sample_id,
    validate_sample_id,
    validate_unique_sample_ids,
)


def source_row(
    *,
    kepid: str = "123",
    planet_number: str = "1",
    label: str = "PC",
    period: str = "2.5",
) -> dict[str, str]:
    """Build a minimal source-like TCE row for unit tests."""
    return {
        "tce_delivname": "q1_q17_dr24_tce",
        "rowid": f"row-{kepid}-{planet_number}",
        "kepid": kepid,
        "tce_plnt_num": planet_number,
        "tce_period": period,
        "tce_time0bk": "132.5",
        "tce_duration": "2.0",
        "tce_depth": "50.0",
        "av_training_set": label,
    }


class TceMetadataTests(unittest.TestCase):
    """Cover identity, validation, provenance, and conflict preservation."""

    def test_builds_required_version_qualified_identity(self) -> None:
        self.assertEqual(
            build_sample_id("q1_q17_dr24_tce", "123", "2"),
            "q1_q17_dr24_tce:q1_q17_dr24_tce:123:2",
        )

    def test_accepts_valid_dr24_catalogue_identifiers(self) -> None:
        record = TceMetadata.from_mapping(source_row(kepid="1162345", planet_number="2"))
        self.assertEqual(record.kepid, "1162345")
        self.assertEqual(record.tce_plnt_num, "2")

    def test_metadata_validates_identity_and_preserves_labels(self) -> None:
        record = TceMetadata.from_mapping(source_row(label="AFP"))
        validate_sample_id(record.sample_id, record)
        self.assertEqual(record.original_label, "AFP")
        self.assertEqual(record.binary_label, 0)
        self.assertEqual(record.rowid, "row-123-1")
        self.assertNotIn("av_pred_class", record.to_manifest_dict())
        self.assertNotIn("av_pp_pc", record.to_manifest_dict())

    def test_rejects_duplicate_sample_ids(self) -> None:
        first = TceMetadata.from_mapping(source_row())
        duplicate = TceMetadata.from_mapping(source_row())
        with self.assertRaisesRegex(ValueError, "Duplicate TCE sample_id"):
            validate_unique_sample_ids([first, duplicate])

    def test_different_tces_have_unique_ids(self) -> None:
        first = TceMetadata.from_mapping(source_row(planet_number="1"))
        second = TceMetadata.from_mapping(
            source_row(planet_number="2", period="4.0")
        )
        validate_unique_sample_ids([first, second])
        self.assertNotEqual(first.sample_id, second.sample_id)

    def test_afp_ntp_has_only_original_label_conflict(self) -> None:
        records = [
            TceMetadata.from_mapping(source_row(planet_number="1", label="AFP")),
            TceMetadata.from_mapping(source_row(planet_number="2", label="NTP")),
        ]
        annotated = annotate_conflicts(records)
        self.assertTrue(all(record.original_label_conflict_with_kic for record in annotated))
        self.assertTrue(
            all(not record.binary_label_conflict_with_kic for record in annotated)
        )

    def test_pc_afp_has_both_conflict_flags(self) -> None:
        records = [
            TceMetadata.from_mapping(source_row(planet_number="1", label="PC")),
            TceMetadata.from_mapping(source_row(planet_number="2", label="AFP")),
        ]
        annotated = annotate_conflicts(records)
        self.assertEqual([record.original_label for record in annotated], ["PC", "AFP"])
        self.assertEqual(
            [record.binary_label for record in annotated],
            [1, 0],
        )
        self.assertTrue(all(record.original_label_conflict_with_kic for record in annotated))
        self.assertTrue(all(record.binary_label_conflict_with_kic for record in annotated))
        self.assertEqual(annotated[0].kic_original_label_set, ("AFP", "PC"))

    def test_same_original_labels_have_no_conflicts(self) -> None:
        records = [
            TceMetadata.from_mapping(source_row(planet_number="1", label="AFP")),
            TceMetadata.from_mapping(source_row(planet_number="2", label="AFP")),
        ]
        annotated = annotate_conflicts(records)
        self.assertTrue(all(not record.original_label_conflict_with_kic for record in annotated))
        self.assertTrue(all(not record.binary_label_conflict_with_kic for record in annotated))

    def test_rejects_invalid_tce_parameters_and_labels(self) -> None:
        with self.assertRaisesRegex(ValueError, "must be positive"):
            TceMetadata.from_mapping(source_row(period="0"))
        with self.assertRaisesRegex(ValueError, "Unsupported original TCE label"):
            TceMetadata.from_mapping(source_row(label="UNK"))

    def test_rejects_mismatched_identity(self) -> None:
        record = TceMetadata.from_mapping(source_row())
        with self.assertRaisesRegex(ValueError, "does not match"):
            validate_sample_id("q1_q17_dr24_tce:q1_q17_dr24_tce:999:1", record)

    def test_rejects_invalid_identifiers(self) -> None:
        invalid_values = (
            ("kepid", "0"),
            ("kepid", "-1"),
            ("kepid", "12.5"),
            ("tce_plnt_num", "0"),
            ("tce_plnt_num", "1.5"),
            ("tce_plnt_num", "-2"),
            ("tce_delivname", ""),
            ("tce_delivname", " q1_q17_dr24_tce"),
            ("tce_delivname", "q1:q17"),
            ("tce_delivname", "other_delivery"),
        )
        for field, value in invalid_values:
            row = source_row()
            row[field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValueError):
                    TceMetadata.from_mapping(row)

    def test_optional_uncertainties_are_none_when_absent(self) -> None:
        record = TceMetadata.from_mapping(source_row())
        self.assertIsNone(record.tce_period_err)
        self.assertIsNone(record.tce_depth_err)

    def test_serialization_preserves_provenance_and_conflicts(self) -> None:
        records = annotate_conflicts(
            [
                TceMetadata.from_mapping(source_row(planet_number="1", label="PC")),
                TceMetadata.from_mapping(source_row(planet_number="2", label="AFP")),
            ]
        )
        serialized = records[0].to_manifest_dict()
        self.assertEqual(serialized["rowid"], "row-123-1")
        self.assertEqual(serialized["tce_delivname"], "q1_q17_dr24_tce")
        self.assertTrue(serialized["original_label_conflict_with_kic"])
        self.assertTrue(serialized["binary_label_conflict_with_kic"])
        self.assertEqual(serialized["kic_original_label_set"], ["AFP", "PC"])
        self.assertEqual(list(serialized), list(records[0].to_manifest_dict()))


if __name__ == "__main__":
    unittest.main()
