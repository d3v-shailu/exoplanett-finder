# Phase 2 Step 6C.5 — Independent Static Audit

## Decision: GO WITH SEPARATE APPROVAL

The canary was **not executed**. There was no NASA/MAST access, network retrieval, model training, or modification of original pilot arrays, raw caches, or the invalid backup. Prior failed canary evidence was archived under `outputs/metrics/archive/`.

## Baseline verification

- Real Step 5E baseline: **127 arrays, 76 caches, 1 invalid backup**
- Schema, paths, sizes, SHA-256 values, and statuses: **validated**
- Duplicate paths and duplicate sample identities: **rejected**
- Missing, modified, deleted, or unexpected original files: **none**
- Invalid backup match: **true**
- Step 6B vs manifest sample ID: **match**
- Target array and target cache: **currently absent**

## Findings closed

- **F1:** Recursive inventory rejects nested FITS files, temporary files, unexpected directories, and nested invalid backups. Cleanup failure is a hard failure and its diagnostics survive retries.
- **F2:** Quoted tokens, module invocations, and direct script paths are matched. Sensitive null command lines fail closed. An OS-level exclusive lock is shared by the runner and canary. Process state is rechecked before every attempt and before publication.
- **F3:** The authoritative JSON is published last. `report_complete` and serialization statuses are persisted. Publication failure exits non-zero and never leaves PASS JSON.
- **F4:** Audit evidence includes input SHA-256 values, timestamps, command line, retrieval configuration, lock/process gates, attempt durations/errors, FITS provenance, cleanup results, derived scope, and sample-ID comparison.
- **F5:** Cache and array publication use exclusive creation and never overwrite existing valid or invalid files. Concurrent tests verify one winner.
- **F6:** Prior canary JSON and Markdown were archived with a UTC timestamp.
- **F7:** Relative non-dot root and absolute-path comparisons are normalized and fixture-tested.
- **F8:** FITS provenance distinguishes passed, failed, skipped_cache_reuse, not_applicable, and not_completed. Cache reuse never claims FITS success.

## Independent audit corrections made during this phase

- Allowed a valid pre-existing target cache to be reused without being flagged as unexpected.
- Retained the lock file after unlock to avoid a double-lock unlink race.
- Moved authoritative JSON publication after final Markdown publication and demoted PASS Markdown on failure.
- Bounded post-child queue reads.
- Separated FITS validation success from cache validation failure.
- Derived processed KIC/TCE scope from actual artifacts instead of hard-coding it.

## Verification

- Focused tests: **40 passed**
- Full suite: **107 passed**
- Syntax checks: **passed**
- Real baseline integrity: **all checks pass**
- Unexpected files/directories: **0**
- Modified/deleted originals: **0**

## Remaining limitations

- No live retrieval was performed; live FITS-to-cache provenance remains offline-tested.
- The process gate is covered by offline parser/mock tests and a read-only real probe, not a live concurrent run.
- If the filesystem prevents every report write, persistence cannot be guaranteed; the process exits non-zero and never returns PASS.
- The remaining 71 TCEs remain explicitly out of scope.

## Recommendation

**GO only with separate explicit approval for the single-KIC canary.** Do not authorize broader recovery automatically.
