# TCE-Level Light-Curve Dataset Redesign Plan

## Status

**Planning only - approval required before implementation.**

This plan does not modify source code, datasets, labels, split assignments, caches, models, or existing outputs. It is based on:

- `outputs/metrics/tce_association_audit.md`
- `outputs/metrics/conflicting_tce_label_investigation.md`
- `outputs/metrics/nasa_dr24_tce_schema_research.md`
- Current light-curve loader, phase-folding, dataset-generation modules, and tests.

## 1. Current architecture

### Existing flow

1. `src/data/lightcurve_loader.py`
   - Reads training TCE metadata but currently keeps only the first row for each KIC.
   - Retrieves/stitches one Kepler long-cadence raw light curve per KIC.
   - Caches `time_bkjd`, `flux`, and quarter metadata as `kic_<kepid>.npz`.
2. `src/preprocessing/lightcurve.py`
   - Cleans finite observations, sorts timestamps, collapses duplicate timestamps, masks the TCE transit, and flattens the curve.
3. `src/preprocessing/phase_fold.py`
   - Folds observations using each TCE's period and BKJD epoch.
   - Produces a 2001-bin global view and a 201-bin local view.
   - Uses robust median binning and NaN for empty bins.
4. `src/features/lightcurve_dataset.py`
   - Reads only one TCE per KIC.
   - Writes one `kic_<kepid>.npz`, so multiple TCE outputs would collide.
   - Reports success/failure at KIC level rather than TCE level.

### Evidence requiring redesign

- Training contains 12,572 valid TCE rows across 7,892 KICs.
- 952 training KICs have three or more TCEs; the maximum is eight.
- 58 training KICs have conflicting binary labels; their 149 rows are distinct TCE hypotheses.
- The raw cache is correctly reusable: one raw curve per KIC can support multiple deterministic folds.
- `rowid` is useful provenance but has no documented cross-version stability guarantee.
- The version-qualified identity proposed by schema research is:

```text
q1_q17_dr24_tce:<tce_delivname>:<kepid>:<tce_plnt_num>
```

## 2. Proposed TCE-level sample metadata schema

Each valid TCE row should become one logical sample. Metadata should be stored in an indexed manifest (CSV or JSON Lines) in addition to the numerical array file.

### Identity and provenance

- `sample_id`: `q1_q17_dr24_tce:<tce_delivname>:<kepid>:<tce_plnt_num>`
- `source_table`: `q1_q17_dr24_tce`
- `tce_delivname`
- `rowid`: source-row provenance, never the sole identity
- `kepid`: raw-light-curve/cache key and split grouping key
- `tce_plnt_num`
- `rowupdate`
- `tce_datalink_dvs`
- `tce_datalink_dvr`
- `split`: `train`, `validation`, or `test`
- `raw_cache_path`
- `array_path`
- `processing_status`
- `failure_stage`
- `failure_reason`

### TCE parameters

- `tce_period`, `tce_period_err`
- `tce_time0bk`, `tce_time0bk_err`
- `tce_time0`, `tce_time0_err`
- `tce_duration`, `tce_duration_err`
- `tce_depth`, `tce_depth_err`
- `tce_num_transits`
- `tce_quarters`

### Labels and audit fields

- `original_label`: exact `PC`, `AFP`, or `NTP`
- `binary_label`: `1` for PC and `0` for AFP/NTP, derived separately
- `label_conflict_with_kic`: whether the KIC has more than one original/binary label
- `kic_original_label_set`: sorted labels observed for that KIC
- `label_mapping_version`: explicit mapping identifier
- `is_valid_tce`: validation result

AutoVetter prediction fields (`av_pred_class`, `av_pp_*`, and related prediction outputs) must not be model features. They should not be included in numerical model arrays; if retained for provenance, they must be explicitly audit-only and excluded by schema validation.

## 3. Stable sample identity

Use the required version-qualified identity:

```text
q1_q17_dr24_tce:<tce_delivname>:<kepid>:<tce_plnt_num>
```

Implementation requirements:

- Treat `sample_id` as a string, never as a numeric ID.
- Reject duplicate `sample_id` values before writing any output.
- Validate that the identity components match the source row.
- Preserve `rowid` as provenance and include it in the manifest.
- Do not claim that this identity is immutable across future catalogue versions; the source table/delivery qualifier is part of the identity.
- If a future source contains repeated `(tce_delivname, kepid, tce_plnt_num)`, fail explicitly and require a disambiguation policy rather than silently suffixing IDs.

## 4. Raw-cache reuse

Keep the current raw-cache contract unchanged:

```text
data/raw/lightcurves/kic_<kepid>.npz
```

For each TCE:

1. Load the KIC cache once per KIC within a generation run.
2. Clean the raw observations once per KIC and reuse the cleaned arrays.
3. Apply each TCE's own period, epoch, and duration to create an independent fold.
4. Do not copy or redownload raw observations per TCE.

The cache layer should remain keyed by `kepid`; the processed layer must be keyed by `sample_id`.

## 5. Numerical output design

Use sample-level filenames that cannot collide, for example a sanitized deterministic filename derived from the sample ID:

```text
data/processed/lightcurves_tce/<split>/q1_q17_dr24_tce__<kepid>__<tce_plnt_num>.npz
```

The exact filename encoding must be reversible or accompanied by the manifest. The preferred source of truth is an indexed manifest with `sample_id` and `array_path`; filenames are storage details.

Each TCE array should contain:

- `sample_id` as metadata only
- `time_bkjd` and `flux_flattened` for auditing/reprocessing
- `global_phase`, `global_flux`, `global_counts`
- `local_phase`, `local_flux`, `local_counts`

Global and local arrays remain 2001 and 201 bins, respectively. Their phase ranges, normalization, empty-bin policy, and time reference must be recorded in the manifest or report.

Do not overwrite existing KIC-keyed outputs. Use a new versioned output root, such as `data/processed/lightcurves_tce/`, and leave the existing `data/processed/lightcurves/` pilot untouched.

## 6. Labels and conflicts

- Preserve `PC`, `AFP`, and `NTP` exactly in `original_label`.
- Derive `binary_label` only as a downstream task label.
- Never replace `original_label` with the binary value.
- Compute conflict flags from all TCE rows for the KIC within the same split.
- Do not resolve, discard, or relabel the 58 conflicting training KICs.
- Preserve the full per-KIC label set in every affected sample's metadata.
- Report conflict counts separately for original-category conflicts and binary conflicts.

## 7. Failure model

Failures must be recorded per TCE, not only per KIC. A missing raw cache may produce multiple TCE failures sharing one KIC-level cause, but each sample must still have its own manifest record.

Recommended statuses:

- `success`
- `invalid_tce_parameters`
- `missing_raw_cache`
- `invalid_cache`
- `insufficient_observations`
- `phase_fold_failure`
- `array_write_failure`
- `duplicate_sample_id`

Partial failure is allowed: one TCE can fail while other TCEs for the same KIC succeed. The run must continue, preserve all failure records, and return a non-success status or clearly documented partial result according to the CLI contract.

## 8. Splitting and overrepresentation

Do not change existing row-level split assignments. The current train/validation/test files already keep KICs disjoint and must remain the source of split membership.

The redesigned generator should:

- Read each split independently.
- Assert no KIC occurs in more than one split.
- Assign every TCE row to the split containing its KIC.
- Never repartition or randomly split TCE samples.
- Preserve exact TCE-row accounting across generated manifests.

Because 7,892 stars produce 12,572 training TCEs, one-star-many-TCEs can overweight certain stars. The plan is:

- Generate one sample per valid TCE for scientific completeness.
- Track `tce_count_for_kic` and per-KIC sample counts.
- Provide per-star weighting or a configurable per-KIC cap at model-training time, not during raw dataset generation.
- Report both sample-level and KIC-level class distributions.
- Keep all samples from a KIC in one split and one evaluation group.

## 9. Backward compatibility and migration

- Do not modify the existing KIC-level pilot outputs or baseline model inputs.
- Add a separate TCE-level generator/output namespace.
- Keep existing CLI behavior available until the new generator is validated.
- Version the new manifest/report schema.
- Provide a regeneration command that starts from existing raw KIC caches and split CSVs.
- Regeneration must be idempotent and deterministic in a clean output directory.
- Never overwrite existing files by default; require an explicit empty output directory or an explicit replace flag after safeguards.
- Existing KIC-level outputs remain valid historical/pilot artifacts but must not be mixed with TCE-level samples.

## 10. File-by-file implementation plan

### `src/data/lightcurve_loader.py`

- Add a general split-reader that returns every valid TCE row, not only the first row per KIC.
- Extend `TceRecord` with provenance and label fields, or introduce a separate immutable `TceMetadata` type while preserving current callers.
- Add source identity construction and duplicate-ID validation.
- Keep raw retrieval/cache APIs KIC-keyed and backward-compatible.
- Add a per-run KIC cache memoization layer only if it does not alter cache contents.
- Add tests for all-row reading, identity construction, and duplicate rejection.

### `src/preprocessing/phase_fold.py`

- Reuse existing fold, duration conversion, normalization, and binning behavior.
- Keep the API parameterized by one TCE record.
- Add validation that outputs carry no identifier or label as numerical features.
- Add deterministic tests for distinct TCE parameters producing distinct phase grids/views.

### `src/features/lightcurve_dataset.py`

- Replace first-row selection with all-row TCE iteration.
- Process rows grouped by KIC so each raw cache is loaded/cleaned once.
- Write sample-level arrays under a new versioned output directory.
- Write an indexed manifest with one record per TCE, including successes and failures.
- Reject duplicate sample IDs before output.
- Preserve existing KIC-level CLI/default outputs unless a new explicit TCE-level CLI mode is selected.
- Add split-wide integrity checks and deterministic ordering.

### New `src/features/tce_dataset.py` or equivalent

- Prefer a dedicated TCE-level orchestration module rather than overloading the pilot generator.
- Own manifest schema, sample ID creation, split accounting, conflict flags, per-TCE status, and collision-safe paths.
- Expose a CLI for one split or all splits.
- Never access validation/test data during a training-only pilot command.

### `src/data/split.py`

- Do not change split assignments or the existing grouping strategy.
- Add read-only validation helpers if needed to verify expanded TCE manifests retain zero KIC overlap.
- Preserve current split reports and outputs.

### `src/data/ingest.py`

- Do not change label mapping or cleaned CSV output in this redesign phase.
- If future provenance fields are required, add them only through a separately approved ingestion migration; do not silently regenerate current cleaned data.

### `tests/test_lightcurve_dataset.py`

- Preserve current pilot tests.
- Add TCE-level tests using temporary synthetic split CSVs and synthetic KIC caches.

### New tests

- `tests/test_tce_dataset.py` for orchestration, manifest, identity, failures, and split invariants.
- Extend phase-fold tests only where behavior remains backward-compatible.

### Reports and documentation

- Add a TCE-level manifest schema/report under a new output name.
- Keep current readiness and association reports unchanged as historical audit records.
- Document that Autovetter predictions are excluded from model features.

## 11. Required test plan

1. One KIC with one TCE produces one deterministic sample.
2. One KIC with multiple TCEs produces one sample per valid TCE.
3. Different periods, epochs, and durations produce correctly parameterized global/local views.
4. Conflicting labels preserve `original_label`, `binary_label`, conflict flags, and all rows.
5. Duplicate sample IDs are rejected before writes.
6. Missing raw cache records every affected TCE as failed without fabricating data.
7. Invalid period, epoch, or duration is rejected per TCE.
8. Partial failure allows another TCE from the same KIC to succeed.
9. No KIC overlaps across train/validation/test manifests.
10. Repeated generation in a clean directory produces byte-equivalent metadata and numerically equivalent arrays.
11. Existing 32-test suite remains passing.
12. AutoVetter prediction columns are absent from numerical arrays and model feature schemas.
13. Exact TCE-row accounting is preserved: success plus failure equals valid input rows.
14. Output paths are collision-free and every manifest path resolves to the intended sample.
15. Per-KIC sample counts and class distributions are reported separately from per-sample counts.

## Approval checkpoint

Implementation must not begin until the following are explicitly approved:

- one-sample-per-valid-TCE policy;
- sample identity `q1_q17_dr24_tce:<tce_delivname>:<kepid>:<tce_plnt_num>`;
- `rowid` retained as provenance but not sole identity;
- new versioned output namespace, leaving existing outputs untouched;
- per-KIC grouping and no split reassignment;
- explicit preservation of conflicting labels and PC/AFP/NTP categories;
- failure and partial-success semantics;
- overrepresentation handling deferred to model-training weights/caps.

**Approval required before source-code changes or any full dataset generation.**
