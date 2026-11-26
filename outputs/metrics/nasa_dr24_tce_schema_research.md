# NASA Kepler Q1-Q17 DR24 TCE Schema Research

## Scope and evidence

Read-only investigation. No code, datasets, labels, splits, caches, or models were modified.

Official references:
- [NASA Exoplanet Archive Kepler TCE Data Resources](https://exoplanetarchive.ipac.caltech.edu/docs/Kepler_TCE_docs.html) - Defines TCE context, interactive tables, DV products, and Autovetter documentation links.
- [NASA Exoplanet Archive Kepler TCE Data Column Definitions](https://exoplanetarchive.ipac.caltech.edu/docs/API_tce_columns.html) - Official column definitions and TCE/Autovetter field descriptions.
- [Kepler Project KSCI-19091-001, Autovetter Planet Candidate Catalog for Q1-Q17 DR24](https://exoplanetarchive.ipac.caltech.edu/docs/KSCI-19091-001.pdf) - Autovetter methodology, training-set construction, and PC/AFP/NTP class descriptions.
- [NASA Exoplanet Archive Q1-Q17 DR24 TCE table](https://exoplanetarchive.ipac.caltech.edu/cgi-bin/TblView/nph-tblView?app=ExoTbls&config=q1_q17_dr24_tce) - Catalogue table and displayed Row ID/KepID/Planet Number/TCE fields.
- [IPAC DOI record for KSCI-19091](https://www.ipac.caltech.edu/doi/exoplanet-archive/10.26133/NEA23) - Permanent publication/DOI landing page for the Autovetter document.

## Documented facts

- A TCE is a sequence of transit-like features in a target light curve that resembles a transiting planet sufficiently to receive further analysis.
- NASA documentation explicitly supports multiple TCEs per KIC: DV produces a multi-page report per KIC with one-page summaries for each TCE.
- `av_training_set` is a TCE training label with values PC, AFP, or NTP when the TCE is in the training set.
- KSCI-19091 describes PC, AFP, and NTP as three Autovetter classes. Training labels are treated as ground truth for the classifier training process, not as universal physical confirmation.
- The local export identifies `tce_plnt_num` as Planet Number, `tce_delivname` as Delivery Name, and includes `rowid`, DV links, and update metadata.

## Field assessment

| Field | Evidence-based meaning | Stability conclusion |
|---|---|---|
| `rowid` | Catalogue row identifier | Unique in this snapshot; cross-version stability is not documented. Retain as provenance, not sole identity. |
| `kepid` | Kepler target/star identifier | Stable grouping key for leakage control; not enough to identify a TCE. |
| `tce_plnt_num` | TCE/planet ordinal in target/delivery context | Distinguishes rows in this snapshot; cross-delivery immutability is not guaranteed. |
| `tce_delivname` | Delivery/table context | Required to qualify a snapshot identity. |
| `av_training_set` | Autovetter training label PC/AFP/NTP | TCE-level curated training category; preserve original value. |

## Local snapshot checks

- Raw catalogue rows: 20,367.
- Raw unique KICs: 12,669.
- Raw `rowid` values are unique in this file: True.
- Exact duplicates under the full TCE catalogue signature: 0 groups.
- These are snapshot facts only and do not prove cross-version identity stability.

## Recommended identity and metadata

Recommended snapshot sample identity:

```text
q1_q17_dr24_tce:<tce_delivname>:<kepid>:<tce_plnt_num>
```

- Preserve `rowid` as source provenance.
- Preserve `tce_datalink_dvs`, `tce_datalink_dvr`, and `rowupdate` for traceability.
- Preserve period/epoch/duration/depth values and uncertainties for cross-version reconciliation.
- Use `kepid` as the split/evaluation grouping key.
- Retain PC, AFP, and NTP separately before deriving any binary target.

## Unresolved questions

- No inspected official source guarantees that `rowid` or `tce_plnt_num` remains unchanged across catalogue versions or deliveries.
- No canonical immutable cross-version TCE identifier was established.
- The local export does not explain conflicting labels among multiple TCEs for one KIC.
- Training labels should not be represented as confirmed physical planet truth.

## Recommendation

**Require a version-qualified TCE identity and further scientific review before redesigning the generator.** Use one sample per valid TCE with the qualified identity above, retain full provenance and original labels, and group all samples from the same `kepid` in one split.
