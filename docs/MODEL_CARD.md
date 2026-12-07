# Model Card — Exoplanet-Finder (v2, U1–U4)

## Task
Binary classification of Kepler TCEs: planet candidate (PC = 1) vs. false
positive (AFP/NTP = 0), from NASA's Q1-Q17 DR24 TCE catalog (20,367 rows;
15,737 retained after fail-closed ingestion; 1,587-star-grouped test TCEs).

## Models

### 1. Tabular model zoo (U1 + U2) — production path
- **Features (U1):** 23 physics-informed columns — transit parameters
  (period/duration/depth + errors + time0), MES signal-quality metrics
  (`tce_model_snr`, `tce_mesmad`, `tce_maxmes`, `tce_minmes`), DR24 catalog
  quantities (`tce_prad`, `tce_sma`, `tce_eqt`), stellar parameters
  (`tce_steff`, `tce_sradius`, `tce_slogg`), and derived physics:
  `planet_radius_est` (R★·√depth), `stellar_mass_est` (from logg + R★),
  `semi_major_axis` (Kepler's third law), `insolation`,
  `depth_duration_ratio`, `snr_proxy`. Median imputation + standardization
  fitted on train only.
- **Tuning (U2):** Optuna TPE, 20 trials per candidate, GroupKFold(5) by
  `kepid` on the training split; isotonic-vs-Platt calibration on validation
  chosen by Brier; cost-based threshold (missed planet = 5× a wasted
  follow-up) tuned on validation, frozen for test.
- **Test results (full split, threshold frozen):**

  | Model | Calibration | Test ROC-AUC | Test AP | Test Brier | Latency (ms/1k) |
  |---|---|---:|---:|---:|---:|
  | LightGBM (best) | isotonic | 0.9782 | 0.8930 | 0.0473 | 25.3 |
  | XGBoost | isotonic | 0.9760 | 0.8842 | 0.0498 | 11.5 |
  | HistGradientBoosting | isotonic | 0.9769 | 0.8904 | 0.0490 | 6.4 |
  | LogisticRegression | isotonic | 0.9503 | 0.7692 | 0.0728 | 1.3 |

  v1 three-feature baseline: test ROC-AUC 0.9397, AP 0.7787. The U1 feature
  expansion delivers the decisive gain (+0.12 AP); tuning adds robustness
  (better calibration: Brier 0.047 vs. unturned 0.049+ at a frozen threshold).
- Status: **production**, registered and served. Global SHAP drivers: MES
  signal-quality metrics dominate (`tce_mesmad`, `tce_maxmes`, `snr_proxy`),
  followed by stellar properties — every served prediction exposes its top-3
  SHAP drivers.

### 2. TceCNN v2 — two-branch light-curve CNN (U3)
- **Architecture:** SE (squeeze-and-excitation) attention on every conv block;
  global branch is a 1-D U-Net (encoder/downsample → bottleneck → decoder with
  skip connections, 2001-bin view); local branch is an SE trunk (201-bin
  transit window); GAP heads; ~90k parameters.
- **Training discipline:** class-weighted BCE; AdamW (lr 1e-3, wd 0.01) with
  cosine annealing; early stopping on validation PR-AUC; augmentation on the
  train split only (random phase shift, Gaussian noise, random depth scaling).
- **Seed audit (3 seeds, current cache):** validation AP 1.000 ± 0.000
  (saturated — only 1 positive in 12 validation rows); test AP 0.170 ± 0.054,
  test ROC-AUC 0.456 ± 0.201.
- Status: **pilot scale, honestly inconclusive.** The light-curve cache covers
  ~156 TCEs (104 stars); test holds only 2 positives, so CNN metrics are noise-
  dominated at this scale. The bulk download (`scripts/bulk_download_lightcurves.py`,
  resumable, 650-star plan in progress) fills the cache toward the ≥5,000-TCE
  target; metrics must be re-measured before any CNN claim is made.

### 3. Fusion v2 — CNN ⊕ tabular stacking (U3)
- Grouped 5-fold OOF stacking on train: per fold, HistGB on the 23 U1 features
  and a mini TceCNN v2 (augmented, AdamW) produce out-of-fold probabilities;
  the meta-model is a LogisticRegression over `[p_cnn, p_tab, 23 U1 features]`
  (feature join by star + TCE number, 99.2% train match, verified by raw-period
  spot check).
- Isotonic calibration on validation (Brier-selected over Platt); cost-based
  threshold (5:1) on validation; test scored once.
- **Test (current cache, 17 rows / 2 positives):** AP 1.000, ROC-AUC 1.000 —
  a perfect but statistically meaningless split. Treat as a pipeline
  validation, not a result.
- Status: **pilot scale**, same caveat as the CNN. The stacked pipeline is
  leakage-audited: OOF by star, calibration/threshold never touch test.

## U4 interpretability & scientific outputs
- **Global SHAP** (`src/evaluation/explain.py`): mean-|SHAP| ranking over the
  validation split → `outputs/metrics/shap_global_importance.json` + figure.
  Values explain the raw margin of the underlying boosting model, before
  probability calibration.
- **Per-prediction drivers:** the API's `/predict` response includes the top-3
  SHAP drivers with direction; the dashboard Predict page renders them as
  "why this verdict" bars.
- **Slice analysis** (`outputs/metrics/slice_report.md`): per-bin metrics on
  test by orbital period, transit depth, and stellar radius (stellar magnitude
  is not in the ingested TCE table). Known weak spots at this threshold:
  recall 0.375 for depth > 10,000 ppm; AP 0.54 in the <1-day period bin.
- **Discovery mode** (`outputs/metrics/discovery_candidates.md`): 4,630 UNK
  (unvetted) DR24 TCEs scored with the best tabular model; 223 score ≥ 0.5;
  top candidates are 0.5–3.4 R⊕ with periods of 4–185 d. Research artifact —
  no ground truth exists for these rows.

## Data & leakage policy
- AutoVetter columns (`av_pred_class`, `av_pp_*`) are excluded everywhere and
  gated by the pipeline's fail-closed checks.
- All splits are disjoint by star (`kepid`), including Optuna CV folds, CNN
  training, and fusion OOF.
- The test split is touched exactly once per configuration, after the
  threshold and calibration freeze.
- Imputation/scaling statistics are fit on train only and reused everywhere
  (including discovery mode, which replays them from the feature report).

## Intended use
Ranking/shortlisting TCEs for follow-up, plus an interactive dashboard demo.
Not a substitute for human vetting (DV reports, centroid checks).

## Limitations
- CNN/fusion metrics are pilot-scale until the light-curve cache reaches
  thousands of TCEs; current test slices contain single-digit positives.
- The tabular model inherits any DR24 catalog quirks (depth unit mixing,
  catalog-side derived quantities).
- Class imbalance (~18% PC overall) handled by class weights / pos_weight,
  not resampling.
- SHAP drivers explain the uncalibrated model margin, not the calibrated
  probability.

## Retrain commands
```bash
python -m scripts.bulk_download_lightcurves   # resumable MAST download
python -m src.features.lc_dataset_build       # cached stars -> phase views
python -m src.models.train_cnn --seeds 42 43 44   # CNN v2 + seed audit
python -m src.models.fusion                   # OOF stacking + comparison
python -m src.models.compare                  # U2 tabular model zoo
python -m src.evaluation.explain              # SHAP reports
python -m src.evaluation.slice_analysis       # per-bin metrics
python -m src.evaluation.discovery            # unvetted-candidate ranking
```
