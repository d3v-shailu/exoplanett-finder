# U3 Fusion v2 Comparison

- Rows: train 127, validation 12, test 17
- Meta features: 25 (CNN prob + grouped-OOF tab prob + 23 U1 features)
- Calibration: isotonic (validation Brier-selected)
- Threshold: 0.500 (cost-based, FN:FP = 5:1, tuned on validation)

| Model | Test ROC-AUC | Test AP |
|---|---|---|
| U2 best tabular (lightgbm, full split) | 0.9782 | 0.8930 |
| Fusion v2 (light-curve subset) | 1.0000 | 1.0000 |

> fusion is trained on the light-curve subset only; the tabular model sees the full training split, so this comparison is indicative until the cache reaches scale
