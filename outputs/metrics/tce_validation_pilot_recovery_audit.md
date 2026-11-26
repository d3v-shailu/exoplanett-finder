# TCE Validation Pilot Offline Recovery Audit

**Decision: INCONCLUSIVE**

This audit was read-only. No retrieval, network request, array regeneration, cache modification, deletion, rename, or quarantine was performed. The active Python processes were Headroom MCP servers, not the pilot runner.

## Reconciled counts

- Approved KICs: **120**
- Approved TCEs: **199**
- Generated NPZ files found: **127**
- Valid completed TCE arrays: **127**
- Incomplete arrays: **0**
- Unreadable arrays: **0**
- Missing or non-valid approved samples: **72**
- Duplicate sample IDs: **0**
- Duplicate output paths: **0**
- Valid cache files: **76**
- Invalid cache files: **0**
- Invalid backup files observed: **1**
- Retrieval-log failure lines observed: **0** (best-effort evidence, not a complete authoritative run ledger)

## Cache audit

- Approved pre-existing caches: 12; still valid: True
- Valid approved KIC caches currently present: 76
- Valid cache files outside approved selection: []
- Invalid cache details: `[]`
- Invalid backup details: `[{"path": "data\\raw\\lightcurves\\kic_7025526.npz.invalid", "size_bytes": 356215}]`

## Recovery safety

- **cache_validation_before_reuse:** `True`
- **cache_writes_atomic:** `False`
- **array_writes_atomic:** `False`
- **duplicate_processing_prevention:** `False`
- **subprocess_timeout_handling:** `True`
- **per_kic_failure_isolation:** `True`
- **final_report_after_partial_failure:** `False`
- **idempotent_resume:** `False`
- **successful_array_overwrite_risk:** `True`

- retrieve_lightcurve writes directly to the final cache path; no temporary-file replace protocol is used.
- np.savez_compressed writes directly to the final sample path; no atomic rename is used.
- The runner does not skip an existing valid output array before processing, so resumption can overwrite successful arrays.
- An exception outside the per-KIC/TCE handlers can prevent final report serialization, as observed after BadZipFile.
- The subprocess timeout bounds network retrieval attempts, but child cleanup and third-party cache artifacts remain external side effects.

## Per-sample status

| Sample ID | KIC | Split | Label | Expected path | Status |
|---|---:|---|---|---|---|
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10019708:1` | 10019708 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10019708__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10019708:2` | 10019708 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10019708__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10068919:1` | 10068919 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10068919__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10083134:1` | 10083134 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10083134__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10083134:2` | 10083134 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10083134__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10091110:1` | 10091110 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10091110__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10091110:2` | 10091110 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10091110__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10148521:1` | 10148521 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10148521__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10200627:1` | 10200627 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10200627__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10202759:1` | 10202759 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10202759__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10220150:1` | 10220150 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10220150__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10220150:2` | 10220150 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10220150__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10220150:3` | 10220150 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10220150__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10259301:1` | 10259301 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10259301__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10272389:1` | 10272389 | validation | AFP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__10272389__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10357965:1` | 10357965 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__10357965__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10357965:2` | 10357965 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__10357965__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10394802:1` | 10394802 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10394802__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10394802:2` | 10394802 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10394802__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10527135:1` | 10527135 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10527135__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10527135:2` | 10527135 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10527135__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10551707:1` | 10551707 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__10551707__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10552700:2` | 10552700 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10552700__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:1` | 10587105 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10587105__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:2` | 10587105 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10587105__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:3` | 10587105 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10587105__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:1` | 10619192 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10619192__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:2` | 10619192 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10619192__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:3` | 10619192 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10619192__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10652379:1` | 10652379 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10652379__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10652379:2` | 10652379 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10652379__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10663396:1` | 10663396 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10663396__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10666592:1` | 10666592 | validation | PC | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__10666592__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10666592:2` | 10666592 | validation | AFP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__10666592__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10724569:1` | 10724569 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10724569__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10727668:1` | 10727668 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10727668__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10727668:2` | 10727668 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10727668__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10788461:1` | 10788461 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10788461__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10788461:2` | 10788461 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10788461__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10788461:3` | 10788461 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10788461__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10803371:1` | 10803371 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10803371__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10803371:2` | 10803371 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10803371__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10843590:1` | 10843590 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10843590__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10843590:2` | 10843590 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10843590__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10867017:1` | 10867017 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10867017__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10867017:2` | 10867017 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__10867017__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11497958:1` | 11497958 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11497958__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11497958:2` | 11497958 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11497958__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11497958:3` | 11497958 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11497958__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11497958:4` | 11497958 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11497958__4.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11497958:5` | 11497958 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11497958__5.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11564013:1` | 11564013 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__11564013__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11566064:1` | 11566064 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11566064__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11566064:2` | 11566064 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11566064__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:1` | 1160891 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1160891__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:2` | 1160891 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1160891__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:3` | 1160891 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1160891__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:1` | 1162345 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1162345__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:2` | 1162345 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1162345__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:3` | 1162345 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1162345__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11706658:1` | 11706658 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11706658__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11706658:2` | 11706658 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11706658__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11706658:3` | 11706658 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11706658__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:11758544:1` | 11758544 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__11758544__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12058204:1` | 12058204 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__12058204__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12058204:2` | 12058204 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__12058204__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12072666:1` | 12072666 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__12072666__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12168993:1` | 12168993 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__12168993__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12406807:1` | 12406807 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__12406807__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12418795:1` | 12418795 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__12418795__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:12453581:1` | 12453581 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__12453581__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1` | 1724961 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__1724961__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:1` | 2305866 | test | PC | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2305866__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:2` | 2305866 | test | PC | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2305866__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:3` | 2305866 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2305866__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:4` | 2305866 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2305866__4.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2708885:1` | 2708885 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__2708885__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2852810:1` | 2852810 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__2852810__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:1` | 2853280 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2853280__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:2` | 2853280 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2853280__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:3` | 2853280 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__2853280__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2860114:1` | 2860114 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__2860114__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3114667:1` | 3114667 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3114667__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3345675:1` | 3345675 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3345675__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3547315:1` | 3547315 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__3547315__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3548044:1` | 3548044 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3548044__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3548044:2` | 3548044 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3548044__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3634051:1` | 3634051 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3634051__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3634051:2` | 3634051 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3634051__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3837702:1` | 3837702 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3837702__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3837702:2` | 3837702 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3837702__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3849155:1` | 3849155 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__3849155__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:3940372:1` | 3940372 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__3940372__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:4074294:1` | 4074294 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__4074294__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:4074294:2` | 4074294 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__4074294__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:4458984:1` | 4458984 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__4458984__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:4587528:1` | 4587528 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__4587528__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:4587528:2` | 4587528 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__4587528__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:4858610:1` | 4858610 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__4858610__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5023948:1` | 5023948 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5023948__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5038443:1` | 5038443 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5038443__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5106292:1` | 5106292 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__5106292__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:1` | 5219234 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:2` | 5219234 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:3` | 5219234 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:4` | 5219234 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__4.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5282345:1` | 5282345 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5282345__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5306383:1` | 5306383 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__5306383__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5306383:2` | 5306383 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__5306383__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5450428:2` | 5450428 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__5450428__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5471068:1` | 5471068 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5471068__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5471068:2` | 5471068 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5471068__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5551504:1` | 5551504 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__5551504__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5565261:1` | 5565261 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5565261__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5598595:1` | 5598595 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5598595__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5636648:1` | 5636648 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__5636648__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5653163:1` | 5653163 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5653163__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5774375:1` | 5774375 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__5774375__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5817566:1` | 5817566 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5817566__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5873209:1` | 5873209 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5873209__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5873209:2` | 5873209 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5873209__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5972334:1` | 5972334 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5972334__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5972334:2` | 5972334 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5972334__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5972334:3` | 5972334 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5972334__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5972334:4` | 5972334 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5972334__4.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5981039:1` | 5981039 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5981039__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5981039:2` | 5981039 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5981039__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5981039:3` | 5981039 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__5981039__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6220470:1` | 6220470 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6220470__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6220470:2` | 6220470 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6220470__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6266741:1` | 6266741 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6266741__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6266741:2` | 6266741 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6266741__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6388443:1` | 6388443 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__6388443__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6388443:3` | 6388443 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__6388443__3.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6466583:1` | 6466583 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__6466583__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6466583:2` | 6466583 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__6466583__2.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6522745:1` | 6522745 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6522745__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:1` | 6587002 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6587002__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:2` | 6587002 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6587002__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:3` | 6587002 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6587002__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6630943:1` | 6630943 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__6630943__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6867555:1` | 6867555 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6867555__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6937131:1` | 6937131 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6937131__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6937131:2` | 6937131 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__6937131__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7025526:1` | 7025526 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7025526__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7101828:1` | 7101828 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7101828__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7174351:1` | 7174351 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7174351__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:1` | 7177892 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:2` | 7177892 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:3` | 7177892 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:4` | 7177892 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__4.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:1` | 7296877 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:2` | 7296877 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:3` | 7296877 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:4` | 7296877 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__4.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7542813:1` | 7542813 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7542813__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:757450:1` | 757450 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__757450__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7672453:1` | 7672453 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7672453__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7672453:2` | 7672453 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7672453__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:1` | 7700880 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7700880__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:2` | 7700880 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7700880__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:3` | 7700880 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7700880__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7977198:4` | 7977198 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__7977198__4.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8099138:1` | 8099138 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8099138__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8192637:1` | 8192637 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8192637__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8192637:2` | 8192637 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8192637__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8332986:1` | 8332986 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8332986__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8518426:1` | 8518426 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8518426__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8518426:2` | 8518426 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8518426__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8589731:1` | 8589731 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8589731__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8616873:1` | 8616873 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8616873__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8618728:1` | 8618728 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8618728__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8631160:1` | 8631160 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8631160__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8652999:1` | 8652999 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8652999__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8757910:1` | 8757910 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8757910__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8766222:1` | 8766222 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8766222__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8842025:1` | 8842025 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8842025__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8842025:2` | 8842025 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8842025__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:892667:1` | 892667 | train | NTP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__892667__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:892772:1` | 892772 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__892772__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8953281:1` | 8953281 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__8953281__1.npz` | valid |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:1` | 9117390 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:2` | 9117390 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:3` | 9117390 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:4` | 9117390 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__4.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9222516:1` | 9222516 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__9222516__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9222516:2` | 9222516 | test | AFP | `data\processed\lightcurves_tce\validation_pilot\test\q1_q17_dr24_tce__q1_q17_dr24_tce__9222516__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9278553:1` | 9278553 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9278553__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9304561:1` | 9304561 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9304561__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9395222:1` | 9395222 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__9395222__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9395222:3` | 9395222 | validation | NTP | `data\processed\lightcurves_tce\validation_pilot\validation\q1_q17_dr24_tce__q1_q17_dr24_tce__9395222__3.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9517393:1` | 9517393 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9517393__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9517393:2` | 9517393 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9517393__2.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9535080:1` | 9535080 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9535080__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9640907:1` | 9640907 | train | AFP | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9640907__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9836959:1` | 9836959 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9836959__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9893318:1` | 9893318 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9893318__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9896558:1` | 9896558 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9896558__1.npz` | missing |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9896558:2` | 9896558 | train | PC | `data\processed\lightcurves_tce\validation_pilot\train\q1_q17_dr24_tce__q1_q17_dr24_tce__9896558__2.npz` | missing |

## Incomplete/unreadable output details


## Recommendation

DO NOT resume without an approved recovery-runner fix: preserve valid outputs, use atomic writes, skip validated outputs, quarantine only with explicit approval, and always serialize reports in a finally-safe path.

Do not begin recovery execution until separately approved.
