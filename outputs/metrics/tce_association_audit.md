# TCE Association Audit

## Recommendation: NOT READY FOR FULL DATASET GENERATION

Read-only audit. No datasets, code, caches, models, or splits were modified. Validation/test stars were inspected only for split accounting and were not combined with training samples.

## Split counts

| Split | TCE rows | Unique KICs | Exactly 1 | Exactly 2 | 3+ | Max TCEs/KIC | PC rows | Non-PC rows |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| train | 12,572 | 7,892 | 4,433 | 2,507 | 952 | 8 | 2,907 | 9,665 |
| validation | 1,578 | 986 | 534 | 343 | 109 | 6 | 336 | 1,242 |
| test | 1,587 | 987 | 538 | 336 | 113 | 5 | 357 | 1,230 |

## Training expansion
- Unique training stars: 7,892.
- Valid training TCE rows: 12,572.
- Additional samples if every valid TCE is retained: 4,680.
- TCE-to-star expansion factor: 1.593x.
- Maximum training TCE count for one KIC: 8.

## Conflicts and parameter variation
- Training KICs with conflicting labels: 58.
- Validation KICs with conflicting labels: 8.
- Test KICs with conflicting labels: 10.
- Training KICs with different periods: 3232.
- Training KICs with different durations: 3444.
- Training KICs with different epochs: 3457.
Conflicting-label IDs and representative TCE records are preserved in the JSON report; none are silently discarded.

## Cache and association findings
- Cached raw light curves: 5 files for 5 KICs.
- Cache identity: one `kic_<kepid>.npz` containing stitched `time_bkjd` and `flux` arrays.
- A single raw curve can safely support multiple TCE folds because folding is deterministic for each TCE parameter set.
- Current processed output is also one `kic_<kepid>.npz` per KIC, so multiple TCE outputs would collide without a new composite sample identity.

## Implications
- One sample per star prevents correlated duplicate samples but requires a scientifically justified selection or aggregation rule; the current first-row rule silently loses alternate hypotheses.
- One sample per TCE retains all valid hypotheses and avoids silent loss, but all samples from a KIC must remain in one split and training should account for per-star correlation/imbalance.

## Recommendation
- Use one sample per valid TCE with a stable TCE-level identity and explicit metadata.
- Group by `kepid` for splitting and evaluation; never distribute one star's TCEs across splits.
- Preserve conflicting-label TCEs for review; do not collapse them silently.
- If choosing one sample per star instead, define a ranking/aggregation rule and report every excluded TCE.

Detailed per-KIC examples and complete ID lists are in `tce_association_audit.json`.
