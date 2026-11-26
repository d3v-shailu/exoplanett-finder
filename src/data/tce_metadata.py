"""Metadata and identity utilities for TCE-level light-curve samples."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
import re
from typing import Any, Mapping, Sequence

SOURCE_TABLE = "q1_q17_dr24_tce"
LABEL_MAPPING_VERSION = "PC=1;AFP=0;NTP=0"
LABEL_MAPPING = {"PC": 1, "AFP": 0, "NTP": 0}
AUTOVETTER_PREDICTION_PREFIXES = ("av_pred_class", "av_pp_")
SUPPORTED_DELIVERY_NAMES = frozenset({"q1_q17_dr24_tce"})
_POSITIVE_INTEGER = re.compile(r"^[1-9][0-9]*$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def _required_text(row: Mapping[str, Any], field: str) -> str:
    """Return a required non-empty text field."""
    value = str(row.get(field, "")).strip()
    if not value:
        raise ValueError(f"Missing required TCE metadata field: {field}")
    return value


def _required_identifier_text(row: Mapping[str, Any], field: str) -> str:
    """Return a required identifier without normalizing whitespace."""
    raw = row.get(field)
    if raw is None or str(raw) == "":
        raise ValueError(f"Missing required TCE metadata field: {field}")
    return str(raw)


def _finite_float(row: Mapping[str, Any], field: str, positive: bool = False) -> float:
    """Parse a finite numeric field, optionally requiring positivity."""
    raw = row.get(field)
    if raw is None or str(raw).strip() == "":
        raise ValueError(f"Missing required TCE metadata field: {field}")
    try:
        value = float(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Non-numeric TCE metadata field: {field}") from error
    if not math.isfinite(value):
        raise ValueError(f"Non-finite TCE metadata field: {field}")
    if positive and value <= 0:
        raise ValueError(f"TCE metadata field must be positive: {field}")
    return value


def build_sample_id(
    tce_delivname: str,
    kepid: str | int,
    tce_plnt_num: str | int,
    source_table: str = SOURCE_TABLE,
) -> str:
    """Build an identity using the observed DR24 delivery-name grammar."""
    source = _validate_identifier(source_table, "source_table")
    delivery = _validate_delivery(tce_delivname)
    star = _validate_positive_integer(kepid, "kepid")
    planet_number = _validate_positive_integer(tce_plnt_num, "tce_plnt_num")
    return f"{source}:{delivery}:{star}:{planet_number}"


def _validate_identifier(value: str | int, field: str) -> str:
    """Validate a non-whitespace, non-colon identifier component."""
    text = str(value)
    if not text or text != text.strip() or ":" in text or not _IDENTIFIER.fullmatch(text):
        raise ValueError(f"Invalid {field} identifier: {value!r}")
    return text


def _validate_positive_integer(value: str | int, field: str) -> str:
    """Validate and normalize a canonical positive integer identifier."""
    text = str(value)
    if not _POSITIVE_INTEGER.fullmatch(text):
        raise ValueError(f"Invalid {field} identifier: {value!r}")
    return text


def _validate_delivery(value: str) -> str:
    """Validate the delivery grammar observed in the DR24 catalogue export."""
    delivery = _validate_identifier(value, "tce_delivname")
    if delivery not in SUPPORTED_DELIVERY_NAMES:
        raise ValueError(f"Unsupported tce_delivname identifier: {delivery!r}")
    return delivery


def validate_sample_id(sample_id: str, metadata: "TceMetadata") -> None:
    """Ensure an identity matches the metadata that produced it."""
    expected = build_sample_id(
        metadata.tce_delivname,
        metadata.kepid,
        metadata.tce_plnt_num,
        metadata.source_table,
    )
    if sample_id != expected:
        raise ValueError(f"Sample ID does not match TCE metadata: {sample_id!r}")


def validate_unique_sample_ids(metadata: Sequence["TceMetadata"]) -> None:
    """Reject duplicate sample identities before any output is written."""
    by_id: dict[str, int] = {}
    for index, record in enumerate(metadata):
        if record.sample_id in by_id:
            previous = by_id[record.sample_id]
            raise ValueError(
                f"Duplicate TCE sample_id {record.sample_id!r} at rows "
                f"{previous} and {index}"
            )
        by_id[record.sample_id] = index


@dataclass(frozen=True)
class TceMetadata:
    """Validated source metadata for one TCE-level dataset sample."""

    sample_id: str
    source_table: str
    tce_delivname: str
    rowid: str
    kepid: str
    tce_plnt_num: str
    tce_period: float
    tce_time0bk: float
    tce_duration: float
    tce_depth: float
    original_label: str
    binary_label: int
    original_label_conflict_with_kic: bool = False
    binary_label_conflict_with_kic: bool = False
    kic_original_label_set: tuple[str, ...] = ()
    label_mapping_version: str = LABEL_MAPPING_VERSION
    rowupdate: str = ""
    tce_datalink_dvs: str = ""
    tce_datalink_dvr: str = ""
    split: str = ""
    tce_period_err: float | None = None
    tce_time0bk_err: float | None = None
    tce_time0: float | None = None
    tce_time0_err: float | None = None
    tce_duration_err: float | None = None
    tce_depth_err: float | None = None
    tce_num_transits: float | None = None
    tce_quarters: str = ""
    raw_cache_path: str = ""
    array_path: str = ""
    processing_status: str = "pending"
    failure_stage: str = ""
    failure_reason: str = ""
    is_valid_tce: bool = True

    @classmethod
    def from_mapping(
        cls,
        row: Mapping[str, Any],
        *,
        split: str = "",
        kic_original_label_set: Sequence[str] | None = None,
    ) -> "TceMetadata":
        """Validate a catalogue row and construct TCE-level metadata."""
        source_table = str(row.get("source_table", SOURCE_TABLE))
        tce_delivname = _required_identifier_text(row, "tce_delivname")
        kepid = _required_identifier_text(row, "kepid")
        tce_plnt_num = _required_identifier_text(row, "tce_plnt_num")
        rowid = _required_text(row, "rowid")
        original_label = _required_text(row, "av_training_set").upper()
        if original_label not in LABEL_MAPPING:
            raise ValueError(f"Unsupported original TCE label: {original_label}")
        binary_label = LABEL_MAPPING[original_label]
        sample_id = build_sample_id(
            tce_delivname, kepid, tce_plnt_num, source_table
        )
        record = cls(
            sample_id=sample_id,
            source_table=source_table,
            tce_delivname=tce_delivname,
            rowid=rowid,
            kepid=kepid,
            tce_plnt_num=tce_plnt_num,
            tce_period=_finite_float(row, "tce_period", positive=True),
            tce_time0bk=_finite_float(row, "tce_time0bk"),
            tce_duration=_finite_float(row, "tce_duration", positive=True),
            tce_depth=_finite_float(row, "tce_depth"),
            original_label=original_label,
            binary_label=binary_label,
            kic_original_label_set=tuple(
                sorted(set(kic_original_label_set or (original_label,)))
            ),
            rowupdate=str(row.get("rowupdate", "")).strip(),
            tce_datalink_dvs=str(row.get("tce_datalink_dvs", "")).strip(),
            tce_datalink_dvr=str(row.get("tce_datalink_dvr", "")).strip(),
            split=split,
            tce_period_err=_optional_float(row, "tce_period_err"),
            tce_time0bk_err=_optional_float(row, "tce_time0bk_err"),
            tce_time0=_optional_float(row, "tce_time0"),
            tce_time0_err=_optional_float(row, "tce_time0_err"),
            tce_duration_err=_optional_float(row, "tce_duration_err"),
            tce_depth_err=_optional_float(row, "tce_depth_err"),
            tce_num_transits=_optional_float(row, "tce_num_transits"),
            tce_quarters=str(row.get("tce_quarters", "")).strip(),
        )
        record.validate()
        return record

    def validate(self) -> None:
        """Validate identity, labels, parameters, and model-field boundaries."""
        validate_sample_id(self.sample_id, self)
        if self.original_label not in LABEL_MAPPING:
            raise ValueError(f"Unsupported original TCE label: {self.original_label}")
        if self.binary_label != LABEL_MAPPING[self.original_label]:
            raise ValueError("Binary label does not match original TCE label")
        if self.tce_period <= 0 or self.tce_duration <= 0:
            raise ValueError("TCE period and duration must be positive")
        if not all(
            math.isfinite(value)
            for value in (self.tce_period, self.tce_time0bk, self.tce_duration, self.tce_depth)
        ):
            raise ValueError("Required TCE parameters must be finite")
        if any(
            field.startswith(AUTOVETTER_PREDICTION_PREFIXES)
            for field in self.to_manifest_dict()
        ):
            raise ValueError("AutoVetter prediction fields cannot enter metadata schema")

    def with_conflict_context(self, labels: Sequence[str]) -> "TceMetadata":
        """Return this record with a deterministic per-KIC label context."""
        normalized = tuple(sorted(set(labels)))
        if not normalized or any(label not in LABEL_MAPPING for label in normalized):
            raise ValueError("Conflict context contains an unsupported original label")
        return replace(
            self,
            original_label_conflict_with_kic=len(normalized) > 1,
            binary_label_conflict_with_kic=(
                len({LABEL_MAPPING[label] for label in normalized}) > 1
            ),
            kic_original_label_set=normalized,
        )

    def to_manifest_dict(self) -> dict[str, Any]:
        """Return a stable, JSON-compatible manifest record."""
        return {
            "sample_id": self.sample_id,
            "source_table": self.source_table,
            "tce_delivname": self.tce_delivname,
            "rowid": self.rowid,
            "kepid": self.kepid,
            "tce_plnt_num": self.tce_plnt_num,
            "rowupdate": self.rowupdate,
            "tce_datalink_dvs": self.tce_datalink_dvs,
            "tce_datalink_dvr": self.tce_datalink_dvr,
            "split": self.split,
            "tce_period": self.tce_period,
            "tce_period_err": self.tce_period_err,
            "tce_time0bk": self.tce_time0bk,
            "tce_time0bk_err": self.tce_time0bk_err,
            "tce_time0": self.tce_time0,
            "tce_time0_err": self.tce_time0_err,
            "tce_duration": self.tce_duration,
            "tce_duration_err": self.tce_duration_err,
            "tce_depth": self.tce_depth,
            "tce_depth_err": self.tce_depth_err,
            "tce_num_transits": self.tce_num_transits,
            "tce_quarters": self.tce_quarters,
            "original_label": self.original_label,
            "binary_label": self.binary_label,
            "original_label_conflict_with_kic": self.original_label_conflict_with_kic,
            "binary_label_conflict_with_kic": self.binary_label_conflict_with_kic,
            "kic_original_label_set": list(self.kic_original_label_set),
            "label_mapping_version": self.label_mapping_version,
            "raw_cache_path": self.raw_cache_path,
            "array_path": self.array_path,
            "processing_status": self.processing_status,
            "failure_stage": self.failure_stage,
            "failure_reason": self.failure_reason,
            "is_valid_tce": self.is_valid_tce,
        }


def _optional_float(row: Mapping[str, Any], field: str) -> float | None:
    """Parse an optional finite numeric field."""
    raw = row.get(field)
    if raw is None or str(raw).strip() == "":
        return None
    return _finite_float(row, field)


def annotate_conflicts(records: Sequence[TceMetadata]) -> list[TceMetadata]:
    """Annotate each record with all original labels observed for its KIC."""
    labels_by_kic: dict[str, set[str]] = {}
    for record in records:
        labels_by_kic.setdefault(record.kepid, set()).add(record.original_label)
    return [
        record.with_conflict_context(sorted(labels_by_kic[record.kepid]))
        for record in records
    ]
