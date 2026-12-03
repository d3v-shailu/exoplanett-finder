# Exoplanet-Finder

A production-oriented machine-learning pipeline that classifies **Kepler Threshold
Crossing Events (TCEs)** as planet candidates (**PC**) vs. false positives
(**AFP** astrophysical false positives, **NTP** not-transit-like), using NASA's
Kepler DR24 TCE catalog and the Kepler long-cadence light curves behind them.

Binary label mapping: `PC = 1`, `AFP = 0`, `NTP = 0`.

## Why this project is different

Most "exoplanet classifier" projects are a single notebook. This one is built
like a production system from day one:

- **Leakage-safe by construction** — AutoVetter columns (`av_pred_class`,
  `av_pp_*`) are detected and rejected as features; every stage enforces it.
- **Star-grouped splits** — all TCEs of one star (`kepid`) stay in the same
  fold, so no star leaks across train/test.
- **Honest evaluation** — validation for tuning, test touched exactly once at a
  fixed threshold; every run writes a deterministic JSON audit trail.
- **Fail-closed light-curve processing** — phase-folded views are produced
  through an audited, hash-verified, atomic-publication pipeline.

## Pipeline

```
NASA DR24 TCE CSV ──> ingest (validate/clean/report)
                       ──> star-grouped split (train/val/test)
                             ──> leakage-safe features (median imputation)
                                   ──> HistGradientBoosting baseline
                                         ──> metrics, figures, predictions, error analysis

Kepler long-cadence light curves (lightkurve/MAST)
                       ──> clean / flatten / phase-fold (global + local views)
                             ──> TCE-level npz dataset + manifest
                                   ──> TceCNN (two-branch 1D CNN)
                                         ──> fusion with tabular model (OOF stacking)
```

## Current results (baseline, test set)

| Metric | Value |
|---|---|
| ROC-AUC | 0.9397 |
| Average precision | 0.779 |
| Accuracy @ 0.5 | ~0.89 |

Features: `tce_period`, `tce_duration`, `tce_depth` (tabular). Model:
`HistGradientBoostingClassifier` (seed 42). Full metrics in
`outputs/metrics/baseline_metrics.json`.

The light-curve CNN (`src/models/cnn.py`) and its fusion with the tabular
model (`src/models/fusion.py`) are built and validated at pilot scale; see
[docs/MODEL_CARD.md](docs/MODEL_CARD.md) for status and caveats.

## Repository layout

```
src/
  data/          ingest, star-grouped split, TCE metadata, light-curve retrieval
  preprocessing/ light-curve cleaning, flattening, phase folding
  features/      feature building, TCE manifest, light-curve pilot, atomic IO
  models/        baseline HistGB training/evaluation
  evaluation/    error analysis and explainability
  serving/       model registry + FastAPI prediction API
scripts/         audited canary runs (e.g. step-6c light-curve pilot)
tests/           126 tests covering every stage
data/            raw (gitignored) and processed data
outputs/         metrics JSON/MD, figures, predictions
docs/ROADMAP.md  production roadmap (phases)
config.yaml      central pipeline configuration
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running the pipeline

One command runs everything end-to-end (ingest → gates → split → features →
train → evaluate → error analysis), with structured JSON logs and a run
manifest recording the git SHA, config hash, data hashes, and metrics:

```bash
python -m src.pipeline            # uses config.yaml
python -m src.pipeline --config other.yaml
```

## Light-curve deep learning (Phase 2)

```bash
python -m scripts.bulk_download_lightcurves   # resumable MAST bulk cache
python -m src.features.lc_dataset_build       # cached stars -> phase views
python -m src.models.train_cnn                # train TceCNN + checkpoint
python -m src.models.fusion                   # CNN+tabular stacking + comparison
```

Run manifests land in `outputs/runs/<run_id>/run_manifest.json`; logs in
`outputs/logs/run_<run_id>.jsonl`. Fail-closed validation gates stop the run if
data quality drops (row counts, PC prevalence) or leakage columns reach the
cleaned output.

Individual stages can still be run standalone:

```bash
python -m src.data.ingest            # raw CSV -> data/processed/cleaned_tce.csv
python -m src.data.split             # -> train/validation/test.csv (grouped by kepid)
python -m src.features.build_features
python -m src.models.baseline        # -> model, metrics, figures, test predictions
```

## Serving (Phase 3)

Models are served from a **versioned registry**: `python -m src.serving.registry build`
copies the current artifacts into an immutable `models/registry/<version>/` with a
`metadata.json` recording the git SHA, artifact SHA-256 hashes, test metrics, and
thresholds. The API loads one pinned version at startup (`EXO_MODEL_VERSION`,
default: latest).

```bash
python -m src.serving.registry build          # register current artifacts
python -m src.serving.registry list           # list versions
uvicorn src.serving.api:app --port 8000       # serve locally
# or
docker compose up                             # serve via Docker
```

Endpoints:

```bash
# Liveness + loaded version
curl http://localhost:8000/health

# Metrics/thresholds/artifacts of the pinned version
curl http://localhost:8000/model-info

# Tabular prediction. NOTE: the tabular model consumes standardized
# (model-scale) features, which may be negative.
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"tce_period": -0.31, "tce_duration": -0.79, "tce_depth": -0.20}'

# Batch prediction
curl -X POST http://localhost:8000/predict/batch \
  -H "Content-Type: application/json" \
  -d '{"items": [{"tce_period": 12.5, "tce_duration": 3.2, "tce_depth": 500.0}]}'

# Fusion prediction (CNN + tabular) from a phase-view npz.
# Query params here are RAW physical values (period days, duration hours,
# depth ppm) because the fusion tabular branch was trained on raw features.
curl -X POST "http://localhost:8000/predict/lightcurve?tce_period=12.5&tce_duration=3.2&tce_depth=500.0" \
  --data-binary @tce_views.npz
```

Every response carries `model_version`, the decision threshold, and the request
latency; requests are logged as structured JSON.

## Web dashboard (Phase 4)

The same service also hosts a four-page dashboard (vanilla JS, no build step):

- **Predict** — score a TCE, with a threshold slider to re-diagnose the same
  probability at different operating points.
- **Explore** — browse all 1587 test TCEs with predicted vs. true labels,
  filter by score band or errors, and click a star to see its phase-folded
  global/local light-curve views (for TCEs in the pilot cache).
- **Model** — pinned version, test metrics for tabular vs. fusion, and the
  ROC / PR / confusion-matrix figures.
- **About / Data** — provenance, label definitions, and the leakage policy.

```bash
uvicorn src.serving.api:app --port 8000
# then open http://localhost:8000/dashboard/
```

`docker compose up` serves both the API and the dashboard.

## Tests

```bash
python -m pytest -q
```

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md): light-curve CNN + tabular fusion model,
FastAPI serving layer, web dashboard, CI/CD, and deployment.

## Data provenance

- NASA Exoplanet Archive — Kepler Q1-Q17 DR24 TCE table (KOI catalog).
- Kepler long-cadence light curves — MAST (via `lightkurve`).
