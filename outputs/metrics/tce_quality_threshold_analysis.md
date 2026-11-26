# TCE Quality and Coverage Threshold Analysis

**Final decision: INCONCLUSIVE**

## Scope

Evaluated 27 existing pilot TCE samples, including the two previously inconclusive samples. This was read-only analysis of existing caches and arrays; no downloads, regeneration, preprocessing changes, or rejection policy were applied.

## Previously inconclusive samples

| Sample | KIC | Valid obs | Baseline days | Quarters | Local populated bins | Near-transit obs | Out-of-transit obs | MAD noise | SNR proxy | Transit-center coverage | Interpretation |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:2` | 1162345 | 65264 | 1470.5 | 18 | 201 | 7821 | 57443 | 0.000234897 | 0.0071 | 1629/1768 (0.921) | Weak contrast proxy, not inadequate data. |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:3` | 1162345 | 65264 | 1470.5 | 18 | 201 | 7118 | 58146 | 0.000235759 | 0.0419 | 1630/1768 (0.922) | Weak contrast proxy, not inadequate data. |

## Candidate metrics and limitations

- **Valid observations:** finite cleaned timestamps/flux values; measures usable cadence volume, not independent information.
- **Time baseline:** last minus first cleaned timestamp; gaps can be hidden.
- **Quarter count:** available cache quarter metadata; does not guarantee complete quarters.
- **Local populated bins / empty fraction:** phase-folded support; bins are correlated and do not equal transit count.
- **Near-transit observations:** cleaned cadences within half a duration of predicted centers; depends on ephemeris and is not MES.
- **Out-of-transit observations:** cadences outside the preprocessing transit mask; supports baseline estimation.
- **MAD noise:** 1.4826-scaled MAD of flattened out-of-transit flux; robust proxy, not formal photometric uncertainty.
- **SNR proxy:** absolute local central-versus-outside median divided by MAD; diagnostic only, not formal MES or a rejection criterion.
- **Transit-center phase coverage:** fraction of predicted center epochs with at least one nearby cadence; sensitive to gaps and ephemeris error.

## Proposed provisional thresholds

| Criterion | Proposed threshold | Rationale |
|---|---:|---|
| Minimum valid observations | 40,000 | Below the pilot minimum (41,904) while requiring substantial usable cadence volume; validate on broader data. |
| Minimum time baseline | 1,000 days | Requires multi-season temporal support without exceeding the DR24 baseline (~1,239?1,470 days in this pilot). |
| Minimum local populated bins | 150 / 201 | Flags visibly sparse local phase support; pilot range is 113?201. |
| Minimum near-transit observations | 20 | Modest support near the supplied ephemeris; 17 is the only pilot failure. |
| Maximum local empty fraction | 25% | Limits phase-folding sparsity; not a continuity guarantee. |
| Noise diagnostic | MAD <= 0.006 | Flags unusually noisy flattened curves; the pilot maximum is ~0.00596, so this is not a detection threshold. |
| Transit-center coverage | >=50% diagnostic | All pilot samples meet this, so it is informative but not a discriminating hard gate here. |

These are **provisional diagnostics**, not an automatic rejection policy. A failed criterion must be categorized as data-quality concern or insufficient coverage; absence of a visible dip must not be treated as bad data.

## Individual criterion validation

| Criterion | Pass | Fail |
|---|---:|---:|
| minimum_valid_observations | 27 | 0 |
| minimum_time_baseline_days | 27 | 0 |
| minimum_local_populated_bins | 25 | 2 |
| minimum_near_transit_observations | 26 | 1 |
| maximum_local_empty_fraction | 25 | 2 |
| minimum_transit_phase_coverage_fraction | 27 | 0 |
| maximum_robust_noise_mad_scaled | 27 | 0 |

## Sensitivity analysis

| Variant | Combined pass | Combined fail |
|---|---:|---:|
| lenient | 27 | 0 |
| proposed | 25 | 2 |
| strict | 17 | 10 |

The corrected proposal yields 25/27 combined coverage/noise passes; the two flagged samples are sparse in local phase support or near-transit cadence support, while the previously inconclusive samples remain numerically well covered but lack a strong contrast proxy. Lenient and strict variants demonstrate sensitivity and are not catalogue retention estimates.

## Per-sample measurements

| Sample | Prior status | Valid obs | Baseline days | Quarters | Local bins | Near transit | Empty fraction | MAD | SNR proxy | Center coverage | Gate |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10019708:1` | PASS | 64793 | 1459.5 | 17 | 201 | 2895 | 0.000 | 0.000321618 | 28.9 | 414/446 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10019708:2` | PASS | 64793 | 1459.5 | 17 | 201 | 2015 | 0.000 | 0.000336665 | 0.609 | 151/166 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10091110:1` | PASS | 41904 | 1238.6 | 11 | 201 | 1514 | 0.000 | 0.00158348 | 12.1 | 209/294 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10091110:2` | PASS | 41904 | 1238.6 | 11 | 201 | 800 | 0.000 | 0.00161853 | 8.13 | 103/145 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10394802:1` | PASS | 63167 | 1421.2 | 16 | 123 | 17 | 0.388 | 0.00101288 | 0.086 | 2/3 | FLAG |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10394802:2` | PASS | 63167 | 1421.2 | 16 | 200 | 72 | 0.005 | 0.00101224 | 1.3 | 7/8 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:1` | PASS | 51502 | 1459.5 | 14 | 201 | 2559 | 0.000 | 0.000184349 | 1.39 | 536/737 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:2` | PASS | 51502 | 1459.5 | 14 | 201 | 583 | 0.000 | 0.000188941 | 1.36 | 87/114 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10587105:3` | PASS | 51502 | 1459.5 | 14 | 201 | 416 | 0.000 | 0.000189562 | 1.07 | 30/41 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:1` | PASS | 51733 | 1459.5 | 14 | 201 | 3277 | 0.000 | 0.00536245 | 3.4 | 726/982 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:2` | PASS | 51733 | 1459.5 | 14 | 113 | 21 | 0.438 | 0.00588275 | 1.03 | 3/3 | FLAG |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10619192:3` | PASS | 51733 | 1459.5 | 14 | 201 | 3067 | 0.000 | 0.00595975 | 0.0107 | 719/982 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10666592:1` | PASS | 65283 | 1470.5 | 18 | 201 | 4805 | 0.000 | 8.87224e-05 | 71.6 | 618/667 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:10666592:2` | PASS | 65283 | 1470.5 | 18 | 201 | 5529 | 0.000 | 9.87931e-05 | 0.572 | 614/667 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:1` | PASS | 65264 | 1470.5 | 18 | 171 | 9690 | 0.149 | 0.00152107 | 0.0682 | 1443/1563 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:2` | PASS | 65264 | 1470.5 | 18 | 171 | 9656 | 0.149 | 0.00150983 | 0.0344 | 1443/1563 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1160891:3` | PASS | 65264 | 1470.5 | 18 | 179 | 9186 | 0.109 | 0.00152277 | 0.0233 | 1441/1564 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:1` | PASS | 65264 | 1470.5 | 18 | 201 | 7699 | 0.000 | 0.000234982 | 0.088 | 1629/1768 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:2` | INCONCLUSIVE | 65264 | 1470.5 | 18 | 201 | 7821 | 0.000 | 0.000234897 | 0.0071 | 1629/1768 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1162345:3` | INCONCLUSIVE | 65264 | 1470.5 | 18 | 201 | 7118 | 0.000 | 0.000235759 | 0.0419 | 1630/1768 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:1` | PASS | 65264 | 1470.5 | 18 | 201 | 1198 | 0.000 | 0.000174179 | 0.493 | 59/61 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:2` | PASS | 65264 | 1470.5 | 18 | 201 | 346 | 0.000 | 0.000174176 | 1.43 | 13/13 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:3` | PASS | 65264 | 1470.5 | 18 | 201 | 3560 | 0.000 | 0.000170991 | 0.7 | 1059/1148 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2305866:4` | PASS | 65264 | 1470.5 | 18 | 201 | 3447 | 0.000 | 0.000176824 | 0.181 | 1048/1148 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:757450:1` | PASS | 64795 | 1459.5 | 17 | 201 | 636 | 0.000 | 0.00154682 | 9.3 | 154/164 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:892667:1` | PASS | 64795 | 1459.5 | 17 | 183 | 8971 | 0.090 | 0.000228622 | 1.35 | 600/645 | PASS |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:892772:1` | PASS | 54967 | 1238.6 | 14 | 201 | 1538 | 0.000 | 0.000508395 | 0.401 | 226/244 | PASS |

## Limitations and recommendation

- The pilot contains only 27 selected samples, so thresholds must be validated on a broader, representative set before full-catalogue use.
- A sample without a visible dip is not automatically bad data; it may be a non-transiting candidate, noisy observation, or incorrect/uncertain ephemeris.
- The SNR proxy is intentionally diagnostic only and must not be interpreted as Kepler MES.
- Coverage and noise gates should be reported first and reviewed before any exclusion policy is implemented.
- **Recommendation:** run a larger stratified validation pilot, compare diagnostics against known PC/AFP/NTP labels without using labels as features, and calibrate retention and failure categories before full processing.
