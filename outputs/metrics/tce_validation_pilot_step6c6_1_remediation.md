# Step 6C.6.1 — Remediation of Independent Audit Findings

- **Decision:** **GO for a fresh independent audit only**
- **Canary executed:** **No**
- **Recovery executed:** **No**
- **Network retrieval / NASA / MAST access:** **No**
- **Model training:** **No**
- **Step 6C.7 authorized:** **No**
- **Generated (UTC):** 2026-11-13T04:27:17.092287+00:00
- **Authoritative report:** `outputs/metrics/tce_validation_pilot_step6c6_1_remediation.json`

This report remediates the defects identified by the Step 6C.6 independent audit
(F2, F3, F4, F8, and the worker-result queue race). It does not execute the
canary, retrieve data, recover any KIC/TCE, or train a model.

---

## 1. F2 — Process detection and canonical lock identity

**Status: Fixed**

The reproduced gaps were:

- PowerShell-wrapped commands such as
  `powershell -Command "python -m src.features.tce_validation_pilot_run"` were
  not detected.
- Split inline imports such as
  `from src.features import tce_validation_pilot_run` were not detected.
- Quoted and escaped Windows tokens were not normalized consistently.
- Detection relied on exclusive substring matching.
- Lock paths could differ for non-default roots and working directories.
- Inaccessible sensitive process information did not always fail closed.

The fix adds canonical project identity helpers in `src/features/atomic_io.py`
(`project_root()`, `canonical_path()`, `canonical_lock_path()`). Both the runner
and the canary derive the recovery lock from the same canonical root, so the
lock path no longer depends on the caller's working directory.

Process matching in `src/features/tce_validation_pilot_step6c.py` now:

- normalizes quotes and Windows escapes;
- tokenizes command lines and unwraps nested shell wrappers;
- detects `-Command`, `/c`, `-c`, and `-EncodedCommand`;
- matches split `from ... import ...` forms, direct imports,
  `runpy.run_module(...)`, module names, and recovery script names;
- avoids exclusive substring matching by checking exact normalized identities;
- fails closed for unparseable sensitive process command lines and empty
  process enumeration.

The canary rechecks the process gate before every retrieval attempt, before
array publication, and immediately before report publication.

**Tests:** `test_powershell_wrapped_recovery_is_detected`,
`test_split_inline_import_is_detected`,
`test_unparseable_sensitive_command_fails_closed`,
`test_canonical_lock_path_is_cwd_independent`,
`test_quoted_and_direct_path_process_matching`,
`test_process_identity_avoids_substring_false_positives`,
`test_process_enumeration_failure_is_not_silent`,
`test_pre_attempt_gate_runs_before_every_retry_and_can_abort`,
`test_recovery_lock_is_exclusive`.

**Probe:** 11 expected-true and 7 expected-false process cases passed
(`PROBE_OK`).

**Remaining limitation:** arbitrary runtime obfuscation (for example
`eval`/`getattr`-constructed module names) is not exhaustively detectable.

---

## 2. F3 — Report publication and stale PASS prevention

**Status: Fixed**

Publication now uses an explicit commit protocol:

1. provisional Markdown (`PENDING`, not PASS);
2. provisional JSON (`PENDING`, `report_complete: false`);
3. verification that the provisional artifacts are visibly incomplete;
4. authoritative JSON;
5. commit marker containing the SHA-256 of the authoritative JSON;
6. final Markdown derivative;
7. publication status sidecar with final per-artifact statuses.

A PASS is authoritative only when the JSON is complete, its publication state
is `committed`, and its SHA-256 matches the commit marker. The Markdown is
explicitly a derivative and never authorizes PASS.

The two files are **not** claimed to be atomically published as a pair. If the
final Markdown write fails, the provisional PENDING Markdown remains and the
sidecar records `markdown_final: failed`; the authoritative JSON and commit
marker remain valid.

Commit invalidation failure overwrites the prior JSON with an `INVALID` marker,
so a surviving marker hash can no longer match. Archive failure removes the
prior commit marker and writes `INVALID` reports before returning FAIL.

### Failure injection results

| Stage | Observed result | Passed |
|---|---|---|
| Provisional Markdown write | No committed PASS; INVALID JSON/Markdown; no marker | Yes |
| Provisional JSON write | No committed PASS; INVALID JSON/Markdown; no marker | Yes |
| Provisional verification | No committed PASS; INVALID JSON/Markdown; no marker | Yes |
| Authoritative JSON write | No committed PASS; INVALID JSON/Markdown; no marker | Yes |
| Authoritative verification | No committed PASS; INVALID JSON/Markdown; no marker | Yes |
| Commit marker write | No committed PASS; INVALID JSON/Markdown; no marker | Yes |
| Final Markdown write | Committed JSON valid; provisional Markdown stays PENDING; sidecar records failure | Yes |
| Status sidecar write | Committed JSON valid; final Markdown PASS; sidecar failure recorded | Yes |
| Repeated write failure during demotion | No PASS Markdown; no committed PASS JSON | Yes |
| Commit invalidation failure | Stale PASS overwritten with INVALID; marker hash no longer matches | Yes |
| Archive failure | Prior marker removed; stale PASS overwritten with INVALID; Markdown not PASS | Yes |
| Pre-existing PASS JSON without marker | Not considered committed | Yes |

**Tests:** `test_failure_at_each_publication_stage_never_commits_pass`,
`test_verification_failure_never_commits_pass`,
`test_double_report_write_failure_never_leaves_pass_markdown`,
`test_preexisting_pass_json_cannot_validate_without_commit_marker`,
`test_commit_invalidation_failure_cannot_leave_stale_pass_valid`,
`test_archive_failure_invalidates_stale_pass_report`,
`test_commit_marker_is_required_and_matches_json`,
`test_successful_report_publication_records_actual_statuses`,
`test_report_write_failure_never_leaves_a_pass_json`.

---

## 3. F4 — Audit evidence and scope provenance

**Status: Fixed**

- Failed retrieval retains the actual attempted KIC/TCE scope through
  `_derive_scope()`.
- The audit distinguishes planned, attempted, completed, failed, and published
  KIC/TCE scope.
- Attempt provenance is preserved even when retrieval raises.
- All behavior-determining modules are hashed, not only the canary script:
  `atomic_io`, `lightcurve_loader`, `tce_validation_pilot`,
  `tce_validation_pilot_run`, `tce_validation_pilot_step6c`,
  `preprocessing.lightcurve`, `preprocessing.phase_fold`, the canary script,
  and the focused test file.
- Hardcoded `report_serialized` and `report_complete` inputs were removed from
  `canary_passes()`.
- Statuses are derived from observed retrieval, array validation, integrity
  checks, and publication results.
- The audit records exact input hashes, retrieval configuration, lock path,
  process-gate stages, archive status, and scope.

**Tests:** `test_failed_retrieval_records_attempted_scope`,
`test_source_hash_changes_when_module_changes`,
`test_derived_scope_uses_actual_artifacts`,
`test_invalid_canary_output_and_post_publish_failure_cannot_pass`,
`test_array_publication_failure_cannot_pass`.

---

## 4. F8 — Retrieval and publication provenance

**Status: Fixed**

A successful retry that reuses an already validated cache is now labeled
`cache_reuse`, never `download_success`. Because the cache loader always
reports `source="cache"`, the worker's observed source is preserved when a
freshly published cache is loaded, so a fresh download is not mislabeled as
cache reuse. The provenance model distinguishes:

- actual network download success;
- validated existing-cache reuse;
- FITS validation success/failure;
- project-cache publication success/failure;
- array publication success/failure;
- failed attempt;
- skipped / not applicable / not completed.

Per-attempt provenance is kept separate from the final TCE outcome. The worker
payload records `cache_preexisting`, `cache_publication`, `fits_validation`, and
`source`, while the final report records the successful retrieval status.

**Tests:** `test_retry_cache_reuse_is_not_labeled_download_success`,
`test_first_attempt_download_then_failure_second_cache_reuse`,
`test_cache_publication_failure_preserves_fits_success_and_status`,
`test_worker_payload_distinguishes_fits_and_cache_publication`,
`test_cache_validation_failure_preserves_fits_success`,
`test_provenance_states_distinguish_success_failure_skip_and_unknown`,
`test_run_canary_end_to_end_cache_hit_with_mocks`.

---

## 5. Worker-result queue race

**Status: Fixed**

`result_queue.empty()` has been removed. The runner now uses a
`multiprocessing.Pipe` result channel and retains a bounded
`Queue.get(timeout=5)` fallback for test doubles and contexts without `Pipe`.

Worker states distinguish:

- `success`;
- `exception`;
- `timeout`;
- `missing`;
- `not_started`.

A successful worker is no longer converted into a failed attempt because queue
state was sampled too early. Child-process termination, join, channel closure,
and attempt-directory cleanup remain in a `finally` block. A 50-iteration
regression test repeatedly reproduces the scheduling race.

**Tests:** `test_queue_empty_race_does_not_fail_successful_worker`,
`test_pipe_result_channel_reports_success_and_missing_result`,
`test_timeout_reaps_child_and_cleans_attempt_directory`.

---

## 6. Source files changed

| File | Size | SHA-256 |
|---|---:|---|
| `src/features/atomic_io.py` | 5,866 | `9d1a5a294c1d6bafedf8929592ae775a191827ae3de42118650ebcbe63cae42d` |
| `src/features/tce_validation_pilot_step6c.py` | 26,845 | `c45e6d4b612c42ae0614bfdbf1ddc1952fc5d570f1fee26e8bfd4491794e7b42` |
| `src/features/tce_validation_pilot_run.py` | 44,301 | `d19778eb20b0dba00693fbd3ffa523c5268bc8ef0f2450a93137abb15566ff93` |
| `scripts/tce_validation_pilot_step6c_canary.py` | 41,560 | `d95ce132e66ccf7c861b40c4648ef31f09c083c5fd97997441851d954c9c4252` |
| `tests/test_tce_validation_pilot_run.py` | 90,423 | `2f611a6e5ec72dde0d4af833331854e98363920d05777595871ef1477c179865` |

---

## 7. Tests executed

- **Focused:** `python -B -m unittest tests.test_tce_validation_pilot_run`
  → **59 tests; OK**
- **Full suite:** `python -B -m unittest discover -s tests -p "test_*.py"`
  → **126 tests; OK**
- **Syntax:** `python -B -m py_compile` on all changed modules and the test file
  → **SYNTAX_OK**
- **F2/F8 probe:** 11 expected-true and 7 expected-false process cases plus
  provenance mapping → **PROBE_OK**
- **Baseline/archive/prior-report/process probe** → **BASELINE_OK**

All tests used isolated temporary directories. No test wrote to the real pilot
arrays, raw caches, invalid backup, archived canary evidence, or Step 6C.5
reports.

---

## 8. Baseline integrity (read-only)

- Baseline file:
  `outputs/metrics/tce_validation_pilot_recovery_pre_hashes.json`
  (`f09dac151e0b3d6b056b150abf2fad4740a82574b2938a471f638e1f44e21edb`)
- Arrays: **127**
- Raw caches: **76**
- Invalid backups: **1**
- `all_checks_pass`: **true**
- Modified/deleted/unexpected arrays: **none**
- Modified/deleted/unexpected caches: **none**
- Invalid backup match: **true**
- Target array:
  `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__1724961__1.npz`
  — **absent**
- Target cache: `data/raw/lightcurves/kic_1724961.npz` — **absent**

---

## 9. Archive and prior-report integrity

| Artifact | SHA-256 | Unchanged |
|---|---|---|
| Archive JSON | `c613aa1be2ee3024911f4477e35911498f83d3f49aa29b3a4896f870005ff64d` | Yes |
| Archive Markdown | `104a0683d156c532aa6f1e431eca10a2b208c57c756b5d70608ee12a37312970` | Yes |
| Step 6C.5 readiness JSON | `46a698c184e293a9518ea810ff052b9a355147603bd52ccc680db8a5e72ba256` | Yes |
| Step 6C.5 readiness MD | `92b803080d8f41fedbac852afeb19e8d148df83001f4f1ddcfad749e8c964dd7` | Yes |
| Step 6C.5 static audit JSON | `6eb196bcaea67d571f2d9a62705f595b77c73b5808d9dbd9f80fef072985f27c` | Yes |
| Step 6C.5 static audit MD | `63c00e2a3f1f182b706bccf6c2ec0d7bcc67e15301d7db0d05d82ef849add222` | Yes |

No previous audit artifact was overwritten. Only the new Step 6C.6.1
remediation JSON and Markdown were created.

---

## 10. Process gate and exact scope

- Active recovery processes: **none**
- Enumeration: PowerShell `Get-CimInstance Win32_Process`, JSON-lines parsing
- Empty enumeration fails closed: **yes**
- Inaccessible sensitive process info fails closed: **yes**
- Rechecks before every retry: **yes**
- Recheck before array publication: **yes**
- Recheck before report publication: **yes**
- Target KIC: **1724961**
- Target TCE: `q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1`
- Execution scope: **none; no canary or recovery was executed**
- Other KICs processed: **no**
- Remaining 71 TCEs started: **no**
- Scope expanded beyond KIC 1724961: **no**

---

## 11. Remaining limitations

1. The JSON and Markdown reports are separate artifacts. PASS authority is the
   complete authoritative JSON plus its matching commit marker; the Markdown is
   a derivative and is never the authority.
2. A final-Markdown write failure leaves a provisional PENDING Markdown and
   records `markdown_final: failed` in the sidecar while the authoritative JSON
   remains valid.
3. Process matching covers the reproduced wrappers, split imports, quoted
   paths, and encoded commands; arbitrary runtime obfuscation is not
   exhaustively detectable.
4. The worker result channel uses a Pipe and a bounded 5-second post-join
   poll/queue fallback. A child that exits without a payload is a missing
   result; a child that hangs is terminated at the configured timeout.
5. Baseline integrity is hash-based against the Step 5E pre-recovery inventory;
   it does not re-validate the scientific content of every historical array.
6. No canary, recovery, network retrieval, or model training was performed, so
   no runtime canary outcome is claimed by this report.

---

## 12. Explicit confirmation

- No canary was executed.
- No KIC/TCE was recovered.
- No NASA/MAST or network retrieval was performed.
- No model training was performed.
- No existing pilot array, raw cache, invalid backup, or archived canary
  evidence was modified.
- No Step 6C.5 readiness or audit report was modified.
- No target array or target cache was created.
- The approved scope was not expanded beyond KIC 1724961.

**Decision: GO for a fresh independent audit only.** This report does not
authorize Step 6C.7, the canary, recovery, network retrieval, or model training.
Stop and wait for a new independent audit and separate explicit user approval.
