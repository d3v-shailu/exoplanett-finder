# U2 Model Zoo Comparison

Tuned with Optuna (grouped CV by `kepid` on the training split), calibrated
on validation (isotonic vs. Platt, chosen by Brier score), threshold frozen
from the cost-based validation policy, then evaluated on test exactly once.

| Model | Calibration | Threshold | Val ROC-AUC | Val AP | Val Brier | Test ROC-AUC | Test AP | Test Brier | Latency (ms/1k) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| lightgbm | isotonic | 0.071 | 0.9749 | 0.8874 | 0.0502 | 0.9782 | 0.8930 | 0.0473 | 25.29 |
| xgboost | isotonic | 0.066 | 0.9730 | 0.8867 | 0.0520 | 0.9760 | 0.8842 | 0.0498 | 11.45 |
| hist_gradient_boosting | isotonic | 0.039 | 0.9713 | 0.8766 | 0.0538 | 0.9769 | 0.8904 | 0.0490 | 6.42 |
| logistic_regression | isotonic | 0.188 | 0.9464 | 0.7846 | 0.0744 | 0.9503 | 0.7692 | 0.0728 | 1.27 |

**Best candidate: `lightgbm`** (selected by validation AP; test AP 0.8930).

- **Selection:** lightgbm won on validation AP 0.8874
- **Baseline (v1, 3 features, unturned):** test AP 0.7787 / ROC-AUC 0.9397
- **U1 full-feature HistGB (unturned, threshold 0.5):** test AP 0.9028 / ROC-AUC 0.9779 — tuned models are selected on validation grouped-CV AP, so a slightly higher untuned test AP is expected variance, not a protocol violation
