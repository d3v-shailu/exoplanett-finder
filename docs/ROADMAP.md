# Exoplanet-Finder — Production Roadmap

Goal: turn the current research pipeline into a production-grade ML product
(Kepler TCE classifier + light-curve analysis + web dashboard) that stands out
on a resume: real MLOps, real serving, real UI, real evaluation discipline.

## Phase 0 — Stabilize the foundation (1–2 days)
- Finish/close out the in-flight light-curve validation pilot (step 6c canary) and archive its audit trail.
- Get `pytest` fully green; add a coverage report.
- Write a real `README.md` (problem, data, pipeline diagram, results, how to run).
- Fill `config.yaml` (paths, label mapping, model params, split seed) and make modules read from it instead of hardcoded defaults.
- Init git history with clean commits; add `.gitignore` entries for `data/raw`, `models/*.joblib`, caches.

**Exit criteria:** one command runs the full tabular pipeline end-to-end from raw CSV to metrics.

## Phase 1 — Pipeline hardening & orchestration (2–3 days)
- Single CLI entrypoint (`python -m exoplanet …` or a `Makefile` / `dvc`-style stage runner): ingest → split → features → train → evaluate → error analysis.
- Structured logging (JSON logs) and run manifests (git SHA, config hash, data hash) per run.
- Data validation gate: schema + drift checks (row counts, label prevalence, null rates) that fail the run loudly.
- Full-scale run on the complete DR24 catalog (not just the pilot), with per-star grouped splits verified.
- Reproducibility: pin dependencies (`requirements.txt` with versions / `pyproject.toml`), seed audit.

**Exit criteria:** `make pipeline` reproduces metrics bit-for-bit; a run manifest proves which data/config produced which model.

## Phase 2 — Model v2: light-curve deep learning (1–2 weeks)
- Scale the TCE light-curve dataset build (global view + local transit view, the Kepler/astro-net format) beyond the pilot to a few thousand TCEs.
- Train a small CNN (1D/2D on global+local views) in PyTorch; log with MLflow or a simple runs/ JSONL tracker.
- **Ensemble/fusion model:** CNN (light curve) + HistGB (tabular period/duration/depth) — this is the resume differentiator.
- Proper metrics: ROC-AUC, PR-AUC, calibrated probabilities (Platt/isotonic), optimized operating threshold with cost framing (missed planet vs. wasted follow-up).
- Error analysis by star magnitude, period, depth; confusion taxonomy (EBs vs. PC).
- Model comparison report: baseline vs. CNN vs. fusion, with honest single-test evaluation.

**Exit criteria:** a documented model card; fusion beats tabular baseline on held-out test.

## Phase 3 — Serving layer (3–5 days)
- FastAPI service: `POST /predict` (tabular TCE), `POST /predict/lightcurve` (npz or fetched KIC), `GET /health`, `GET /model-info`.
- Model registry convention: `models/registry/<version>/` with model + metadata + metrics; API loads a pinned version.
- Input validation (pydantic), latency logging, Dockerfile + docker-compose (api + dashboard).
- Batch endpoint: score a CSV of TCEs and return predictions.

**Exit criteria:** `docker compose up` serves predictions; `curl` examples in README.

## Phase 4 — Web dashboard (1 week)
- Stack: FastAPI backend + React (or server-rendered FastAPI templates if simpler) frontend.
- Pages:
  1. **Predict** — enter/ upload TCE parameters (or a KIC id) → probability, verdict, threshold slider, phase-folded light-curve plot for that TCE.
  2. **Explore** — browse the test set with predicted vs. true labels, filter by score band; click a star → its light curve and features.
  3. **Model** — metrics dashboard: ROC/PR curves, confusion matrix, calibration curve, feature importances, run manifest.
  4. **About/Data** — data provenance (NASA DR24), label definitions, leakage policy.
- Serve precomputed artifacts (figures, npz) statically; compute light-curve plots on demand with caching.

**Exit criteria:** a recruiter can open the dashboard and classify a TCE in under a minute.

## Phase 5 — MLOps & CI/CD (3–5 days)
- GitHub Actions: lint (ruff), type-check (mypy), pytest, Docker build; run pipeline smoke test on a tiny fixture dataset.
- Tests for the API layer (httpx/TestClient) and dashboard smoke tests.
- Deployment: free-tier hosting (Render / Railway / Hugging Face Spaces) with the Docker image; pinned model artifact.
- Monitoring: request logging, prediction distribution tracking, basic drift check endpoint.
- Optional: DVC for data/model versioning, pre-commit hooks.

**Exit criteria:** push to main → tests + build + deploy automatically; live URL.

## Phase 6 — Resume packaging (2–3 days)
- One-page architecture diagram (data → features → models → API → dashboard).
- Writeup: "Detecting exoplanet candidates from Kepler light curves: from leakage-safe baseline to CNN-fusion production service" — include honest metrics and the leakage/audit discipline story (that's the unique part).
- 60-second demo video/GIF of the dashboard.
- LinkedIn/GitHub pinned repo polish: badges, tags, releases.

## Order & dependencies
Phases 0–1 are prerequisites for everything. Phase 2 can run parallel to Phase 3
(API around the existing baseline first, swap in fusion model later). The
dashboard (Phase 4) can start against the baseline model API and gain the
light-curve view when Phase 2 lands.
