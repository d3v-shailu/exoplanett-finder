# Exoplanet-Finder

This project takes candidate planet signals from NASA's Kepler mission — the
technical term is Threshold Crossing Events, or TCEs — and decides whether each
one looks like a real planet transiting its star or more like one of the usual
impostors: an eclipsing binary, a background eclipsing binary, or just noise
that happens to line up. The labels come straight from the Kepler Q1–Q17 DR24
catalog, where every TCE has already been vetted by humans into one of three
buckets: planet candidate (**PC**), astrophysical false positive (**AFP**), or
not-transit-like (**NTP**).

We train on that verdict as a binary target: PC is a 1, AFP and NTP are both 0.

There are really two models living in this repo. The production one is a
gradient-boosting classifier over catalog features — transit shape, signal
quality, stellar properties, and a handful of quantities we derive ourselves
(estimated planet radius, insolation, that kind of thing). The second one is a
small 1-D CNN that reads the actual phase-folded light curve of each TCE and
gets combined with the tabular model through stacking. That one works, but it
has only seen a few hundred TCEs so far, so we treat its numbers as a smoke
test rather than a result. More on that below.

A few things we cared about from the start, because they're where most ML
projects quietly go wrong:

- **No leakage, enforced rather than assumed.** The DR24 table ships with
  AutoVetter columns (`av_pred_class`, `av_pp_*`) that literally contain a
  previous automated vetting verdict. Using them would be memorizing the
  answer. They're hard-blocked, and the pipeline fails closed if they ever
  reach the cleaned output.
- **Splits grouped by star.** Every TCE of one star (`kepid`) stays on the same
  side of the split — including inside cross-validation folds. Planets orbiting
  the same star share instrument systematics, so an ungrouped split flatters
  the metrics.
- **The test set is touched once.** Validation is where tuning, calibration,
  and threshold selection happen. Test gets scored exactly once per
  configuration, at a frozen threshold, and every run leaves behind a JSON
  manifest recording the git SHA, config hash, and data hashes.

## Results

The current best model is a LightGBM over 23 physics-informed features, with
isotonic calibration and a cost-based threshold (we weight a missed planet at
5× a wasted follow-up, since telescope time is the scarce resource):

| Model | Test ROC-AUC | Test AP | Test Brier |
|---|---:|---:|---:|
| LightGBM (best) | 0.9782 | 0.8930 | 0.0473 |
| HistGradientBoosting | 0.9769 | 0.8904 | 0.0490 |
| XGBoost | 0.9760 | 0.8842 | 0.0498 |
| LogisticRegression | 0.9503 | 0.7692 | 0.0728 |

For context: the very first version of this project used three features
(`tce_period`, `tce_duration`, `tce_depth`) and got a test ROC-AUC of 0.9397
and AP of 0.779. Most of the improvement came from the feature expansion, not
from model tuning — tuning mostly bought better calibration.

The light-curve CNN (TceCNN) and its fusion with the tabular model are built
and working, but the light-curve cache currently only covers ~156 TCEs, which
leaves single-digit positives in the test slice. Their metrics at this scale
are noise. There's a resumable bulk download running against MAST to grow the
cache toward 5,000+ TCEs; until that finishes we're not making any claims about
the CNN. [docs/MODEL_CARD.md](docs/MODEL_CARD.md) has the full story, including
seed variance and the caveats we hold ourselves to.

## How it fits together

```
NASA DR24 TCE CSV ──> ingest (validate/clean, fail-closed gates)
                       ──> star-grouped split (train/val/test by kepid)
                             ──> leakage-audited features (23 columns)
                                   ──> model zoo (Optuna tuning, grouped CV,
                                       isotonic/Platt calibration)
                                         ──> metrics, figures, SHAP, slices,
                                             discovery mode

Kepler light curves (lightkurve / MAST)
                       ──> clean / flatten / phase-fold (global + local views)
                             ──> TCE-level npz dataset + manifest
                                   ──> TceCNN (two-branch 1-D CNN)
                                         ──> fusion with tabular (grouped OOF stacking)

models ──> versioned registry (immutable, SHA-256 hashed)
        ──> FastAPI (/health /model-info /predict /predict/batch /predict/lightcurve)
        ──> web dashboard (Predict, Explore, Model, About)
```

## Repository layout

```
src/
  data/            ingest, star-grouped split, TCE metadata, light-curve loader
  preprocessing/   light-curve cleaning and phase folding (global + local views)
  features/        feature building, leakage audit, light-curve dataset, atomic IO
  models/          baseline, Optuna tuning, model comparison, TceCNN, fusion
  evaluation/      error analysis, SHAP explainability, slice analysis, discovery
  serving/         FastAPI app, model registry, dashboard
  pipeline.py      the end-to-end orchestrator
scripts/           bulk light-curve download, audited canary runs
tests/             ~20 modules covering every stage
notebooks/         exploration notebooks (not part of the production path)
docs/              MODEL_CARD.md, ROADMAP.md
outputs/           metrics, figures, predictions, run logs and manifests
config.yaml        central configuration; CLI flags override it
```

## Getting started

You'll want Python 3.12 (that's what the Docker image uses).

```bash
git clone <this-repo> && cd Exoplanet-Finder
python -m venv .venv
source .venv/bin/activate          # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements.txt
```

Everything is pinned, including the CPU-only torch build. If pip complains
about not finding `torch==2.15.0+cpu` on PyPI, add
`--extra-index-url https://download.pytorch.org/whl/cpu`.

### Data

The DR24 TCE catalog (about 20,400 rows) goes in
`data/raw/tce/q1_q17_dr24_tce.csv`. Ingestion validates the schema, parses and
cleans every row, and refuses to continue if quality drops below the gates in
`config.yaml` (at least 1,000 rows and 1% positive prevalence survive). What
comes out is `data/processed/cleaned_tce.csv` — 15,737 rows — plus a quality
report under `outputs/metrics/`.

### Run the whole tabular pipeline

One command does ingest → gates → split → features → training → evaluation →
error analysis, logging each stage as structured JSON and writing a run
manifest with the git SHA, config hash, and data file hashes:

```bash
python -m src.pipeline                # uses config.yaml
python -m src.pipeline --config other.yaml
```

Manifests land in `outputs/runs/<run_id>/run_manifest.json`, logs in
`outputs/logs/run_<run_id>.jsonl`.

If you'd rather run stages by hand:

```bash
python -m src.data.ingest                 # raw CSV -> cleaned_tce.csv
python -m src.data.split                  # -> train/validation/test.csv
python -m src.features.build_features     # -> feature CSVs for each split
python -m src.models.baseline             # -> model, metrics, figures, predictions
```

### Model comparison and tuning

```bash
python -m src.models.tune        # Optuna: 20 trials per model, GroupKFold(5) by kepid
python -m src.models.compare     # comparison table -> outputs/metrics/model_comparison.md
```

Every candidate gets the same treatment: calibration choice (isotonic vs.
Platt) picked on validation by Brier score, and an operating threshold tuned on
validation with the 5:1 miss-vs-follow-up cost, then frozen before test.

### Light-curve deep learning

```bash
python -m scripts.bulk_download_lightcurves      # resumable, safe to re-run often
python -m src.features.lc_dataset_build          # cached stars -> phase-view npz
python -m src.models.train_cnn --seeds 42 43 44  # TceCNN + seed audit
python -m src.models.fusion                      # CNN+tabular stacking + report
```

The download is the long pole — it's wall-clock bound and resumable, so the
best move is to keep re-running it in the background while doing everything
else.

### Interpretability and discovery

```bash
python -m src.evaluation.explain              # SHAP global importance
python -m src.evaluation.slice_analysis       # metrics by period/depth/R★ bins
python -m src.evaluation.discovery            # score unvetted DR24 TCEs
```

Discovery mode is the part we like most: it takes the 4,630 TCEs that were
never vetted, scores them with the best tabular model, and writes a ranked list
to `outputs/metrics/discovery_candidates.md`. Right now 223 of them score above
0.5, and the top of the list is dominated by 0.5–3.4 R⊕ planets on 4–185-day
periods. No ground truth exists for those rows, so it's a research artifact,
not a result — but it's the kind of output this project was built to produce.

### Serving

Models are served from a versioned registry. `registry build` copies the
current artifacts into an immutable `models/registry/<version>/` directory with
a `metadata.json` that records the git SHA, SHA-256 hashes of every artifact,
test metrics, and thresholds. The API pins one version at startup.

```bash
python -m src.serving.registry build          # register current artifacts
python -m src.serving.registry list           # list versions
uvicorn src.serving.api:app --port 8000       # serve locally
# or
docker compose up
```

Endpoints:

| Endpoint | What it does |
|---|---|
| `GET /health` | liveness + which registry version is loaded |
| `GET /model-info` | metrics, thresholds, artifact hashes of the pinned version |
| `POST /predict` | single tabular prediction |
| `POST /predict/batch` | batch tabular predictions |
| `POST /predict/lightcurve` | fusion (CNN + tabular) from a phase-view npz |

One subtlety worth flagging before it bites you: the tabular model consumes
**standardized** features, so a valid request can contain negative values like
`tce_period: -0.31`. The fusion endpoint is the opposite — its query params are
**raw physical values** (period in days, duration in hours, depth in ppm),
because its tabular branch was trained on raw features.

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"tce_period": -0.31, "tce_duration": -0.79, "tce_depth": -0.20}'

curl -X POST http://localhost:8000/predict/batch \
  -H "Content-Type: application/json" \
  -d '{"items": [{"tce_period": 12.5, "tce_duration": 3.2, "tce_depth": 500.0}]}'

curl -X POST "http://localhost:8000/predict/lightcurve?tce_period=12.5&tce_duration=3.2&tce_depth=500.0" \
  --data-binary @tce_views.npz
```

Every response carries the model version, the threshold that was applied, the
request latency, and the top-3 SHAP drivers with their direction — so "why this
verdict" comes for free with each prediction.

### Dashboard

The same server hosts a four-page dashboard (plain JS, no build step) at
`http://localhost:8000/dashboard/`:

- **Predict** — score a TCE and drag the threshold slider to see how the
  verdict changes at different operating points.
- **Explore** — all 1,587 test TCEs with predicted vs. true labels; filter by
  score band or by errors, and click a star to pull up its phase-folded
  global/local light curves (for TCEs in the cache).
- **Model** — the pinned version, tabular vs. fusion metrics, and the ROC/PR/
  confusion-matrix figures.
- **About / Data** — where the data comes from, what the labels mean, and the
  leakage policy.

`docker compose up` serves the API and dashboard together. The compose file
mounts the registry, metrics, figures, predictions, and phase-view cache as
read-only volumes, so newly registered versions show up without a rebuild.

## Configuration

`config.yaml` holds the defaults every stage reads; CLI flags override it.

- `data` — raw/cleaned CSV paths, split and feature dirs, light-curve cache dirs
- `labels.mapping` — `PC: 1`, `AFP: 0`, `NTP: 0`
- `split` — `random_state: 42`, `train_fraction: 0.8` (the remaining 20% splits
  50/50 into val/test), grouped by `kepid`
- `gates` — `min_rows_after_ingest: 1000`, `min_positive_prevalence: 0.01`
- `features` — the 23 columns, the 3-column baseline subset, median imputation
- `model` — HistGradientBoosting defaults and the 0.5 threshold
- `compare` — 20 Optuna trials, 5 CV folds, `cost_false_negative: 5.0`,
  `cost_false_positive: 1.0`
- `outputs` — where metrics, figures, predictions, and the model file go

## What the model sees

The 23 features fall into four groups:

- **Transit parameters:** `tce_period`, `tce_duration`, `tce_depth`, `tce_time0bk`,
  and their errors
- **Signal quality (MES-style):** `tce_model_snr`, `tce_mesmad`, `tce_maxmes`, `tce_minmes`
- **Catalog stellar/planet quantities:** `tce_prad`, `tce_sma`, `tce_eqt`,
  `tce_steff`, `tce_sradius`, `tce_slogg`
- **Derived physics:** `planet_radius_est` (R★·√depth — this one separates real
  planets from grazing eclipsing binaries nicely), `stellar_mass_est` (from logg
  and R★), `semi_major_axis` (Kepler's third law), `insolation`,
  `depth_duration_ratio` (a transit-shape consistency check), and `snr_proxy`

SHAP says the MES signal-quality metrics carry most of the weight
(`tce_mesmad`, `tce_maxmes`, `snr_proxy`), with stellar properties second.

## Tests

```bash
python -m pytest -q
```

The suite covers ingest validation, split integrity, feature building, the
baseline, the model zoo, phase folding, light-curve dataset construction, the
pilot pipeline, error analysis, SHAP, the API, and the dashboard.

## Docker

```bash
docker compose up            # API + dashboard on port 8000
docker compose up --build    # after changing dependencies
```

The image deliberately ships only what serving needs — source, config, the
pinned registry, test features, the phase-view cache, and figures/metrics —
not the raw data or the training stack.

## Where outputs land

| Path | What's in it |
|---|---|
| `outputs/metrics/` | metrics JSON + markdown reports, SHAP rankings, slice report, discovery candidates, data-quality reports |
| `outputs/figures/` | ROC/PR curves, confusion matrices, SHAP plot, light-curve previews |
| `outputs/predictions/` | test-split predictions |
| `outputs/runs/<run_id>/` | `run_manifest.json` — git SHA, config hash, data hashes, metrics |
| `outputs/logs/` | structured JSONL run logs |
| `models/registry/<version>/` | immutable artifacts + `metadata.json` |

## Data sources

- NASA Exoplanet Archive — Kepler Q1–Q17 DR24 TCE table (the KOI catalog)
- Kepler long-cadence light curves — MAST, retrieved via `lightkurve`

## Roadmap

[README_UPGRADE.md](README_UPGRADE.md) tracks the v2 upgrade plan. The richer
features (U1), model zoo (U2), and interpretability/discovery work (U4) are
done. The CNN at scale (U3) is waiting on the bulk download. What's next is
MLOps hardening (CI/CD, experiment tracking, data versioning) and packaging.
[docs/ROADMAP.md](docs/ROADMAP.md) has the older phase-by-phase plan, most of
which has shipped.

## Honest limitations

- The CNN and fusion numbers are placeholders until the light-curve cache gets
  to thousands of TCEs. We'd rather say that than show a lucky 1.000 split.
- The tabular model inherits DR24's catalog quirks, including some depth-unit
  mixing we've documented in `outputs/metrics/`.
- Class imbalance (~18% PC) is handled with class weights rather than
  resampling.
- SHAP values explain the uncalibrated margin, not the calibrated probability.

**Intended use:** ranking TCEs for follow-up and demonstrating a full ML
lifecycle. This is not a replacement for human vetting — DV reports and
centroid checks still matter, and always will.
