# Model Card — Exoplanet-Finder

## Task
Binary classification of Kepler TCEs: planet candidate (PC = 1) vs. false
positive (AFP/NTP = 0), from NASA's Q1-Q17 DR24 TCE catalog.

## Models

### 1. Tabular baseline — HistGradientBoostingClassifier
- Features: `tce_period`, `tce_duration`, `tce_depth` (median imputation +
  standard scaler, fitted on train only).
- Split: star-grouped (kepid-disjoint) 80/10/10, seed 42.
- Test results (full DR24 catalog, 1,587 test TCEs): ROC-AUC 0.9397,
  average precision 0.779 at threshold 0.5.
- Status: **production baseline**, served by the pipeline.

### 2. TceCNN — two-branch 1D CNN over phase-folded light curves
- Inputs: global view (2001 bins, full period) + local view (201 bins,
  ±4×duration), per-sample standardized; ~17k parameters.
- Trained with class-weighted BCE, Adam(1e-3, wd 1e-4), early stopping on
  validation PR-AUC.
- Status: **pilot scale** — trained only on the light-curve subset currently
  cached (hundreds of TCEs). Metrics at this scale are not meaningful
  (single-digit positives in validation/test); the architecture and training
  pipeline are validated, and a bulk MAST download is filling the cache.

### 3. Fusion — CNN ⊕ tabular stacking
- Grouped 5-fold out-of-fold stacking on train: fresh CNN + fresh HistGB per
  fold → LogisticRegression meta-model on [p_cnn, p_tab].
- Platt calibration fitted on validation; operating threshold tuned on
  validation (max F1).
- Status: **pilot scale**, same caveat as the CNN. The stacked pipeline is
  leakage-audited: OOF by star, calibration/threshold never touch test.

## Data & leakage policy
- AutoVetter columns (`av_pred_class`, `av_pp_*`) are excluded everywhere and
  gated by the pipeline's fail-closed checks.
- All splits are disjoint by star (`kepid`), including CNN folds and OOF.
- Light-curve retrieval caches per star; preprocessing (clean → transit mask →
  flatten → phase fold → bin) is deterministic.

## Intended use
Ranking/shortlisting TCEs for follow-up, plus an interactive dashboard demo.
Not a substitute for human vetting (DV reports, centroid checks).

## Limitations
- CNN/fusion metrics are placeholder until the light-curve cache reaches
  thousands of TCEs (`scripts/bulk_download_lightcurves.py` is resumable).
- Depth is in ppm-mixed units from the NASA export; tabular model inherits
  any catalog quirks.
- Class imbalance (~18% PC) handled by class weights / pos_weight, not resampling.

## Retrain commands
```bash
python -m src.features.lc_dataset_build     # cached stars -> phase views
python -m src.models.train_cnn              # CNN + checkpoint + metrics
python -m src.models.fusion                 # OOF stacking + comparison report
```
