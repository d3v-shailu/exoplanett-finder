# TCE Metadata Phase 1 Read-Only Review

## Scope

Reviewed:

- `src/data/tce_metadata.py`
- `tests/test_tce_metadata.py`

No source code or tests were modified. The focused metadata test suite passed:

```text
7 passed
```

## Findings

| Check | Result | Findings |
|---|---|---|
| 1. Independent original-label and binary-label conflicts | **FAIL** | `kic_original_label_set` preserves original categories, but `label_conflict_with_kic` is computed only from mapped binary values at `src/data/tce_metadata.py:200`. Therefore AFP+NTP is not marked as a conflict even though the original labels differ. There is no separate `original_label_conflict_with_kic` field. |
| 2. Duplicate sample IDs globally across manifest entries | **PASS with scope** | `validate_unique_sample_ids` detects duplicate IDs across every record in the supplied sequence at `src/data/tce_metadata.py:69`. It correctly rejects duplicates before writes when called on the complete manifest. It is not a persistent registry and cannot detect duplicates across separate calls or previously written manifests. Phase 2 must call it once over the complete manifest or add equivalent manifest-level validation. |
| 3. Missing optional uncertainty fields | **PASS** | `_optional_float` returns `None` for absent or blank uncertainty values at `src/data/tce_metadata.py:243`. Present values are parsed as finite floats; malformed, infinite, or non-numeric values raise errors rather than being silently imputed. |
| 4. Malformed or missing delivery/KIC/TCE identifiers | **FAIL** | Empty values and colon-containing values are rejected by `build_sample_id` at `src/data/tce_metadata.py:39`. However, arbitrary non-empty values are accepted: a runtime probe produced an ID using `not-a-kic` and `not-a-tce`. The utility does not validate KIC numeric format, TCE planet-number format, delivery syntax, or reserved whitespace/content beyond trimming. |
| 5. Deterministic serialization and provenance preservation | **PASS** | The frozen dataclass and explicit insertion-ordered dictionary in `to_manifest_dict` at `src/data/tce_metadata.py:204` provide deterministic field ordering. Provenance fields including `source_table`, `tce_delivname`, `rowid`, `kepid`, `tce_plnt_num`, update metadata, and DV links are retained. Conflict label sets are sorted before storage. |
| 6. AutoVetter prediction columns blocked from model features through this utility | **PASS with scope** | The metadata constructor stores only an explicit schema, so arbitrary input columns are not copied. `validate` checks serialized keys against `av_pred_class` and `av_pp_` prefixes at `src/data/tce_metadata.py:190`. The manifest output contains neither prediction fields. This is a metadata-boundary guard, not a replacement for the feature builder's model-column allowlist. |

## Recommended fixes before Phase 2

1. Add distinct fields for:
   - original-label conflict: more than one value in `{PC, AFP, NTP}` for a KIC;
   - binary-label conflict: more than one mapped value in `{0, 1}` for a KIC.
   Preserve both flags even when they differ, especially for AFP+NTP.
2. Validate identity components using the catalogue's expected formats:
   - KIC identifier must be a valid positive integer;
   - TCE planet number must be a valid positive integer;
   - delivery and source identifiers must be non-empty, normalized, and restricted to the supported identifier grammar.
   Keep `rowid` as provenance and do not use it as the sole identity.
3. Keep duplicate detection at the complete-manifest boundary in Phase 2. If manifests can be appended incrementally, validate against the existing manifest before writing.
4. Retain the explicit metadata schema and continue enforcing model features through an allowlist in the feature-generation/model code.

## Conclusion

**Overall: FAIL pending two targeted fixes.**

The utility is safe for optional uncertainty handling, provenance serialization, and duplicate detection when used over a complete sequence. It does not yet satisfy the requirement to track original-label conflicts independently from binary-label conflicts, and its identity validation is too permissive for malformed identifiers. No Phase 2 implementation should proceed until those decisions are addressed.
