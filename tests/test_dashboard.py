"""Tests for the dashboard endpoints (explore table, light-curve plot data)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.serving import api as api_module
from src.serving import dashboard
from src.serving.dashboard import build_explore_table, load_lc_index


@pytest.fixture()
def explore_data(tmp_path: Path) -> tuple[Path, Path]:
    """Matching tiny features + predictions CSVs (same row order and kepids)."""
    features = tmp_path / "test.csv"
    predictions = tmp_path / "test_predictions.csv"
    rows = [
        ("111", 1.0, 2.0, 3.0, "PC", 1, 0.9),
        ("222", -0.5, 0.1, -1.0, "AFP", 0, 0.2),
        ("333", 0.2, 0.0, 1.0, "AFP", 0, 0.6),
    ]
    with features.open("w", encoding="utf-8", newline="") as dest:
        writer = csv.writer(dest)
        writer.writerow(["kepid", "tce_period", "tce_duration", "tce_depth", "av_training_set", "label"])
        for r in rows:
            writer.writerow([r[0], r[1], r[2], r[3], r[4], r[5]])
    with predictions.open("w", encoding="utf-8", newline="") as dest:
        writer = csv.writer(dest)
        writer.writerow(["kepid", "label", "predicted_probability", "predicted_label"])
        for r in rows:
            writer.writerow([r[0], r[5], r[6], int(r[6] >= 0.5)])
    return features, predictions


def _write_lc_cache(tmp_path: Path, kepid: str = "111") -> Path:
    """One synthetic npz + index.jsonl."""
    view_dir = tmp_path / "lc_views" / "test"
    view_dir.mkdir(parents=True)
    npz_path = view_dir / "sample.npz"
    rng = np.random.default_rng(0)
    np.savez(
        npz_path,
        global_flux=rng.random(2001).astype(np.float32),
        global_counts=np.ones(2001, dtype=np.int32),
        local_flux=rng.random(201).astype(np.float32),
        local_counts=np.ones(201, dtype=np.int32),
    )
    index = tmp_path / "index.jsonl"
    index.write_text(
        json.dumps({
            "sample_id": f"s:{kepid}:1",
            "kepid": kepid,
            "label": 1,
            "split": "test",
            "array_path": str(npz_path),
            "tce_period": 3.1,
            "tce_duration": 2.0,
            "tce_depth": 900.0,
        }) + "\n",
        encoding="utf-8",
    )
    return index


def test_build_explore_table_joins_by_row(explore_data: Path) -> None:
    features, predictions = explore_data
    rows = build_explore_table(features, predictions)
    assert len(rows) == 3
    assert rows[0]["kepid"] == "111"
    assert rows[0]["band"] == 3  # 0.9
    assert rows[1]["correct"] is True
    assert rows[2]["correct"] is False  # 0.6 >= 0.5 predicted PC, true FP


def test_build_explore_table_fails_closed_on_mismatch(explore_data: Path, tmp_path: Path) -> None:
    features, predictions = explore_data
    truncated = tmp_path / "short.csv"
    lines = predictions.read_text().splitlines()
    truncated.write_text("\n".join(lines[:-1]) + "\n")
    with pytest.raises(ValueError, match="row counts differ"):
        build_explore_table(features, truncated)


def test_load_lc_index_normalizes_paths(tmp_path: Path) -> None:
    index = _write_lc_cache(tmp_path)
    rows = load_lc_index(index)
    assert list(rows) == ["s:111:1"]
    assert Path(rows["s:111:1"]["array_path"]).is_file()


@pytest.fixture()
def client(explore_data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    features, predictions = explore_data
    lc_index = _write_lc_cache(tmp_path)
    monkeypatch.setattr(dashboard, "FEATURES_CSV", features)
    monkeypatch.setattr(dashboard, "PREDICTIONS_CSV", predictions)
    monkeypatch.setattr(dashboard, "LC_INDEX", lc_index)
    monkeypatch.setattr(dashboard, "FIGURES_DIR", tmp_path / "figures")
    monkeypatch.setattr(dashboard, "MODEL_COMPARISON_JSON", tmp_path / "model_comparison.json")
    monkeypatch.setattr(dashboard, "_cache", {})
    monkeypatch.setattr(api_module, "FIGURES_DIR", tmp_path / "figures")
    # api_module.DASHBOARD_DIR stays the real static folder.
    with TestClient(api_module.create_app()) as test_client:
        yield test_client


def test_explore_summary_counts(client: TestClient) -> None:
    body = client.get("/explore/summary").json()
    assert body["total"] == 3
    assert body["true_planets"] == 1
    assert body["bands"][3]["count"] == 1
    assert body["with_lightcurve"] == 1


def test_explore_rows_filter_and_pagination(client: TestClient) -> None:
    all_rows = client.get("/explore/rows").json()
    assert all_rows["total_filtered"] == 3
    assert all_rows["rows"][0]["sample_id"] == "s:111:1"
    band3 = client.get("/explore/rows", params={"band": 3}).json()
    assert [r["kepid"] for r in band3["rows"]] == ["111"]
    errors = client.get("/explore/rows", params={"correct": "false"}).json()
    assert [r["kepid"] for r in errors["rows"]] == ["333"]
    paged = client.get("/explore/rows", params={"page": 1, "page_size_ignored": True})
    assert paged.status_code == 200
    assert paged.json()["rows"] == []


def test_explore_rows_rejects_bad_band(client: TestClient) -> None:
    assert client.get("/explore/rows", params={"band": 9}).status_code == 422


def test_explore_lightcurve_returns_downsampled_views(client: TestClient) -> None:
    body = client.get("/explore/lightcurve/111").json()
    assert body["kepid"] == "111"
    assert len(body["views"]["global"]["flux"]) <= 401
    assert body["views"]["global"]["n_bins"] == 2001
    assert body["views"]["local"]["n_bins"] == 201
    assert all(v is None or 0.0 <= v <= 1.0 for v in body["views"]["global"]["flux"])


def test_explore_lightcurve_404_for_unknown_kepid(client: TestClient) -> None:
    response = client.get("/explore/lightcurve/999999")
    assert response.status_code == 404
    assert "No cached light curve" in response.json()["detail"]
    assert "fetch" in response.json()["detail"]


def test_dashboard_info_reports_version(client: TestClient) -> None:
    body = client.get("/dashboard-info").json()
    assert body["model_version"]
    assert isinstance(body["figures"], list)


def test_model_comparison_endpoint(client: TestClient, tmp_path: Path) -> None:
    """Absent file -> available=False; valid file -> table payload."""
    body = client.get("/model-comparison").json()
    assert body == {"available": False, "candidates": []}
    comparison = tmp_path / "model_comparison.json"
    comparison.write_text(json.dumps({
        "best_candidate": "lightgbm",
        "feature_columns": ["a", "b"],
        "tuning": {"n_trials": 2, "cv_folds": 3, "cv_group_column": "kepid"},
        "threshold_policy": {"cost_false_negative": 5.0, "cost_false_positive": 1.0},
        "candidates": [{
            "name": "lightgbm",
            "calibration_method": "isotonic",
            "threshold": 0.5,
            "validation": {"average_precision": 0.9},
            "test": {"average_precision": 0.88, "roc_auc": 0.95, "brier": 0.1},
            "predict_latency_ms_per_1k": 12.0,
        }],
    }), encoding="utf-8")
    body = client.get("/model-comparison").json()
    assert body["available"] is True
    assert body["best_candidate"] == "lightgbm"
    assert body["candidates"][0]["test"]["average_precision"] == 0.88


def test_dashboard_static_pages_served(client: TestClient) -> None:
    for page in ("index.html", "explore.html", "model.html", "about.html"):
        response = client.get(f"/dashboard/{page}")
        assert response.status_code == 200
        assert b"<html" in response.content.lower()
    assert client.get("/dashboard/style.css").status_code == 200
    assert client.get("/dashboard/app.js").status_code == 200
