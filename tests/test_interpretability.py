"""Tests for U4 interpretability: SHAP explainers, slice analysis, discovery."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import joblib
import numpy as np
import pytest
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.frozen import FrozenEstimator

from src.evaluation.discovery import run_discovery
from src.evaluation.explain import ShapExplainer, load_model_bundle, run_explain
from src.evaluation.slice_analysis import run_slice_analysis

COLUMNS = ["tce_period", "tce_duration", "tce_depth", "snr_proxy"]


def _fit_bundle(path: Path) -> HistGradientBoostingClassifier:
    rng = np.random.default_rng(0)
    x = rng.normal(size=(200, len(COLUMNS)))
    y = ((x[:, 0] + x[:, 3]) > 0.5).astype(int)
    model = HistGradientBoostingClassifier(max_iter=20, random_state=0).fit(x, y)
    joblib.dump({"model": model, "feature_columns": COLUMNS, "threshold": 0.5}, path)
    return model


class TestShapExplainer:
    def test_explain_row_returns_top_drivers(self, tmp_path: Path) -> None:
        model = _fit_bundle(tmp_path / "bundle.joblib")
        explainer = ShapExplainer(model, COLUMNS)
        drivers = explainer.explain_row({"tce_period": 1.5, "tce_duration": 0.0, "tce_depth": 0.2, "snr_proxy": 2.0})
        assert len(drivers) == 3
        assert all(d["feature"] in COLUMNS for d in drivers)
        assert all(d["direction"] in {"toward_planet", "toward_false_positive"} for d in drivers)

    def test_global_importance_ranking(self, tmp_path: Path) -> None:
        model = _fit_bundle(tmp_path / "bundle.joblib")
        explainer = ShapExplainer(model, COLUMNS)
        report = explainer.global_importance(np.random.default_rng(1).normal(size=(50, 4)))
        assert len(report["ranking"]) == 4
        values = [item["mean_abs_shap"] for item in report["ranking"]]
        assert values == sorted(values, reverse=True)

    def test_unwraps_calibrated_model(self, tmp_path: Path) -> None:
        model = _fit_bundle(tmp_path / "bundle.joblib")
        calibrated = CalibratedClassifierCV(FrozenEstimator(model), method="sigmoid")
        calibrated.fit(np.random.default_rng(2).normal(size=(20, 4)), np.array([0, 1] * 10))
        explainer = ShapExplainer(calibrated, COLUMNS)
        assert explainer.explain_row({c: 0.1 for c in COLUMNS})

    def test_run_explain_writes_report_and_figure(self, tmp_path: Path) -> None:
        _fit_bundle(tmp_path / "bundle.joblib")
        features = tmp_path / "validation.csv"
        rng = np.random.default_rng(3)
        with features.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["kepid", *COLUMNS, "label"])
            writer.writeheader()
            for i in range(30):
                writer.writerow({
                    "kepid": str(i),
                    **{c: f"{rng.normal():.4f}" for c in COLUMNS},
                    "label": str(i % 2),
                })
        report = run_explain(
            bundle_path=tmp_path / "bundle.joblib",
            features_path=features,
            json_path=tmp_path / "shap.json",
            figure_path=tmp_path / "shap.png",
        )
        assert (tmp_path / "shap.json").is_file()
        assert (tmp_path / "shap.png").is_file()
        assert report["ranking"][0]["feature"] in COLUMNS


class TestSliceAnalysis:
    def _write_split(self, path: Path, rows: int = 40) -> None:
        rng = np.random.default_rng(4)
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["kepid", "tce_period", "tce_depth", "tce_sradius", "label"])
            writer.writeheader()
            for i in range(rows):
                writer.writerow({
                    "kepid": str(1000 + i),
                    "tce_period": f"{rng.uniform(0.5, 200):.4f}",
                    "tce_depth": f"{rng.uniform(50, 20000):.2f}",
                    "tce_sradius": f"{rng.uniform(0.5, 4):.3f}",
                    "label": str(int(i % 4 == 0)),
                })

    def test_bins_and_metrics(self, tmp_path: Path) -> None:
        self._write_split(tmp_path / "test.csv")
        predictions = tmp_path / "predictions.csv"
        rng = np.random.default_rng(5)
        with predictions.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["kepid", "label", "predicted_probability", "predicted_label"])
            writer.writeheader()
            for i in range(40):
                p = rng.random()
                writer.writerow({"kepid": str(1000 + i), "label": str(int(i % 4 == 0)),
                                 "predicted_probability": f"{p:.4f}", "predicted_label": str(p >= 0.5)})
        metrics = tmp_path / "baseline_metrics.json"
        metrics.write_text(json.dumps({"test": {"threshold": 0.5}}), encoding="utf-8")
        report = run_slice_analysis(
            splits_dir=tmp_path,
            predictions_path=predictions,
            json_path=tmp_path / "slice.json",
            md_path=tmp_path / "slice.md",
        )
        assert set(report["slices"]) == set(
            ["orbital_period_days", "transit_depth_ppm", "stellar_radius_rsun"]
        )
        total = sum(m["rows"] for m in report["slices"]["orbital_period_days"].values())
        assert total == 40
        assert (tmp_path / "slice.md").is_file()

    def test_fails_closed_on_row_mismatch(self, tmp_path: Path) -> None:
        self._write_split(tmp_path / "test.csv")
        predictions = tmp_path / "predictions.csv"
        predictions.write_text("kepid,label,predicted_probability,predicted_label\n1,0,0.5,0\n", encoding="utf-8")
        with pytest.raises(ValueError, match="prediction rows"):
            run_slice_analysis(
                splits_dir=tmp_path, predictions_path=predictions,
                json_path=tmp_path / "s.json", md_path=tmp_path / "s.md",
            )


class TestDiscovery:
    def test_scores_unvetted_rows(self, tmp_path: Path) -> None:
        model = _fit_bundle(tmp_path / "bundle.joblib")
        raw = tmp_path / "raw.csv"
        with raw.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "kepid", "tce_period", "tce_duration", "tce_depth", "tce_prad", "tce_eqt", "av_training_set"])
            writer.writeheader()
            for i in range(20):
                writer.writerow({
                    "kepid": str(5000 + i), "tce_period": f"{2.0 + i:.3f}",
                    "tce_duration": "3.0", "tce_depth": f"{500 + i:.1f}",
                    "tce_prad": "1.5", "tce_eqt": "500", "av_training_set": "UNK",
                })
            writer.writerow({
                "kepid": "9999", "tce_period": "5.0", "tce_duration": "3.0",
                "tce_depth": "800", "tce_prad": "2.0", "tce_eqt": "500",
                "av_training_set": "PC",
            })
        report_json = tmp_path / "feature_report.json"
        report_json.write_text(json.dumps({
            "feature_columns": COLUMNS,
            "preprocessing": {
                "imputation": "median",
                "imputer_statistics": {c: 0.0 for c in COLUMNS},
                "scaler_mean": {c: 0.0 for c in COLUMNS},
                "scaler_scale": {c: 1.0 for c in COLUMNS},
            },
        }), encoding="utf-8")
        report = run_discovery(
            raw_path=raw,
            feature_report_path=report_json,
            bundle_path=tmp_path / "bundle.joblib",
            csv_path=tmp_path / "discovery.csv",
            md_path=tmp_path / "discovery.md",
            top_n=10,
        )
        assert report["unvetted_rows"] == 20  # the PC row is excluded
        assert len(report["candidates"]) == 10
        probs = [c["probability"] for c in report["candidates"]]
        assert probs == sorted(probs, reverse=True)
        assert (tmp_path / "discovery.md").is_file()
        assert model is not None  # bundle sanity

    def test_no_unvetted_rows_raises(self, tmp_path: Path) -> None:
        raw = tmp_path / "raw.csv"
        raw.write_text("kepid,tce_period,tce_duration,tce_depth,tce_prad,tce_eqt,av_training_set\n1,5,3,500,1.5,500,PC\n", encoding="utf-8")
        with pytest.raises(ValueError, match="unvetted"):
            run_discovery(
                raw_path=raw,
                feature_report_path=tmp_path / "r.json",
                bundle_path=tmp_path / "b.joblib",
                csv_path=tmp_path / "d.csv",
                md_path=tmp_path / "d.md",
            )
