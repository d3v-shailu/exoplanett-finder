# Model Comparison

- Rows: train 113, validation 12, test 14
- Fusion threshold: 0.05 (tuned on validation)

| Model | Val ROC-AUC | Test ROC-AUC | Test AP |
|---|---|---|---|
| Tabular baseline (HistGB) | 0.9265 | 0.9397 | 0.7787 |
| Fusion (CNN + tabular) | 0.3636 | 0.0000 | 0.1099 |

> Pilot-scale caveat: the light-curve set is still small; the fusion
> comparison becomes meaningful as the bulk download fills the cache.
