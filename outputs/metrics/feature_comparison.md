# U1 Tabular Feature Comparison

Both models use HistGradientBoosting with the same fixed parameters. The test split is reported for comparison only and was not used for selection.

| Feature set | Features | Validation ROC-AUC | Validation AP | Test ROC-AUC | Test AP |
|---|---:|---:|---:|---:|---:|
| three_feature_baseline | 3 | 0.9265 | 0.7363 | 0.9397 | 0.7787 |
| full_feature | 23 | 0.9700 | 0.8853 | 0.9779 | 0.9028 |

Feature columns in the expanded set: tce_period, tce_duration, tce_depth, tce_time0bk, tce_period_err, tce_duration_err, tce_depth_err, tce_model_snr, tce_mesmad, tce_maxmes, tce_minmes, tce_prad, tce_sma, tce_eqt, tce_steff, tce_sradius, tce_slogg, planet_radius_est, stellar_mass_est, semi_major_axis, insolation, depth_duration_ratio, snr_proxy
