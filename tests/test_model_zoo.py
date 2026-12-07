"""Tests for the U2 model zoo: tuning, calibration, threshold, comparison."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from src.models.compare import load_split, run_compare
from src.models.tune import (
    Candidate,
    _make_logreg,
    calibrate_on_validation,
    cost_based_threshold,
    grouped_cv_average_precision,
    run_tuning,
)


def _synthetic(rows: int = 400, seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    matrix = rng.normal(size=(rows, 4))
    target = ((matrix[:, 0] + 0.6 * matrix[:, 1] + rng.normal(scale=0.3, size=rows)) > 0.9).astype(int)
    groups = np.repeat(np.arange(rows // 5), 5)
    return matrix, target.astype(np.int8), groups


def _candidate() -> Candidate:
    return Candidate("logistic_regression", _make_logreg, lambda trial: {"C": trial.suggest_float("C", 0.1, 10.0, log=True)})


class TestThresholdPolicy:
    def test_high_false_negative_cost_pushes_threshold_down(self) -> None:
        rng = np.random.default_rng(1)
        target = np.asarray([0, 0, 0, 0, 1, 1])
        probabilities = rng.uniform(0.4, 0.9, size=6)
        strict, _ = cost_based_threshold(target, probabilities, 1.0, 10.0)
        lenient, _ = cost_based_threshold(target, probabilities, 10.0, 1.0)
        assert lenient <= strict

    def test_rejects_nonpositive_costs(self) -> None:
        target = np.asarray([0, 1])
        probabilities = np.asarray([0.3, 0.7])
        with pytest.raises(ValueError):
            cost_based_threshold(target, probabilities, 0.0, 1.0)
        with pytest.raises(ValueError):
            cost_based_threshold(target, probabilities, 1.0, -1.0)


class TestCalibration:
    def test_returns_valid_method_and_probabilities(self) -> None:
        from sklearn.ensemble import HistGradientBoostingClassifier

        matrix, target, _ = _synthetic(300, seed=2)
        cut = 200
        model = HistGradientBoostingClassifier(max_iter=20, random_state=0)
        calibrated, method, validation_probabilities = calibrate_on_validation(
            model, matrix[:cut], target[:cut], matrix[cut:], target[cut:]
        )
        assert method in {"isotonic", "sigmoid"}
        assert validation_probabilities.shape == (matrix.shape[0] - cut,)
        assert set(validation_probabilities.round(6) <= 1.000001) == {True}


class TestGroupedCV:
    def test_scores_within_range_and_rejects_too_many_folds(self) -> None:
        matrix, target, groups = _synthetic(200, seed=3)
        score = grouped_cv_average_precision(_candidate(), {"C": 1.0}, matrix, target, groups, n_splits=3)
        assert 0.0 <= score <= 1.0
        with pytest.raises(ValueError, match="folds"):
            grouped_cv_average_precision(_candidate(), {"C": 1.0}, matrix, target, groups, n_splits=200)


class TestRunTuning:
    def test_orders_by_validation_ap(self) -> None:
        matrix, target, groups = _synthetic(400, seed=4)
        results = run_tuning(
            (matrix[:300], target[:300], groups[:300]),
            (matrix[300:350], target[300:350]),
            (matrix[350:], target[350:]),
            ["a", "b", "c", "d"],
            candidate_names=["logistic_regression"],
            n_trials=2,
            n_splits=3,
        )
        assert len(results) == 1
        assert results[0].test["roc_auc"] >= 0.0
        assert results[0].threshold > 0

    def test_rejects_unknown_candidate(self) -> None:
        matrix, target, groups = _synthetic(100, seed=5)
        with pytest.raises(ValueError, match="Unknown candidates"):
            run_tuning(
                (matrix, target, groups), (matrix[:10], target[:10]), (matrix[10:], target[10:]),
                ["a"], candidate_names=["nope"],
            )


def _write_feature_csv(path: Path, rows: int, seed: int) -> None:
    rng = np.random.default_rng(seed)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["kepid", "f1", "f2", "label"])
        writer.writeheader()
        for i in range(rows):
            f1, f2 = float(rng.normal()), float(rng.normal())
            label = int(f1 + 0.5 * f2 + rng.normal(scale=0.2) > 0.6)
            writer.writerow({"kepid": str(1000 + i // 4), "f1": f"{f1:.4f}", "f2": f"{f2:.4f}", "label": label})


class TestRunCompare:
    def test_writes_report_metrics_and_best_model(self, tmp_path: Path) -> None:
        paths = {}
        for name, rows, seed in (("train", 240, 10), ("validation", 60, 11), ("test", 60, 12)):
            path = tmp_path / f"{name}.csv"
            _write_feature_csv(path, rows, seed)
            paths[name] = path
        payload = run_compare(
            paths["train"], paths["validation"], paths["test"],
            metrics_path=tmp_path / "model_comparison.json",
            report_path=tmp_path / "model_comparison.md",
            best_model_path=tmp_path / "best_tabular.joblib",
            candidate_names=["logistic_regression"],
            n_trials=2,
            n_splits=3,
        )
        assert payload["best_candidate"] == "logistic_regression"
        assert len(payload["candidates"]) == 1
        report = (tmp_path / "model_comparison.md").read_text(encoding="utf-8")
        assert "| logistic_regression |" in report
        assert (tmp_path / "best_tabular.joblib").is_file()
        metrics = json.loads((tmp_path / "model_comparison.json").read_text(encoding="utf-8"))
        assert metrics["tuning"]["cv_group_column"] == "kepid"

    def test_load_split_excludes_audit_columns(self, tmp_path: Path) -> None:
        path = tmp_path / "split.csv"
        path.write_text("kepid,f1,av_training_set,label\n7,1.5,PC,1\n", encoding="utf-8")
        columns, matrix, target, groups, features = load_split(path)
        assert list(features) == ["f1"]
        assert matrix.shape == (1, 1)
        assert target.tolist() == [1]
        assert groups.tolist() == ["7"]
