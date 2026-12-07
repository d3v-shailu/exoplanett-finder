"""FastAPI prediction service over the pinned model registry.

Endpoints:
- ``GET  /health``             - liveness + loaded model version
- ``GET  /model-info``         - metadata of the pinned version
- ``POST /predict``            - one tabular TCE (period/duration/depth)
- ``POST /predict/batch``      - a list of tabular TCEs
- ``POST /predict/lightcurve`` - npz phase views -> fusion (CNN + tabular) score

The served version is pinned at startup via ``EXO_MODEL_VERSION``
(default: latest registered version) inside ``EXO_REGISTRY_DIR``
(default: ``models/registry``).

Run locally::

    uvicorn src.serving.api:app --reload
"""

from __future__ import annotations

import io
import json
import logging
import math
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from src.models.cnn import TceCNN
from src.models.lc_dataset import GLOBAL_BINS, LOCAL_BINS, _normalize_view, tab_vector
from src.serving.dashboard import FIGURES_DIR, router as dashboard_router
from src.serving.registry import resolve_version

LOGGER = logging.getLogger("exoplanet.api")

REGISTRY_DIR = Path(os.environ.get("EXO_REGISTRY_DIR", "models/registry"))
MODEL_VERSION = os.environ.get("EXO_MODEL_VERSION")  # None -> latest

TAB_FEATURES = ("tce_period", "tce_duration", "tce_depth")


class TceFeatures(BaseModel):
    """Tabular TCE features on the model scale (standardized, may be negative)."""

    tce_period: float = Field(description="Orbital period, model scale (standardized)")
    tce_duration: float = Field(description="Transit duration, model scale (standardized)")
    tce_depth: float = Field(description="Transit depth, model scale (standardized)")
    tce_time0bk: float = 0.0
    tce_period_err: float = 0.0
    tce_duration_err: float = 0.0
    tce_depth_err: float = 0.0
    tce_model_snr: float = 0.0
    tce_mesmad: float = 0.0
    tce_maxmes: float = 0.0
    tce_minmes: float = 0.0
    tce_prad: float = 0.0
    tce_sma: float = 0.0
    tce_eqt: float = 0.0
    tce_steff: float = 0.0
    tce_sradius: float = 0.0
    tce_slogg: float = 0.0
    planet_radius_est: float = 0.0
    stellar_mass_est: float = 0.0
    semi_major_axis: float = 0.0
    insolation: float = 0.0
    depth_duration_ratio: float = 0.0
    snr_proxy: float = 0.0

    @field_validator("*", mode="after")
    @classmethod
    def finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("value must be finite")
        return v


class BatchRequest(BaseModel):
    items: list[TceFeatures] = Field(min_length=1, max_length=1000)


class Driver(BaseModel):
    """One SHAP driver of a single prediction (U4 explainability)."""

    feature: str
    shap_value: float
    direction: str


class Prediction(BaseModel):
    probability: float
    predicted_label: int
    verdict: str
    threshold: float
    model_version: str
    latency_ms: float
    drivers: list[Driver] | None = None


class BatchPrediction(Prediction):
    index: int


class ModelBundle:
    """Artifacts of one registry version, loaded once at startup."""

    def __init__(self, version: str, directory: Path) -> None:
        metadata = json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
        self.version = version
        self.metadata = metadata
        self.feature_columns: list[str] = metadata.get("feature_columns") or list(TAB_FEATURES)
        self.thresholds: dict[str, Any] = metadata.get("thresholds", {})

        self.tabular = None
        self.tabular_threshold = 0.5
        self.explainer: Any = None
        if (directory / "tabular.joblib").is_file():
            bundle = joblib.load(directory / "tabular.joblib")
            self.tabular = bundle["model"]
            self.tabular_threshold = float(bundle.get("threshold", 0.5))
            self.feature_columns = list(bundle.get("feature_columns", self.feature_columns))
            try:
                from src.evaluation.explain import ShapExplainer

                self.explainer = ShapExplainer(self.tabular, self.feature_columns)
            except Exception as error:  # noqa: BLE001 - explainability is optional at serving time
                LOGGER.warning("SHAP explainer unavailable: %s", error)

        self.fusion_ready = False
        self.cnn: TceCNN | None = None
        self.tab_stats: dict[str, list[float]] | None = None
        self.fusion_meta: dict[str, Any] | None = None
        if (directory / "fusion_meta.pt").is_file() and (directory / "cnn_best.pt").is_file():
            device = torch.device("cpu")
            try:
                ckpt = torch.load(directory / "cnn_best.pt", map_location=device, weights_only=False)
                cnn = TceCNN()
                cnn.load_state_dict(ckpt["state_dict"])
                cnn.eval()
                self.cnn = cnn
                self.tab_stats = ckpt["tab_stats"]
                self.fusion_meta = torch.load(
                    directory / "fusion_meta.pt", map_location=device, weights_only=False
                )
                self.fusion_ready = True
            except (RuntimeError, KeyError) as error:
                # Architecture or bundle mismatch: serve tabular only, never crash startup.
                LOGGER.warning("Fusion artifacts incompatible, serving tabular only: %s", error)

    @property
    def fusion_threshold(self) -> float:
        return float(self.thresholds.get("fusion") or self.fusion_meta.get("threshold", 0.5))

    def predict_tabular(self, features: TceFeatures) -> tuple[float, float]:
        """Return (probability, threshold) for one tabular TCE."""
        if self.tabular is None:
            raise HTTPException(status_code=503, detail="No tabular model in this registry version")
        matrix = np.array([[getattr(features, f) for f in self.feature_columns]], dtype=float)
        probability = float(self.tabular.predict_proba(matrix)[0, 1])
        return probability, self.tabular_threshold

    def predict_fusion_from_views(
        self,
        global_flux: np.ndarray,
        global_counts: np.ndarray,
        local_flux: np.ndarray,
        local_counts: np.ndarray,
        features: TceFeatures,
    ) -> tuple[float, float]:
        """Return (calibrated fusion probability, threshold) for one TCE."""
        if not self.fusion_ready or self.cnn is None or self.tab_stats is None:
            raise HTTPException(status_code=503, detail="Fusion artifacts not present in this registry version")
        glob = _normalize_view(global_flux, global_counts, GLOBAL_BINS)
        loc = _normalize_view(local_flux, local_counts, LOCAL_BINS)
        row = {f: getattr(features, f) for f in TAB_FEATURES}
        tab = tab_vector(row, self.tab_stats)
        with torch.no_grad():
            logit = self.cnn(
                torch.from_numpy(glob).unsqueeze(0).unsqueeze(0),
                torch.from_numpy(loc).unsqueeze(0).unsqueeze(0),
                torch.from_numpy(tab).unsqueeze(0),
            )
        p_cnn = float(torch.sigmoid(logit).item())

        if "meta" in self.fusion_meta:
            # Fusion v2 bundle: meta-model over [p_cnn, p_tab, 23 U1 features]
            tab_columns = list(self.fusion_meta.get("tab_feature_columns", []))
            tab_matrix = np.array([[getattr(features, f) for f in tab_columns]], dtype=np.float64)
            p_tab = float(self.fusion_meta["tab_model"].predict_proba(tab_matrix)[0, 1])
            meta_row = []
            for name in self.fusion_meta["meta_features"]:
                if name == "p_cnn":
                    meta_row.append(p_cnn)
                elif name == "p_tab_grouped_oof":
                    meta_row.append(p_tab)
                else:
                    meta_row.append(float(getattr(features, name)))
            p_cal = float(self.fusion_meta["meta"].predict_proba([meta_row])[0, 1])
            return p_cal, self.fusion_threshold

        # Legacy pilot bundle: logistic stacking of two probabilities
        tab_matrix = np.array([[getattr(features, f) for f in TAB_FEATURES]], dtype=np.float64)
        p_tab = float(self.fusion_meta["tab_model"].predict_proba(tab_matrix)[0, 1])

        coef = self.fusion_meta["meta_coefficients"]
        fused_logit = (
            self.fusion_meta["meta_intercept"]
            + coef["cnn"] * p_cnn
            + coef["tabular"] * p_tab
        )
        p_fused = float(1.0 / (1.0 + np.exp(-fused_logit)))
        eps = 1e-6
        clipped = min(max(p_fused, eps), 1 - eps)
        fused_logit_feature = float(np.log(clipped / (1 - clipped)))
        p_cal = float(
            self.fusion_meta["platt"].predict_proba([[fused_logit_feature]])[0, 1]
        )
        return p_cal, self.fusion_threshold


def _verdict(label: int) -> str:
    return "planet_candidate" if label == 1 else "not_transit_like_or_fp"


DASHBOARD_DIR = Path(__file__).parent / "dashboard_static"


def create_app() -> FastAPI:
    """App factory so tests can build isolated instances."""
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> Any:
        version, directory = resolve_version(MODEL_VERSION, REGISTRY_DIR)
        state["bundle"] = ModelBundle(version, directory)
        LOGGER.info("Loaded model version %s from %s", version, directory)
        yield

    app = FastAPI(
        title="Exoplanet Finder API",
        description="Classify Kepler TCEs as planet candidates vs false positives.",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def log_requests(request: Request, call_next):  # type: ignore[no-untyped-def]
        start = time.perf_counter()
        response = await call_next(request)
        LOGGER.info(
            json.dumps({
                "event": "request",
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": round((time.perf_counter() - start) * 1000, 2),
            })
        )
        return response

    @app.get("/health")
    def health() -> dict[str, Any]:
        bundle: ModelBundle | None = state.get("bundle")
        return {
            "status": "ok",
            "model_version": bundle.version if bundle else None,
            "fusion_ready": bundle.fusion_ready if bundle else False,
        }

    @app.get("/model-info")
    def model_info() -> dict[str, Any]:
        bundle: ModelBundle = state["bundle"]
        metrics = bundle.metadata.get("metrics", {})
        return {
            "version": bundle.version,
            "git_sha": bundle.metadata.get("git_sha"),
            "created_utc": bundle.metadata.get("created_utc"),
            "feature_columns": bundle.feature_columns,
            "thresholds": {
                "tabular": bundle.tabular_threshold,
                "fusion": bundle.fusion_threshold if bundle.fusion_ready else None,
            },
            "fusion_ready": bundle.fusion_ready,
            "test_metrics": {
                key: (m.get("test") or {})
                for key, m in metrics.items()
                if isinstance(m, dict)
            },
            "artifacts": sorted(bundle.metadata.get("artifacts", {})),
        }

    def _prediction_response(
        probability: float, threshold: float, latency_ms: float,
        features: TceFeatures | None = None,
    ) -> dict[str, Any]:
        label = int(probability >= threshold)
        response = {
            "probability": round(probability, 6),
            "predicted_label": label,
            "verdict": _verdict(label),
            "threshold": threshold,
            "model_version": state["bundle"].version,
            "latency_ms": round(latency_ms, 2),
        }
        bundle: ModelBundle = state["bundle"]
        if features is not None and bundle.explainer is not None:
            try:
                row = {f: getattr(features, f) for f in bundle.feature_columns}
                response["drivers"] = bundle.explainer.explain_row(row)
            except Exception as error:  # noqa: BLE001 - explanation must never break prediction
                LOGGER.warning("Driver explanation failed: %s", error)
        return response

    @app.post("/predict", response_model=Prediction)
    def predict(features: TceFeatures) -> dict[str, Any]:
        start = time.perf_counter()
        probability, threshold = state["bundle"].predict_tabular(features)
        return _prediction_response(
            probability, threshold, (time.perf_counter() - start) * 1000, features
        )

    @app.post("/predict/batch", response_model=list[BatchPrediction])
    def predict_batch(request: BatchRequest) -> list[dict[str, Any]]:
        start = time.perf_counter()
        bundle: ModelBundle = state["bundle"]
        if bundle.tabular is None:
            raise HTTPException(status_code=503, detail="No tabular model in this registry version")
        matrix = np.array(
            [[getattr(item, f) for f in bundle.feature_columns] for item in request.items],
            dtype=float,
        )
        probabilities = bundle.tabular.predict_proba(matrix)[:, 1]
        elapsed_ms = (time.perf_counter() - start) * 1000
        return [
            {
                "index": i,
                **_prediction_response(float(p), bundle.tabular_threshold, elapsed_ms / len(request.items)),
            }
            for i, p in enumerate(probabilities)
        ]

    @app.post("/predict/lightcurve", response_model=Prediction)
    async def predict_lightcurve(request: Request) -> dict[str, Any]:
        start = time.perf_counter()
        params = dict(request.query_params)
        try:
            features = TceFeatures(
                tce_period=float(params["tce_period"]),
                tce_duration=float(params["tce_duration"]),
                tce_depth=float(params["tce_depth"]),
            )
        except (KeyError, ValueError) as error:
            raise HTTPException(
                status_code=422,
                detail=f"Query parameters tce_period, tce_duration, tce_depth required: {error}",
            ) from error
        payload = await request.body()
        if not payload:
            raise HTTPException(status_code=422, detail="Request body must be a phase-view .npz file")
        try:
            data = np.load(io.BytesIO(payload))
            probability, threshold = state["bundle"].predict_fusion_from_views(
                data["global_flux"], data["global_counts"],
                data["local_flux"], data["local_counts"],
                features,
            )
        except HTTPException:
            raise
        except (KeyError, ValueError, OSError) as error:
            raise HTTPException(
                status_code=422, detail=f"Invalid npz phase views: {error}"
            ) from error
        return _prediction_response(probability, threshold, (time.perf_counter() - start) * 1000)

    # --- dashboard ---
    app.include_router(dashboard_router, tags=["dashboard"])
    if FIGURES_DIR.is_dir():
        app.mount("/figures", StaticFiles(directory=FIGURES_DIR), name="figures")
    app.mount("/dashboard", StaticFiles(directory=DASHBOARD_DIR, html=True), name="dashboard")

    return app


app = create_app()
