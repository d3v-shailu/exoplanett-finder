# Conflicting TCE Label Investigation

## Recommendation: REQUIRE FURTHER SCIENTIFIC REVIEW

Read-only investigation of the 58 KICs with conflicting binary labels (PC=1 versus AFP/NTP=0). No code, labels, datasets, splits, caches, models, or predictions were modified.

## Catalogue facts

- Raw comment: `av_training_set` = **Autovetter Training Set Label**.
- Available TCE provenance fields include `rowid`, `kepid`, `tce_plnt_num`, `tce_delivname`, and delivery metadata.
- Local comments do not explain why one KIC can have conflicting TCE labels; external documentation and scientific review are required.
- No AutoVetter prediction fields were used as features.

## Duplicate and category summary

- Binary-conflicting KICs: 58.
- TCE rows in those KICs: 149.
- Exact duplicate scientific signatures: 0 groups.
- Exact duplicate catalogue signatures in the 58-KIC subset: 0 groups; across the raw catalogue: 0 groups.
- KICs mixing more than one original category anywhere in training: 323.
- Retain PC, AFP, and NTP separately before any binary mapping.

## Per-KIC findings

| KIC | TCE rows | Original labels | Distinct period/epoch/duration? | Exact scientific duplicate? |
|---:|---:|---|---|---|
| 10019708 | 2 | AFP, PC | yes | no |
| 10091110 | 2 | AFP, PC | yes | no |
| 10394802 | 2 | NTP, PC | yes | no |
| 10587105 | 3 | AFP, PC | yes | no |
| 10619192 | 3 | AFP, NTP, PC | yes | no |
| 10743597 | 3 | AFP, PC | yes | no |
| 11013201 | 3 | NTP, PC | yes | no |
| 11069176 | 2 | AFP, PC | yes | no |
| 11290515 | 2 | NTP, PC | yes | no |
| 11968463 | 6 | AFP, PC | yes | no |
| 12885212 | 2 | AFP, PC | yes | no |
| 2019477 | 3 | NTP, PC | yes | no |
| 2446113 | 2 | AFP, PC | yes | no |
| 2692377 | 3 | AFP, PC | yes | no |
| 3632418 | 2 | NTP, PC | yes | no |
| 3839488 | 2 | NTP, PC | yes | no |
| 4253860 | 3 | AFP, PC | yes | no |
| 4275721 | 2 | AFP, PC | yes | no |
| 4349442 | 3 | AFP, PC | yes | no |
| 4472818 | 2 | AFP, PC | yes | no |
| 4570949 | 4 | AFP, PC | yes | no |
| 4945764 | 3 | AFP, PC | yes | no |
| 5020319 | 2 | NTP, PC | yes | no |
| 5202905 | 4 | NTP, PC | yes | no |
| 5308663 | 2 | AFP, PC | yes | no |
| 5385410 | 3 | AFP, PC | yes | no |
| 5443837 | 2 | NTP, PC | yes | no |
| 5642620 | 3 | AFP, PC | yes | no |
| 5780885 | 2 | AFP, PC | yes | no |
| 5952366 | 2 | AFP, PC | yes | no |
| 6263593 | 2 | NTP, PC | yes | no |
| 6525946 | 4 | AFP, PC | yes | no |
| 6587796 | 2 | NTP, PC | yes | no |
| 6929841 | 2 | NTP, PC | yes | no |
| 7032421 | 2 | NTP, PC | yes | no |
| 7115785 | 3 | NTP, PC | yes | no |
| 7215678 | 3 | AFP, PC | yes | no |
| 7287683 | 3 | AFP, PC | yes | no |
| 7303287 | 3 | NTP, PC | yes | no |
| 7447200 | 3 | NTP, PC | yes | no |
| 7877496 | 2 | AFP, PC | yes | no |
| 8056665 | 3 | NTP, PC | yes | no |
| 8259713 | 3 | AFP, PC | yes | no |
| 8266276 | 2 | AFP, PC | yes | no |
| 8331612 | 2 | AFP, PC | yes | no |
| 8379705 | 2 | NTP, PC | yes | no |
| 8552719 | 3 | AFP, PC | yes | no |
| 8780959 | 4 | AFP, PC | yes | no |
| 8804455 | 2 | AFP, PC | yes | no |
| 8894646 | 2 | AFP, PC | yes | no |
| 9008220 | 2 | NTP, PC | yes | no |
| 9111849 | 3 | AFP, PC | yes | no |
| 9244508 | 2 | NTP, PC | yes | no |
| 9334893 | 2 | AFP, PC | yes | no |
| 9533489 | 3 | AFP, PC | yes | no |
| 9718066 | 2 | AFP, PC | yes | no |
| 9959492 | 2 | AFP, PC | yes | no |
| 9973109 | 2 | AFP, PC | yes | no |

Complete TCE-level records for every KIC - including original label, binary label, period, BKJD epoch, duration, depth, and raw catalogue matches are in `conflicting_tce_label_investigation.json`.

## Final recommendation

- **Retain** all conflicting TCE rows with provenance.
- **Do not silently exclude or resolve** any conflict from the local export.
- Generate one phase-folded sample per valid TCE using a stable TCE identity, while grouping all samples from a KIC together for splitting/evaluation.
- Require external scientific review before assigning a single star-level label or collapsing PC/AFP/NTP categories.
