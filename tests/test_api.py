"""Tests for the FastAPI serving layer and the model registry.

The tests build a hermetic registry version with small synthetic artifacts
(a HistGB fit on a few rows, a randomly initialized TceCNN, and a synthetic
fusion meta-model), so no real trained artifacts are required.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import joblib
import numpy as np
import pytest
import torch
from fastapi.testclient import TestClient
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from src.models.cnn import TceCNN
from src.serving import api as api_module
from src.serving.registry import build_version, list_versions, resolve_version

FEATURES_OK = {"tce_period": 12.5, "tce_duration": 3.2, "tce_depth": 500.0}


def _fit_tabular(path: Path) -> None:
    rng = np.random.default_rng(0)
    x = rng.random((60, 3)) * [100, 10, 5000]
    y = (x[:, 2] > 2500).astype(int)
    model = HistGradientBoostingClassifier(random_state=0, max_iter=10)
    model.fit(x, y)
    joblib.dump({"model": model, "feature_columns": ["tce_period", "tce_duration", "tce_depth"], "threshold": 0.5}, path)


def _fit_fusion(path: Path, cnn_path: Path) -> None:
    rng = np.random.default_rng(1)
    p_cnn, p_tab = rng.random(80), rng.random(80)
    y = (p_cnn + p_tab > 1.0).astype(int)
    meta = LogisticRegression().fit(np.column_stack([p_cnn, p_tab]), y)
    platt = LogisticRegression(C=1e3).fit(rng.random((80, 1)), y)
    tab = HistGradientBoostingClassifier(random_state=1, max_iter=10)
    tab.fit(rng.random((80, 3)), y)
    torch.save(
        {
            "meta_coefficients": {"cnn": float(meta.coef_[0][0]), "tabular": float(meta.coef_[0][1])},
            "meta_intercept": float(meta.intercept_[0]),
            "threshold": 0.5,
            "tab_model": tab,
            "platt": platt,
        },
        path,
    )
    cnn = TceCNN()
    torch.save(
        {"state_dict": cnn.state_dict(), "tab_stats": {"mean": [0.0, 0.0, 0.0], "std": [1.0, 1.0, 1.0]}, "best_epoch": 0},
        cnn_path,
    )


@pytest.fixture()
def registry(tmp_path: Path) -> Path:
    """A registry directory with one synthetic version."""
    staging = tmp_path / "staging"
    staging.mkdir()
    _fit_tabular(staging / "tabular.joblib")
    _fit_fusion(staging / "fusion_meta.pt", staging / "cnn_best.pt")
    metrics = tmp_path / "tabular_metrics.json"
    metrics.write_text(json.dumps({
        "feature_columns": ["tce_period", "tce_duration", "tce_depth"],
        "test": {"threshold": 0.5},
    }))
    registry_dir = tmp_path / "registry"
    build_version(
        registry_dir,
        artifact_sources={
            "tabular.joblib": staging / "tabular.joblib",
            "fusion_meta.pt": staging / "fusion_meta.pt",
            "cnn_best.pt": staging / "cnn_best.pt",
        },
        metric_sources={"tabular": metrics},
    )
    return registry_dir


@pytest.fixture()
def client(registry: Path) -> TestClient:
    api_module.REGISTRY_DIR = registry
    api_module.MODEL_VERSION = None
    with TestClient(api_module.create_app()) as test_client:
        yield test_client


def _phase_npz(seed: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    buf = io.BytesIO()
    np.savez(
        buf,
        global_flux=rng.random(2001).astype(np.float32),
        global_counts=np.ones(2001, dtype=np.int32),
        local_flux=rng.random(201).astype(np.float32),
        local_counts=np.ones(201, dtype=np.int32),
    )
    return buf.getvalue()


# --- registry ---


def test_build_version_writes_metadata_with_hashes(registry: Path) -> None:
    meta = json.loads((registry / list_versions(registry)[0]["version"] / "metadata.json").read_text())
    assert meta["artifacts"]["tabular.joblib"]["sha256"]
    assert meta["artifacts"]["tabular.joblib"]["sha256"] != meta["artifacts"]["fusion_meta.pt"]["sha256"]
    assert meta["feature_columns"] == ["tce_period", "tce_duration", "tce_depth"]


def test_resolve_version_latest_and_explicit(registry: Path) -> None:
    version, directory = resolve_version(None, registry)
    assert directory.name == version
    again, _ = resolve_version(version, registry)
    assert again == version
    with pytest.raises(FileNotFoundError):
        resolve_version("nope", registry)


def test_build_version_skips_missing_artifacts(registry: Path, tmp_path: Path) -> None:
    empty = tmp_path / "only_tabular"
    empty.mkdir()
    (empty / "tabular.joblib").write_bytes((registry / list_versions(registry)[0]["version"] / "tabular.joblib").read_bytes())
    out = tmp_path / "reg2"
    meta = build_version(out, artifact_sources={"tabular.joblib": empty / "tabular.joblib"}, metric_sources={})
    assert sorted(meta["artifacts"]) == ["tabular.joblib"]


# --- API ---


def test_health_reports_loaded_version(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["model_version"]
    assert body["fusion_ready"] is True


def test_model_info_lists_artifacts_and_thresholds(client: TestClient) -> None:
    body = client.get("/model-info").json()
    assert body["feature_columns"] == ["tce_period", "tce_duration", "tce_depth"]
    assert body["thresholds"]["tabular"] == 0.5
    assert sorted(body["artifacts"]) == ["cnn_best.pt", "fusion_meta.pt", "tabular.joblib"]


def test_predict_returns_valid_probability(client: TestClient) -> None:
    body = client.post("/predict", json=FEATURES_OK).json()
    assert 0.0 <= body["probability"] <= 1.0
    assert body["predicted_label"] in (0, 1)
    assert body["verdict"] in ("planet_candidate", "not_transit_like_or_fp")
    assert body["threshold"] == 0.5
    assert body["latency_ms"] >= 0


def test_predict_accepts_negative_model_scale_features(client: TestClient) -> None:
    """Standardized features are legitimately negative and must be accepted."""
    body = client.post("/predict", json={"tce_period": -0.31, "tce_duration": -0.79, "tce_depth": -0.20}).json()
    assert 0.0 <= body["probability"] <= 1.0


def test_predict_rejects_non_finite_and_non_numeric(client: TestClient) -> None:
    assert client.post("/predict", json={**FEATURES_OK, "tce_period": "abc"}).status_code == 422
    body = b'{"tce_period": 1.0, "tce_duration": 1.0, "tce_depth": Infinity}'
    assert client.post("/predict", content=body).status_code == 422


def test_predict_batch_matches_single_predictions(client: TestClient) -> None:
    items = [FEATURES_OK, {**FEATURES_OK, "tce_depth": 4000.0}]
    batch = client.post("/predict/batch", json={"items": items}).json()
    assert [row["index"] for row in batch] == [0, 1]
    single = client.post("/predict", json=items[1]).json()
    assert batch[1]["probability"] == pytest.approx(single["probability"])


def test_predict_batch_rejects_empty_items(client: TestClient) -> None:
    assert client.post("/predict/batch", json={"items": []}).status_code == 422


def test_predict_lightcurve_scores_npz(client: TestClient) -> None:
    response = client.post(
        "/predict/lightcurve",
        params=FEATURES_OK,
        content=_phase_npz(),
    )
    assert response.status_code == 200
    body = response.json()
    assert 0.0 <= body["probability"] <= 1.0
    assert body["predicted_label"] in (0, 1)


def test_predict_lightcurve_rejects_bad_inputs(client: TestClient) -> None:
    assert client.post("/predict/lightcurve", params={"tce_period": 1.0}, content=_phase_npz()).status_code == 422
    assert client.post("/predict/lightcurve", params=FEATURES_OK, content=b"not-npz").status_code == 422
    assert client.post("/predict/lightcurve", params=FEATURES_OK).status_code == 422


def test_tabular_and_fusion_agree_on_direction(client: TestClient) -> None:
    """A deep, obvious transit should score higher than a shallow one."""
    strong = client.post("/predict", json={**FEATURES_OK, "tce_depth": 5000.0}).json()
    weak = client.post("/predict", json={**FEATURES_OK, "tce_depth": 50.0}).json()
    assert strong["probability"] >= weak["probability"]
