# TCE Light-Curve Pilot Scientific Quality Audit

**Overall assessment:** INCONCLUSIVE

## Scope and method

Audited 27 successful pilot TCE outputs from the existing manifest and raw cache files. No downloads, regeneration, or source-data writes were performed. Each output was recomputed in memory using the existing preprocessing and phase-folding functions and compared element-for-element (including NaN equality).

## Results

- Status counts: PASS 25, FAIL 0, INCONCLUSIVE 2
- Expected samples present: True (27/27)
- Recomputed output mismatches: 0
- Shared cache reference per KIC: True
- Global view: 2,001 bins; local view: 201 bins
- Empty bins: NaN flux with count zero, matching implementation.
- Ephemeris: period in days, epoch in BKJD, duration in hours converted to days for local windows.

## Sample evidence

| Sample | KIC | Status | Raw obs | Quarters | Global empty | Local empty | Central-minus-outside | Findings |
|---|---:|---|---:|---:|---:|---:|---:|---|
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10019708:1` | 10019708 | PASS | 65031 | 17 | 0 | 0 | -0.0093 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10019708:2` | 10019708 | PASS | 65031 | 17 | 0 | 0 | -0.000205 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10091110:1` | 10091110 | PASS | 42035 | 11 | 0 | 0 | -0.0192 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10091110:2` | 10091110 | PASS | 42035 | 11 | 0 | 0 | -0.0132 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10394802:1` | 10394802 | PASS | 63405 | 16 | 0 | 78 | 8.71e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10394802:2` | 10394802 | PASS | 63405 | 16 | 0 | 1 | -0.00132 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:1` | 10587105 | PASS | 51722 | 14 | 0 | 0 | -0.000255 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:2` | 10587105 | PASS | 51722 | 14 | 0 | 0 | -0.000257 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:3` | 10587105 | PASS | 51722 | 14 | 0 | 0 | -0.000203 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:1` | 10619192 | PASS | 51876 | 14 | 0 | 0 | -0.0183 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:2` | 10619192 | PASS | 51876 | 14 | 4 | 88 | -0.00605 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:3` | 10619192 | PASS | 51876 | 14 | 0 | 0 | -6.36e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10666592:1` | 10666592 | PASS | 65504 | 18 | 0 | 0 | -0.00635 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10666592:2` | 10666592 | PASS | 65504 | 18 | 0 | 0 | -5.65e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:1` | 1160891 | PASS | 65504 | 18 | 0 | 30 | -0.000104 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:2` | 1160891 | PASS | 65504 | 18 | 0 | 30 | 5.2e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:3` | 1160891 | PASS | 65504 | 18 | 0 | 22 | -3.54e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:1` | 1162345 | PASS | 65504 | 18 | 0 | 0 | -2.07e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:2` | 1162345 | INCONCLUSIVE | 65504 | 18 | 0 | 0 | -1.67e-06 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:3` | 1162345 | INCONCLUSIVE | 65504 | 18 | 0 | 0 | -9.88e-06 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:1` | 2305866 | PASS | 65504 | 18 | 0 | 0 | -8.59e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:2` | 2305866 | PASS | 65504 | 18 | 0 | 0 | -0.000249 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:3` | 2305866 | PASS | 65504 | 18 | 0 | 0 | -0.00012 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:4` | 2305866 | PASS | 65504 | 18 | 0 | 0 | -3.2e-05 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:757450:1` | 757450 | PASS | 65031 | 17 | 0 | 0 | -0.0144 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:892667:1` | 892667 | PASS | 65031 | 17 | 0 | 18 | -0.000309 | none |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:892772:1` | 892772 | PASS | 55190 | 14 | 0 | 0 | -0.000204 | none |

## Interpretation and limitations

The saved arrays are numerically finite wherever bins are populated, preserve the documented empty-bin convention, and reproduce exactly from the cached source curves. The central-minus-outside local statistic is only a signal-preservation heuristic; it is not a planet detection test. Samples marked INCONCLUSIVE lack sufficient evidence for a reliable transit-preservation conclusion, even when numerical and provenance checks pass.

## Recommendation

Proceed only after reviewing the INCONCLUSIVE cases and deciding whether coverage/noise thresholds are required before full-catalogue TCE processing.
