# Phase 2 Step 6C.6 — Independent Static Audit of Step 6C.5

**Decision: NO-GO**

This is an independent audit of the Step 6C.5 implementation and evidence. The authoritative artifact is the JSON report (`tce_validation_pilot_step6c6_independent_audit.json`); this Markdown is a derivative.

Four of the eight Step 6C.4 findings (F2, F3, F4, F8) are **not fully closed**. Each has at least one independently reproduced gap that violates its stated closure requirement. Under the audit decision rule, any unresolved high-severity safety or evidence-integrity issue requires NO-GO.

## Execution confirmations

- No single-KIC canary was executed.
- No NASA/MAST access or network retrieval occurred.
- No recovery was started for any KIC or TCE.
- No model training occurred.
- No Step 6C.5 source or test file was modified.
- No pilot array, raw cache, or invalid backup was modified, regenerated, deleted, renamed, or overwritten.
- The archived prior canary evidence was not altered.
- No Step 6C.5 report was overwritten.
- Only read-only inspection and isolated temporary-directory probes were used.

## Target and baseline

- KIC `1724961`, sample `q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1`.
- Target array and target cache are both absent.
- Baseline (`tce_validation_pilot_recovery_pre_hashes.json`) independently validated: **127 arrays, 76 caches, 1 invalid backup**, `all_checks_pass=true`.
- No unexpected array/cache files or directories; no modified or deleted originals; invalid-backup match true; plan-vs-manifest sample ID match true; plan output path matches the manifest-derived path.

## Source hashes

Recomputed SHA-256 values match the Step 6C.5 readiness report exactly:

| File | SHA-256 |
|---|---|
| `src/features/atomic_io.py` | `1641a44e...11613` |
| `src/data/lightcurve_loader.py` | `5ef61899...d64168c` |
| `src/features/tce_validation_pilot_run.py` | `3304d0d0...23d6817` |
| `src/features/tce_validation_pilot_step6c.py` | `6cd61b36...49ec69` |
| `scripts/tce_validation_pilot_step6c_canary.py` | `670aa736...782f8` |
| `tests/test_tce_validation_pilot_run.py` | `25477206...df7305` |

## Archive integrity

- `archive/tce_validation_pilot_step6c_canary.prior-20261112T055711Z.json`: 13,713 bytes, SHA-256 `c613aa1b...ff64d`.
- `archive/tce_validation_pilot_step6c_canary.prior-20261112T055711Z.md`: 11,728 bytes, SHA-256 `104a0683...12970`.
- JSON decision `FAIL`, 2 attempts, target KIC 1724961, `other_kics_processed=false`, `remaining_71_tces_started=false`, `output_exists=false`, `cache_valid=false`, post-integrity 127/76, invalid-backup match true. Markdown is consistent.
- No pre-archive digest exists, so byte-for-byte comparison against the originals is **INCONCLUSIVE**; current digests and internal consistency are confirmed.

## Finding results

### F1 — Recursive inventory and cleanup — **PASS**

- `verify_canary_integrity` uses recursive `rglob` inventories for arrays, caches, and `*.invalid`, and separately inventories directories (`tce_validation_pilot_step6c.py:221`, `:244-248`, `:275-276`).
- Nested FITS/temp/unexpected files, unexpected directories, and extra invalid backups all fail the integrity check.
- Cleanup runs in `finally`; a cleanup error becomes a raised `RuntimeError` and a failed attempt (`tce_validation_pilot_run.py:276`, `:371-427`).
- Earlier failed-attempt provenance survives a later successful retry (`tce_validation_pilot_run.py:237-253`).
- No successful attempt leaves a temporary directory behind.

### F2 — Process and concurrency safety — **FAIL**

Verified: direct `-m` module invocation, quoted interpreter path, direct script path, `cmd.exe /c`, null-command-line fail-closed behavior, exclusive OS lock, retained lock file, and self/parent exclusion.

Reproduced gaps:

- **High:** `powershell -Command "python -m src.features.tce_validation_pilot_run"` is **not** matched. `shlex.split(posix=False)` keeps the quoted payload as one token and `-Command` is never unwrapped (`_is_recovery_command`, `tce_validation_pilot_step6c.py:479`).
- **High:** `python -c "from src.features import tce_validation_pilot_run as r; r.main()"` is **not** matched (split package/module import).
- **Medium:** the canary locks `root / lock_path` (`tce_validation_pilot_step6c_canary.py:581`) while the runner locks `lock_path or DEFAULT_LOCK_PATH` relative to cwd (`tce_validation_pilot_run.py:742`). They share a lock only for the default root/cwd pairing.
- **Medium:** no process gate immediately before report publication (gates exist at pre-retrieval, each attempt, and pre-array-publication).
- **Low:** concurrency tests are thread-based in one process; no multi-process or live PowerShell enumeration test.

### F3 — Report publication safety — **FAIL**

Verified: order is provisional Markdown → final Markdown → authoritative JSON last; each individual write is atomic; a single JSON failure demotes the Markdown and leaves no PASS JSON.

Reproduced gaps:

- **High:** a double failure leaves a persisted Markdown claiming **PASS** with no authoritative JSON. Probe: final Markdown succeeds, JSON fails, demotion rewrite fails → `markdown_claims_pass=true`, `markdown_says_pending=false`, `json_exists=false`. Reachable because `_run_canary` retries publication with a FAIL report, and if writes still fail the first PASS Markdown remains (`_publish_reports`, `tce_validation_pilot_step6c_canary.py:255-325`).
- **High:** a pre-existing PASS JSON survives a failed new JSON write when `_publish_reports` is called directly (latent; production archives first).
- **High:** if `_archive_existing_reports` fails, `run_canary` returns FAIL in memory but writes/demotes nothing, leaving any stale PASS report persisted (`:625-641`).
- **Medium:** the PASS decision is computed with hardcoded `report_serialized=True` and `report_complete=True` before publication (`:510-517`).
- **Medium:** the two-file publication is not atomic as a pair; there is a crash window between final Markdown and JSON.

### F4 — Audit evidence completeness — **FAIL**

Verified: input hashes are recomputed from actual files; start/finish timestamps, command line, retrieval config, lock/process-gate results, per-attempt durations/errors, FITS provenance, cleanup diagnostics, and the plan-vs-manifest sample-ID comparison are recorded.

Reproduced gaps:

- **High:** processed scope under-reports on failed retrieval. `_derive_scope` adds the target KIC only when `retrieval_status` is non-null, so a failed retrieval that contacted MAST reports `processed_kics=[]` and `processed_tces=[]` (`_derive_scope`, `tce_validation_pilot_step6c_canary.py:83-113`).
- **Medium:** the run audit hashes only baseline, plan, manifest, and the canary script — not `atomic_io`, `lightcurve_loader`, `tce_validation_pilot_run`, `tce_validation_pilot_step6c`, or the tests.
- **Medium:** `report_serialized`/`report_complete` are hardcoded and presented as observed evidence.
- **Low:** worker `fits_validation` is inferred from FITS file presence rather than the validator return value (`tce_validation_pilot_run.py:262-267`).

### F5 — Race-safe publication — **PASS**

- `exclusive_publish` uses `os.link` (fails on existing destination) with an `O_CREAT|O_EXCL` exclusive-copy fallback (`atomic_io.py:25-57`).
- Probe: publishing onto an existing destination raised `FileExistsError` and preserved the original bytes.
- Array and cache writers validate the temporary artifact before publishing and unlink it on failure (`tce_validation_pilot_run.py:176-196`, `lightcurve_loader.py:85-115`).
- A destination appearing between validation and publication is still rejected atomically by the OS primitive.
- Caveat: concurrency tests are thread-based; the guarantee rests on the OS primitive, not a real multi-process test. The fallback copy is not fsynced at the destination.

### F6 — Archived evidence — **PASS**

- `run_canary` archives prior reports before `_run_canary` (`:621-642`); `_archive_existing_reports` uses a UTC timestamp plus a collision counter and never overwrites (`:135-157`).
- Both archived files exist, are internally consistent, and report the expected prior FAIL with 2 attempts and intact 127/76 post-integrity counts.
- Caveats: no pre-archive digest exists (byte-for-byte comparison INCONCLUSIVE); the two renames are not a single transaction; an archive failure can leave stale reports (cross-reference F3).

### F7 — Relative root handling — **PASS**

- `_rooted_path` only prepends root for relative paths; `_paths_equal` resolves both sides; `_relative_to_root` resolves mixed relative/absolute forms (`tce_validation_pilot_step6c_canary.py:58-80`, `tce_validation_pilot_step6c.py:43-50`).
- Probe: relative and absolute forms both normalize to `data/a.npz`.
- A path outside the root raises `ValueError` (fail-closed); no duplicated prefixes or escapes.
- Dedicated fixture test `test_relative_non_dot_root_path_comparison` exists.

### F8 — Provenance accuracy — **FAIL**

Verified: cache reuse sets `skipped_cache_reuse`; MAST success sets `passed`; cache-validation failure preserves the prior FITS state; each attempt keeps its own provenance and cleanup result.

Reproduced gap:

- **High:** a retry that succeeds from cache is labeled `download_success`. Probe: first attempt `ValueError`, second returns `source='cache'` → status `download_success`, source `cache`, attempts 2. `_retrieve_with_retries` returns the literal `"download_success"` regardless of `result.source` (`tce_validation_pilot_run.py:247`).

## Additional adversarial findings

- **Medium:** `result_queue.empty()` is used as a readiness signal (`tce_validation_pilot_run.py:344-353`). `multiprocessing.Queue.empty()` is unreliable; a transient `True` while a result is in flight raises `RuntimeError: Retrieval worker produced no result` and converts a successful worker into a failed attempt. Reproduced in isolation.
- Broad `except` blocks around report demotion swallow the demotion failure (`except Exception: pass`), directly enabling the F3 PASS-Markdown residue.
- `finally` cleanup does not mask the original retrieval error; the original message is retained.
- No route to automatic scope expansion beyond KIC 1724961 was found: the manifest and plan are filtered to exactly one KIC and one TCE.
- Report paths are not part of the protected-data inventories.

## Tests inspected and executed

- Inspected all **40** tests in `tests/test_tce_validation_pilot_run.py`.
- Safely executed the focused offline module: `python -B -m unittest tests.test_tce_validation_pilot_run` → **Ran 40 tests, OK** (temp dirs and mocks only; no project data written).
- The full 107-test suite was **not** independently rerun.
- Coverage gaps: no wrapper/split-import process test, no double-failure report test, no failed-retrieval scope test, no retry-cache status test, and no multi-process concurrency test.

## Untested Windows and live behavior

- No live NASA/MAST retrieval or live FITS-to-cache provenance.
- No live PowerShell `Win32_Process` enumeration.
- No multi-process concurrent-run test.
- No live crash/power-loss test of the two-file report window.
- No canary, recovery runner, or model training executed.
- Hard-link behavior tested only on the local filesystem; the exclusive-copy fallback was not forced.

## Required remediation before re-audit

1. **F3:** guarantee no persisted PASS-claiming artifact without a durable authoritative JSON, including double-failure and archive-failure paths; compute PASS only after durable publication.
2. **F2:** unwrap `-Command`/nested shell payloads, match split imports, and unify the lock path for all root/cwd forms.
3. **F4:** derive processed scope from attempt state, not success only; hash all behavior-determining source modules.
4. **F8:** derive retry status from `result.source`.
5. Replace the queue `empty()` readiness check with a bounded `get()` that tolerates `queue.Empty`.
6. Re-run the full suite with added regression tests, then perform a new independent audit.

## Authorization status

This audit does **not** authorize execution. Step 6C.7 single-KIC canary execution requires separate explicit user approval, and the current NO-GO decision means remediation and re-audit are required first.

## Artifacts

Created:

- `outputs/metrics/tce_validation_pilot_step6c6_independent_audit.json` (authoritative)
- `outputs/metrics/tce_validation_pilot_step6c6_independent_audit.md` (derivative)

Inspected: `src/features/tce_validation_pilot_step6c.py`, `scripts/tce_validation_pilot_step6c_canary.py`, `src/features/tce_validation_pilot_run.py`, `src/data/lightcurve_loader.py`, `src/features/atomic_io.py`, `src/features/tce_validation_pilot.py`, `tests/test_tce_validation_pilot_run.py`, the Step 6C.5 readiness/static-audit JSON+MD, `tce_validation_pilot_step6b_plan.json`, `tce_validation_pilot_recovery_pre_hashes.json`, `data/processed/lightcurves_tce/tce_manifest.jsonl`, and both archived prior canary files.
