# Phase 2 Step 6C.5 — Readiness Review

## Decision: GO WITH SEPARATE APPROVAL

The canary was **not executed**. There was no NASA/MAST access, network retrieval, model training, or modification of original pilot arrays, raw caches, or the invalid backup. The prior failed Step 6C canary report was moved to `outputs/metrics/archive/`.

## Target

- KIC: **1724961**
- Sample ID: `q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1`
- Expected array: `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__1724961__1.npz` (currently absent)
- Expected cache: `data/raw/lightcurves/kic_1724961.npz` (currently absent)
- Remaining 71 TCEs: **not started**

## Step 6C.4 findings closed

- **F1:** Recursive inventory rejects unexpected files, directories, nested FITS files, temporary files, and nested invalid backups. Cleanup failure is a hard attempt failure and its diagnostics survive a later retry.
- **F2:** Quoted command-line tokens, module invocations, and direct script paths are matched. Sensitive null command lines fail closed. The runner and canary share an OS-level exclusive lock. Process state is rechecked before every attempt and before publication, and the canary excludes its own parent.
- **F3:** The authoritative JSON is published last. `report_complete` and per-artifact serialization statuses are recorded. Report publication failure exits non-zero and never leaves a PASS JSON artifact.
- **F4:** Audit evidence includes input SHA-256 values, timestamps, command line, retrieval configuration, lock/process gates, per-attempt durations and errors, FITS provenance, cleanup results, derived scope, and an explicit Step 6B/manifest sample-ID comparison.
- **F5:** Cache and array publication use exclusive creation. Pre-existing valid or invalid files are never overwritten. Concurrent publication tests verify exactly one winner.
- **F6:** Prior canary JSON and Markdown evidence were archived with a UTC timestamp before new evidence could be written.
- **F7:** Relative non-dot root and absolute-path comparisons are normalized and covered by a dedicated fixture test.
- **F8:** FITS provenance distinguishes `passed`, `failed`, `skipped_cache_reuse`, `not_applicable`, and `not_completed`. Cache reuse is never reported as a successful FITS validation.

## Verification

- Focused tests: **40 passed**
- Full suite: **107 passed**
- Syntax checks: **passed**
- Real Step 5E baseline: **127 arrays, 76 caches, 1 invalid backup**
- Baseline integrity: **all checks pass**
- Unexpected files/directories: **0**
- Modified/deleted originals: **0**
- Invalid backup match: **true**
- Step 6B vs manifest sample ID: **match**

## Execution plan

1. Load the approved Step 6B target and Step 5E baseline.
2. Require exact baseline counts, schema, statuses, paths, sizes, and SHA-256 values.
3. Confirm the target array is absent and either reuse a valid target cache or retrieve once.
4. Acquire the exclusive recovery lock and abort on any active or indistinguishable sensitive recovery process.
5. Retrieve only KIC 1724961 with bounded attempts and isolated download directories.
6. Recheck process state before array publication.
7. Publish the canary array exclusively, then revalidate every original file and the permitted additions.
8. Publish the authoritative JSON last and return PASS only when every check succeeds.

## Remaining limitations

- No live retrieval was performed.
- Live FITS-to-cache provenance remains offline-tested.
- The process gate is covered by offline parser/mock tests and a read-only real probe, not a live concurrent run.
- If the filesystem prevents every report write, persistence cannot be guaranteed; the process exits non-zero and never returns PASS.
- The remaining 71 TCEs are explicitly out of scope.

## Recommendation

**GO only with separate explicit approval for the single-KIC canary.** Do not authorize broader recovery automatically.
