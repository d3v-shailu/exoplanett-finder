# NASA Kepler Q1-Q17 DR24 Transit-Depth Investigation

## Scope and method

This is a read-only investigation of:

- `data/raw/tce/q1_q17_dr24_tce.csv`
- `data/processed/cleaned_tce.csv`
- `src/data/ingest.py`
- `src/features/build_features.py`

The raw CSV contains 20,367 data rows and 156 columns. I searched the raw
column names and NASA Archive `# COLUMN` documentation for `depth`, `flux`,
`transit`, `MES`, `SNR`, `event`, `ingress`, and `oedp`. Numeric type means
every non-empty value parsed as a finite Python float. Missing counts include
blank values; `NaN`/infinite values would be reported as invalid rather than
valid numeric values.

## Conclusion

The dataset **does contain a suitable primary transit-depth measurement**:

| Column | Documentation | Type | Missing | Invalid/non-numeric | Samples |
|---|---|---:|---:|---:|---|
| `tce_depth` | Transit Depth [ppm] | numeric | 0 | 0 | `6.092`, `34.53`, `29.68` |

`tce_depth` is the appropriate candidate for a transit-depth feature. Its
units are parts per million (ppm), as stated by the source schema. It
represents the measured transit depth, i.e. the fractional decrease in
observed stellar flux during transit expressed in ppm. The source also
provides `tce_depth_err` in ppm.

The feature module originally reported depth unavailable because ingestion
removed the column before feature engineering. The ingestion schema has now
been corrected; regenerated downstream data includes `tce_depth`, and the
feature module uses it. This was not an incorrect `tce_depth` spelling or a
feature-module filtering bug.

## All matching raw columns

The following are every raw column matching the search scope. They are grouped
by scientific role. Samples are the first three raw values.

### Primary transit measurements and geometry

| Column | Source documentation | Type | Missing | Samples |
|---|---|---:|---:|---|
| `tce_time0bk` | Transit Epoch [BKJD] | numeric | 0 | `132.227`, `132.133`, `132.227` |
| `tce_time0bk_err` | Transit Epoch Unc. [BKJD] | numeric | 0 | `0.035197`, `0.00268501`, `0.00278626` |
| `tce_time0` | Transit Epoch [BJD] | numeric | 0 | `2454970`, `2454970`, `2454970` |
| `tce_time0_err` | Transit Epoch Unc. [BJD] | numeric | 0 | `0.035197`, `0.00268501`, `0.00278626` |
| `tce_duration` | Transit Duration [hrs] | numeric | 0 | `2.392`, `2.122`, `1.521` |
| `tce_duration_err` | Transit Duration Unc. [hrs] | numeric | 0 | `21`, `0.4755`, `0.3183` |
| `tce_ingress` | Ingress Duration [hrs] | numeric | 0 | `0.04453`, `0.01228`, `0.01581` |
| `tce_ingress_err` | Ingress Duration Unc. [hrs] | numeric | 0 | `0.5116`, `0.09518`, `0.04868` |
| `tce_depth` | Transit Depth [ppm] | numeric | 0 | `6.092`, `34.53`, `29.68` |
| `tce_depth_err` | Transit Depth Unc. [ppm] | numeric | 0 | `2.636`, `4.427`, `5.248` |
| `tce_num_transits` | Number of Transits | numeric | 0 | `1609`, `1218`, `1200` |
| `tce_trans_mod` | Transit Model | string | 0 | `mandel-agol_geometric_transit_model` |
| `tce_model_snr` | Transit Signal-to-Noise (SNR) | numeric | 0 | `2.95`, `10.6`, `8.302` |

### Alternative/secondary transit-depth and transit-statistic columns

| Column | Source documentation | Type | Missing | Samples |
|---|---|---:|---:|---|
| `tcet_time0bk` | Transit Epoch [BKJD] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_time0bk_err` | Transit Epoch Unc. [BKJD] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_time0` | Transit Epoch [BJD] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_time0_err` | Transit Epoch Unc. [BJD] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_duration` | Transit Duration [hrs] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_duration_err` | Transit Duration Unc. [hrs] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_ingress` | Ingress Duration [hrs] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_ingress_err` | Ingress Duration Unc. [hrs] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_depth` | Transit Depth [ppm] | all blank | 20,367 | `""`, `""`, `""` |
| `tcet_depth_err` | Transit Depth Unc. [ppm] | all blank | 20,367 | `""`, `""`, `""` |
| `tce_bin_oedp_stat` | Odd-Even Depth Comparison Statistic | numeric | 0 | `0.001097`, `0.374`, `8.454e-24` |
| `wst_depth` | Weak Secondary Depth | all blank | 20,367 | `""`, `""`, `""` |

The `tcet_*` columns are alternate TCE fit fields in this export and are
entirely blank. `wst_depth` concerns a weak secondary signal, not the primary
transit depth.

### Flux and detection/statistic columns

| Column | Source documentation | Type | Missing | Samples |
|---|---|---:|---:|---|
| `tce_insol` | Insolation Flux [Earth flux] | all blank | 20,367 | `""`, `""`, `""` |
| `tce_insol_err` | Insolation Flux [Earth flux] | all blank | 20,367 | `""`, `""`, `""` |
| `tce_mesmedian` | Weak Secondary Median MES | all blank | 20,367 | `""`, `""`, `""` |
| `tce_mesmad` | Weak Secondary MAD-MES | numeric | 0 | `4.309`, `1.443`, `1.765` |
| `tce_maxmes` | Weak Secondary Max MES | numeric | 0 | `10.9`, `5.722`, `5.164` |
| `tce_minmes` | Weak Secondary Min MES | numeric | 0 | `-6.388`, `-5.308`, `-4.446` |
| `tce_maxmesd` | Weak Secondary Max MES Phase | numeric | 0 | `0.5569`, `0.6473`, `0.3537` |
| `tce_minmesd` | Weak Secondary Min MES Phase | numeric | 0 | `0.4381`, `0.5483`, `0.4349` |
| `tce_max_sngle_ev` | Single Event Statistic | numeric | 0 | `4.959`, `3.914`, `7.494` |
| `tce_max_mult_ev` | Multiple Event Statistic (MES) | numeric | 0 | `10.41`, `9.321`, `9.099` |
| `tce_rmesmad` | Calculated Ratio MES over MAD MES | numeric | 0 | `2.416`, `6.461`, `5.155` |
| `tce_rsnrmes` | Calculated Ratio SNR over MES | numeric | 0 | `0.2834`, `1.137`, `0.9124` |
| `tce_rminmes` | Calculated Ratio Min. MES over MES | numeric | 0 | `0.6137`, `0.5694`, `0.4886` |
| `boot_mesthresh` | Bootstrap MES Threshold | numeric | 0 | `2.2715`, `8.2283`, `8.7499` |
| `boot_mesmean` | Bootstrap Mean of MES Distribution | numeric | 0 | `-4.1805`, `-0.2485`, `-0.2086` |
| `boot_messtd` | Bootstrap Standard Deviation of MES Distribution | numeric | 0 | `0.91566`, `1.2045`, `1.2725` |
| `tce_rb_tcount0` | Transit Counts 0 | all blank | 20,367 | `""`, `""`, `""` |
| `tce_rb_tcount1` | Transit Counts 1 | all blank | 20,367 | `""`, `""`, `""` |
| `tce_rb_tcount2` | Transit Counts 2 | all blank | 20,367 | `""`, `""`, `""` |
| `tce_rb_tcount3` | Transit Counts 3 | all blank | 20,367 | `""`, `""`, `""` |
| `tce_rb_tcount4` | Transit Counts 4 | all blank | 20,367 | `""`, `""`, `""` |

The raw export also contains `av_vf_ntp`, `av_vf_ntp_err`, and `av_pp_ntp`,
which match the word “transiting” in their documentation. These are
AutoVetter vote/posterior fields, not physical transit measurements. They are
excluded from this investigation's candidate feature set and must not be used
as model features. The same exclusion applies to all `av_pp_*` columns and
`av_pred_class`.

For completeness, their raw profiling is:

| Column | Source documentation | Type | Missing | Samples |
|---|---|---:|---:|---|
| `av_vf_ntp` | Autovetter Non Transiting Phenomena Vote Fraction [percentage] | numeric | 0 | `0.5241`, `75.5253`, `80.6298` |
| `av_vf_ntp_err` | Autovetter Non Transiting Phenomena Vote Fraction Unc. [percentage] | numeric | 0 | `0.0423`, `0.1711`, `0.1134` |
| `av_pp_ntp` | Autovetter Non Transiting Phenomena Posterior Probabilities [percentage] | numeric | 0 | `0.0776`, `91.5978`, `94.8242` |

## Ingestion trace

Before the ingestion fix, the primary depth column was removed:

1. `src/data/ingest.py` defines `REQUIRED_COLUMNS` without `tce_depth`.
2. Its `FEATURE_COLUMNS` is explicitly
   `("kepid", "tce_period", "tce_time0bk", "tce_duration")`.
3. `CleanedRow` has no `tce_depth` field.
4. `write_cleaned_csv` writes only those four fields plus
   `av_training_set` and `label`.
5. The cleaned CSV header was therefore:
   `kepid,tce_period,tce_time0bk,tce_duration,av_training_set,label`.

The ingestion pipeline now requires and validates finite `tce_depth`, and
preserves it in `cleaned_tce.csv`. When present, `tce_depth_err` is retained
as an audit/measurement-uncertainty column but is not selected as a model
feature. The regenerated cleaned header is:
`kepid,tce_period,tce_time0bk,tce_duration,tce_depth,tce_depth_err,av_training_set,label`.

## Feature-module trace

`src/features/build_features.py` defines:

```python
PREFERRED_FEATURES = ("tce_period", "tce_duration", "tce_depth")
```

`select_features` checks exact column presence using `column in columns`.
That name and rule are correct. After the ingestion fix, regenerated split
files contain `tce_depth`, so the feature module selects
`tce_period`, `tce_duration`, and `tce_depth`. It continues to exclude
`tce_depth_err` from the model feature matrix.

## Final determination

`tce_depth` is scientifically appropriate and fully populated in the original
DR24 TCE CSV. The original issue was the ingestion output schema, not the raw
dataset and not a typo in feature engineering. The ingestion schema has now
been corrected, and all downstream artifacts have been regenerated with
`tce_depth` available as a leakage-safe model feature.
