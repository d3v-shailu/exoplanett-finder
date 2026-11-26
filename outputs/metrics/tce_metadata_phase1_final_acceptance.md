# TCE Metadata Phase 1 Final Acceptance Review

## Scope

Read-only review of:

- `src/data/tce_metadata.py`
- `tests/test_tce_metadata.py`

Only this acceptance report was created. No source code, tests, datasets, splits, caches, models, or other outputs were modified.

## Acceptance checks

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | AFP + NTP produces `original_label_conflict=True` and `binary_label_conflict=False` | **PASS** | `annotate_conflicts` compares original labels and mapped labels independently. The focused test `test_afp_ntp_has_only_original_label_conflict` passes. |
| 2 | PC + AFP produces both conflict flags `True` | **PASS** | The focused test `test_pc_afp_has_both_conflict_flags` passes and verifies both flags plus preserved original labels. |
| 3 | Same original labels produce both flags `False` | **PASS** | The focused test `test_same_original_labels_have_no_conflicts` passes. |
| 4 | Invalid and whitespace-padded identifiers are rejected | **PASS** | Positive-integer validation rejects zero, negative, decimal, and malformed KIC/TCE numbers. Delivery validation rejects empty, whitespace-padded, colon-containing, and unsupported values. |
| 5 | Actual DR24 delivery identifier is accepted | **PASS** | The raw catalogue contains `q1_q17_dr24_tce` for all 20,367 records. The test `test_accepts_valid_dr24_catalogue_identifiers` passes. |
| 6 | Missing optional uncertainty fields remain valid | **PASS** | `_optional_float` returns `None` for absent fields. The test `test_optional_uncertainties_are_none_when_absent` passes. |
| 7 | Provenance serialization remains deterministic | **PASS** | `to_manifest_dict` uses a fixed field order and preserves `source_table`, delivery, `rowid`, KIC, TCE number, update metadata, and DV links. Serialization/provenance tests pass. |
| 8 | AutoVetter prediction fields remain excluded | **PASS** | Metadata serialization uses an explicit schema and contains no `av_pred_class` or `av_pp_*` fields. The leakage guard passes. |
| 9 | Duplicate detection works across the complete supplied manifest | **PASS** | `validate_unique_sample_ids` checks every record in the supplied sequence and rejects duplicate sample IDs. The duplicate-ID test passes. |
| 10 | All regression tests pass | **PASS** | `45 passed, 1 warning, 10 subtests passed`. The warning is the pre-existing matplotlib `tight_layout` warning in error analysis. |

## Remaining limitations

- Duplicate detection is in-memory and applies to the complete sequence supplied to `validate_unique_sample_ids`; Phase 2 must call it before writing the full manifest or explicitly validate against an existing manifest when appending.
- Delivery validation currently allows the observed DR24 delivery name only. Future catalogue deliveries will require an intentional allowlist update rather than being accepted automatically.
- `rowid` remains provenance and is not used as the sample identity, as required.

## Decision

# ACCEPT

Phase 1 metadata identity and conflict handling satisfy the reviewed requirements. Phase 2 may proceed after its own approval checkpoint. No Phase 2 work was started.
