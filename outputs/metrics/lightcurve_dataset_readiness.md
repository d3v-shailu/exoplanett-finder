# Light-Curve Dataset Readiness Audit

## Recommendation: NOT READY FOR FULL TRAINING DATASET GENERATION

This is a read-only audit of the current five-star training-only pilot. No arrays, splits, models, or validation/test stars were modified or used.

## Counts
- Training rows: 12,572
- Unique training KIC IDs: 7,892
- Cached light curves: 5 (1160891, 1162345, 757450, 892667, 892772)
- Phase-folded samples: 5
- Successful processing: 5; failed: 0

## Processed-star classes
- PC: 1 (20.0%)
- Non-PC: 4 (80.0%)

## Array shapes and coverage
- Global view: 2001 bins per sample.
- Local view: 201 bins per sample.
- Global empty-bin percentage: mean 0.000%, range 0.000%-0.000%.
- Local empty-bin percentage: mean 4.776%, range 0.000%-14.925%.
- Poor phase coverage (<90% non-empty in either view): 1160891.
- Insufficient observations (<1,000 valid points): none.

## Integrity checks
- NaN values: expected only in local_flux for empty bins (1160891: 30); unexpected NaNs: none.
- Infinite arrays: none.
- Constant arrays: none.
- Duplicate processed KIC IDs: none.
- Duplicate processed samples: none.
- Every processed KIC is in training: True.
- TCE period/epoch/duration matches first training row used by the builder: True.

## Storage estimate
- Pilot processed arrays: 3.73 MiB.
- Pilot raw caches: 2.46 MiB.
- Estimated complete-training processed arrays: 5.74 GiB.
- Estimated complete-training raw caches: 3.80 GiB.
Estimate uses mean pilot file size times 7,892 unique training KICs and excludes plots/temp files.

## Leakage and preprocessing assessment
- NPZ arrays do not contain labels or validation/test data.
- KIC IDs are stored as metadata, not numerical input features.
- Phase folding uses each star's own TCE period, BKJD epoch, and duration.
- Normalization is per-star median normalization; no cross-star fitted transform is used.
- The builder currently selects the first TCE row per KIC. Because several KICs have multiple TCE rows, this policy must be explicitly accepted and validated before full generation.

## Reasons not ready
- Only 5 of 7,892 unique training KICs are processed.
- The pilot class distribution cannot establish complete-dataset balance.
- Full-scale download, processing time, storage, and failure rates are not yet measured.
- Multi-TCE association policy needs explicit scientific review before scaling.

Detailed per-star values are in `lightcurve_dataset_readiness.json`.
