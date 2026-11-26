# Phase 2 Step 6C.3 — Repeat Static Audit

## Decision: GO WITH SEPARATE APPROVAL

The canary was not executed. There was no NASA/MAST access, network retrieval, model training, or modification of pilot arrays, caches, or the invalid backup.

## Audit results

- Real Step 5E baseline: **127 arrays, 76 caches, 1 invalid backup**
- Baseline schema and file validation: **passed**
- Read-only Windows process probe: **no active recovery process**
- Focused tests: **22 passed**, 2 expected warnings
- Full suite: **89 passed**, 13 subtests, 3 expected warnings
- Syntax check: **passed**

## Confirmed safeguards

- Exact baseline counts, statuses, paths, sizes, and SHA-256 values are validated.
- Duplicate paths, duplicate identity values, missing files, malformed records, and unexpected entries fail closed.
- Every original array/cache and the invalid backup is compared individually.
- Unexpected files, extra invalid backups, deletions, and modifications are rejected.
- Process matching uses exact approved recovery module/script identities and fails closed on untrusted PowerShell output.
- The expected output path is derived from the manifest and the cache path is exactly `data/raw/lightcurves/kic_1724961.npz`.
- NPZ schema, metadata, dimensions, phases, counts, finite populated values, and empty-bin NaN conventions are checked.
- Isolated FITS provenance and cache publication diagnostics are captured before cleanup.
- Setup, retrieval, validation, and publication failures cannot produce `PASS`.
- The script is permanently limited to KIC **1724961** and does not launch the remaining 71 TCEs.

## Remaining limitations

- No live retrieval was performed.
- Successful live FITS-to-cache provenance remains offline-tested rather than network-tested.
- If the filesystem is completely unavailable, report persistence cannot be guaranteed; the process fails non-zero and does not return `PASS`.
- Windows process behavior is covered by offline parser/mocking tests plus one read-only real process probe; no recovery process was started.

## Recommendation

**GO only with separate explicit approval for the single-KIC canary.** Do not authorize broader recovery automatically.
