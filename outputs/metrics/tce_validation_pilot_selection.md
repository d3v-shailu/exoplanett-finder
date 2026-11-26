# TCE Validation Pilot Selection Proposal

**Status: awaiting approval; no network retrieval performed.**

- Unique KICs selected: **120**
- Associated TCEs: **199**
- Existing cache hits: **12**
- Expected new downloads: **108**
- Random seed: **42**
- Existing split assignments are preserved; no new split was generated.
- Selection is unique by KIC and no KIC can be selected in multiple strata.
- Period and duration are KIC-level medians across all TCE rows; quantile boundaries use all eligible manifest KICs.

## KIC distributions

| Dimension | Distribution |
|---|---|
| split | `{"test": 12, "train": 96, "validation": 12}` |
| multiplicity | `{"multi": 53, "single": 67}` |
| period_bucket | `{"long": 40, "medium": 40, "short": 40}` |
| duration_bucket | `{"long": 40, "medium": 40, "short": 40}` |
| original_conflict | `{"conflict": 7, "no_conflict": 113}` |
| binary_conflict | `{"conflict": 7, "no_conflict": 113}` |
| cache | `{"hit": 12, "miss": 108}` |
| original_label | `{"AFP": 66, "NTP": 28, "PC": 34}` |

## Complete eligible-population counts and proportional targets

Quantile boundaries and target proportions are computed from all 9865 eligible KIC profiles, not only selected KICs.

- **split:** population `{"test": 987, "train": 7892, "validation": 986}`; target `{"test": 12.006082108464268, "train": 96.0, "validation": 11.993917891535732}`
- **multiplicity:** population `{"multi": 4360, "single": 5505}`; target `{"multi": 53.035985808413585, "single": 66.96401419158641}`
- **period_bucket:** population `{"long": 3288, "medium": 3288, "short": 3289}`; target `{"long": 39.99594526102382, "medium": 39.99594526102382, "short": 40.00810947795236}`
- **duration_bucket:** population `{"long": 3288, "medium": 3288, "short": 3289}`; target `{"long": 39.99594526102382, "medium": 39.99594526102382, "short": 40.00810947795236}`
- **original_conflict:** population `{"conflict": 396, "no_conflict": 9469}`; target `{"conflict": 4.817029903699949, "no_conflict": 115.18297009630005}`
- **binary_conflict:** population `{"conflict": 76, "no_conflict": 9789}`; target `{"conflict": 0.9244804865686771, "no_conflict": 119.07551951343132}`
- **cache:** population `{"hit": 12, "miss": 9853}`; target `{"hit": 0.14597060314242272, "miss": 119.85402939685758}`

## TCE original-label distribution

`{"AFP": 95, "NTP": 46, "PC": 58}`

KIC label membership counts are overlapping by design: a KIC is counted once for each distinct original label represented by its TCEs. They do not have to sum to 120. TCE label counts count every selected TCE row.

## Cache audit

- Valid cache KICs selected: **12**
- Invalid or unreadable cache files: **0**
- Cache hits by split: `{"test": 1, "train": 10, "validation": 1}`
- Cache misses by split: `{"test": 11, "train": 86, "validation": 11}`

## Strata limitations

- Cache hits contain only twelve KICs in the current cache directory; all twelve are selected, but cache-hit results are not representative of the catalogue.
- The pilot is capped at 120 KICs, so rare combinations of labels, conflicts, periods, durations, and splits may remain small.

## Retrieval gate

This is a selection proposal only. Retrieval and phase folding must not begin until explicitly approved.
