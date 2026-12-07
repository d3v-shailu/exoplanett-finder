"""Model-zoo tuning: Optuna search with star-grouped CV, calibration, and a
cost-based operating threshold.

Every candidate model is tuned with Optuna using GroupKFold splits on
``kepid`` (the same star never spans train/validation inside a fold). The
winning parameters are refit on the full training split, calibrated on the
validation split (isotonic vs. Platt, chosen by validation Brier score), and
the operating threshold minimizes an asymmetric cost function on validation
(missed planet vs. wasted follow-up). The test split is evaluated exactly
once, after the configuration is frozen.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import optuna
from optuna.samplers import TPESampler
from optuna.study import Study
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold



LOGGER = logging.getLogger(__name__)
optuna.logging.set_verbosity(optuna.logging.WARNING)

DEFAULT_CV_FOLDS = 5
DEFAULT_TRIALS = 20
DEFAULT_COST_FALSE_NEGATIVE = 5.0  # a missed planet (follow-up science lost)
DEFAULT_COST_FALSE_POSITIVE = 1.0  # a wasted follow-up observation
RANDOM_STATE = 42


# --- candidate factories -------------------------------------------------


def _make_histgb(params: Mapping[str, float | int]) -> Any:
    from sklearn.ensemble import HistGradientBoostingClassifier

    return HistGradientBoostingClassifier(random_state=RANDOM_STATE, **params)


def _make_xgboost(params: Mapping[str, float | int]) -> Any:
    from xgboost import XGBClassifier

    return XGBClassifier(
        random_state=RANDOM_STATE,
        tree_method="hist",
        eval_metric="logloss",
        n_jobs=1,
        **params,
    )


def _make_lightgbm(params: Mapping[str, float | int]) -> Any:
    from lightgbm import LGBMClassifier

    return LGBMClassifier(random_state=RANDOM_STATE, verbose=-1, n_jobs=1, **params)


def _make_logreg(params: Mapping[str, float | int]) -> Any:
    return LogisticRegression(max_iter=5000, random_state=RANDOM_STATE, **params)


@dataclass(frozen=True)
class Candidate:
    """One model in the comparison zoo."""

    name: str
    factory: Callable[[Mapping[str, float | int]], Any]
    search_space: Callable[[Any], Mapping[str, float | int]]  # trial -> params


def _space_histgb(trial: Any) -> dict[str, float | int]:
    return {
        "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.3, log=True),
        "max_iter": trial.suggest_int("max_iter", 100, 400, step=50),
        "max_leaf_nodes": trial.suggest_int("max_leaf_nodes", 15, 63, step=8),
        "l2_regularization": trial.suggest_float("l2_regularization", 1e-4, 10.0, log=True),
    }


def _space_xgboost(trial: Any) -> dict[str, float | int]:
    return {
        "n_estimators": trial.suggest_int("n_estimators", 100, 400, step=50),
        "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.3, log=True),
        "max_depth": trial.suggest_int("max_depth", 3, 10),
        "subsample": trial.suggest_float("subsample", 0.6, 1.0),
        "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0),
        "reg_lambda": trial.suggest_float("reg_lambda", 1e-4, 10.0, log=True),
    }


def _space_lightgbm(trial: Any) -> dict[str, float | int]:
    return {
        "n_estimators": trial.suggest_int("n_estimators", 100, 400, step=50),
        "learning_rate": trial.suggest_float("learning_rate", 0.02, 0.3, log=True),
        "num_leaves": trial.suggest_int("num_leaves", 15, 63, step=8),
        "min_child_samples": trial.suggest_int("min_child_samples", 5, 50),
        "subsample": trial.suggest_float("subsample", 0.6, 1.0),
        "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0),
        "reg_lambda": trial.suggest_float("reg_lambda", 1e-4, 10.0, log=True),
    }


def _space_logreg(trial: Any) -> dict[str, float | int]:
    return {"C": trial.suggest_float("C", 1e-3, 100.0, log=True)}


CANDIDATES: dict[str, Candidate] = {
    "hist_gradient_boosting": Candidate("hist_gradient_boosting", _make_histgb, _space_histgb),
    "xgboost": Candidate("xgboost", _make_xgboost, _space_xgboost),
    "lightgbm": Candidate("lightgbm", _make_lightgbm, _space_lightgbm),
    "logistic_regression": Candidate("logistic_regression", _make_logreg, _space_logreg),
}


# --- tuning primitives ---------------------------------------------------


def grouped_cv_average_precision(
    candidate: Candidate,
    params: Mapping[str, float | int],
    matrix: np.ndarray,
    target: np.ndarray,
    groups: np.ndarray,
    n_splits: int = DEFAULT_CV_FOLDS,
) -> float:
    """Mean validation AP across GroupKFold splits by star."""
    if n_splits < 2:
        raise ValueError("Grouped CV requires at least two folds")
    unique_groups = np.unique(groups)
    if n_splits > unique_groups.size:
        raise ValueError("More CV folds than distinct stars in the training split")
    splitter = GroupKFold(n_splits=n_splits)
    scores: list[float] = []
    for train_index, valid_index in splitter.split(matrix, target, groups):
        model = candidate.factory(params)
        model.fit(matrix[train_index], target[train_index])
        probabilities = model.predict_proba(matrix[valid_index])[:, 1]
        if len(np.unique(target[valid_index])) < 2:
            continue
        scores.append(average_precision_score(target[valid_index], probabilities))
    if not scores:
        raise ValueError("No CV fold contained both classes; cannot score candidate")
    return float(np.mean(scores))


def tune_candidate(
    candidate: Candidate,
    matrix: np.ndarray,
    target: np.ndarray,
    groups: np.ndarray,
    n_trials: int = DEFAULT_TRIALS,
    n_splits: int = DEFAULT_CV_FOLDS,
    seed: int = RANDOM_STATE,
) -> tuple[dict[str, float | int], Study]:
    """Optuna search maximizing grouped-CV average precision."""
    study = optuna.create_study(direction="maximize", sampler=TPESampler(seed=seed))

    def objective(trial: Any) -> float:
        params = candidate.search_space(trial)
        return grouped_cv_average_precision(
            candidate, params, matrix, target, groups, n_splits
        )

    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)
    return dict(study.best_trial.params), study


# --- calibration and threshold policy ------------------------------------


def calibrate_on_validation(
    model: Any,
    train_matrix: np.ndarray,
    train_target: np.ndarray,
    validation_matrix: np.ndarray,
    validation_target: np.ndarray,
) -> tuple[Any, str, np.ndarray]:
    """Fit the base model on train, then isotonic vs. Platt on validation.

    Returns the calibrated model, the chosen method, and calibrated validation
    probabilities. The method with the lower validation Brier score wins.
    """
    model.fit(train_matrix, train_target)
    raw_validation = model.predict_proba(validation_matrix)[:, 1]
    best: tuple[float, str, np.ndarray] | None = None
    for method in ("isotonic", "sigmoid"):
        calibrated = CalibratedClassifierCV(FrozenEstimator(model), method=method)
        calibrated.fit(validation_matrix, validation_target)
        probabilities = calibrated.predict_proba(validation_matrix)[:, 1]
        brier = float(brier_score_loss(validation_target, probabilities))
        LOGGER.info("Calibration %s: validation Brier=%.5f", method, brier)
        if best is None or brier < best[0]:
            best = (brier, method, probabilities)
    assert best is not None
    winning_model = CalibratedClassifierCV(FrozenEstimator(model), method=best[1])
    winning_model.fit(validation_matrix, validation_target)
    return winning_model, best[1], best[2]


def cost_based_threshold(
    validation_target: np.ndarray,
    validation_probabilities: np.ndarray,
    cost_false_negative: float = DEFAULT_COST_FALSE_NEGATIVE,
    cost_false_positive: float = DEFAULT_COST_FALSE_POSITIVE,
) -> tuple[float, dict[str, float]]:
    """Threshold minimizing expected asymmetric cost on validation.

    Returns the frozen threshold and a small policy report. A missed planet
    costs ``cost_false_negative``; a false follow-up costs
    ``cost_false_positive``.
    """
    if cost_false_negative <= 0 or cost_false_positive <= 0:
        raise ValueError("Costs must be positive")
    candidates = np.unique(np.round(validation_probabilities, 6))
    best_threshold, best_cost = 0.5, float("inf")
    for threshold in candidates:
        predictions = (validation_probabilities >= threshold).astype(int)
        false_negative = float(np.sum((validation_target == 1) & (predictions == 0)))
        false_positive = float(np.sum((validation_target == 0) & (predictions == 1)))
        cost = cost_false_negative * false_negative + cost_false_positive * false_positive
        if cost < best_cost:
            best_threshold, best_cost = float(threshold), cost
    positives = float(np.sum(validation_target == 1))
    negatives = float(np.sum(validation_target == 0))
    predictions = (validation_probabilities >= best_threshold).astype(int)
    policy = {
        "cost_false_negative": cost_false_negative,
        "cost_false_positive": cost_false_positive,
        "validation_expected_cost": best_cost,
        "validation_false_negatives": float(np.sum((validation_target == 1) & (predictions == 0))),
        "validation_false_positives": float(np.sum((validation_target == 0) & (predictions == 1))),
        "validation_positive_count": positives,
        "validation_negative_count": negatives,
    }
    return best_threshold, policy


# --- one-candidate end-to-end fit ----------------------------------------


@dataclass
class CandidateResult:
    """Everything the comparison table needs for one candidate."""

    name: str
    feature_columns: list[str]
    best_params: dict[str, float | int]
    calibration_method: str
    threshold: float
    threshold_policy: dict[str, float]
    validation: dict[str, float] = field(default_factory=dict)
    test: dict[str, float] = field(default_factory=dict)
    predict_latency_ms_per_1k: float = 0.0
    model: Any = None


def evaluate_candidate(
    candidate: Candidate,
    train: tuple[np.ndarray, np.ndarray, np.ndarray],
    validation: tuple[np.ndarray, np.ndarray],
    test: tuple[np.ndarray, np.ndarray],
    feature_columns: Sequence[str],
    n_trials: int = DEFAULT_TRIALS,
    n_splits: int = DEFAULT_CV_FOLDS,
    cost_false_negative: float = DEFAULT_COST_FALSE_NEGATIVE,
    cost_false_positive: float = DEFAULT_COST_FALSE_POSITIVE,
) -> CandidateResult:
    """Tune, fit, calibrate, threshold-freeze, and score one candidate."""
    from src.models.baseline import calculate_metrics

    train_matrix, train_target, train_groups = train
    validation_matrix, validation_target = validation
    test_matrix, test_target = test

    params, _study = tune_candidate(
        candidate, train_matrix, train_target, train_groups, n_trials, n_splits
    )
    LOGGER.info("%s best params: %s", candidate.name, params)
    base_model = candidate.factory(params)
    calibrated_model, method, calibrated_validation = calibrate_on_validation(
        base_model, train_matrix, train_target, validation_matrix, validation_target
    )
    threshold, policy = cost_based_threshold(
        validation_target,
        calibrated_validation,
        cost_false_negative,
        cost_false_positive,
    )
    validation_metrics = _metrics_at_threshold(
        validation_target, calibrated_validation, threshold
    )
    test_probabilities = calibrated_model.predict_proba(test_matrix)[:, 1]
    latency = _measure_latency(calibrated_model, test_matrix)
    test_metrics = _metrics_at_threshold(test_target, test_probabilities, threshold)
    return CandidateResult(
        name=candidate.name,
        feature_columns=list(feature_columns),
        best_params=params,
        calibration_method=method,
        threshold=threshold,
        threshold_policy=policy,
        validation=validation_metrics,
        test=test_metrics,
        predict_latency_ms_per_1k=latency,
        model=calibrated_model,
    )


def _metrics_at_threshold(
    target: np.ndarray, probabilities: np.ndarray, threshold: float
) -> dict[str, float]:
    predictions = (probabilities >= threshold).astype(int)
    return {
        "roc_auc": float(roc_auc_score(target, probabilities)),
        "average_precision": float(average_precision_score(target, probabilities)),
        "brier": float(brier_score_loss(target, probabilities)),
        "recall": float(np.sum((target == 1) & (predictions == 1)) / max(np.sum(target == 1), 1)),
        "precision": float(
            np.sum((target == 1) & (predictions == 1))
            / max(np.sum(predictions == 1), 1)
        ),
        "threshold": float(threshold),
    }


def _measure_latency(model: Any, matrix: np.ndarray, repeats: int = 3) -> float:
    """Mean predict_proba latency in milliseconds per 1,000 rows."""
    import time

    sample = matrix[: min(1000, matrix.shape[0])]
    model.predict_proba(sample)  # warm-up
    total = 0.0
    for _ in range(repeats):
        started = time.perf_counter()
        model.predict_proba(sample)
        total += time.perf_counter() - started
    return round(total / repeats * 1000.0, 3)


# --- orchestration -------------------------------------------------------


def run_tuning(
    train: tuple[np.ndarray, np.ndarray, np.ndarray],
    validation: tuple[np.ndarray, np.ndarray],
    test: tuple[np.ndarray, np.ndarray],
    feature_columns: Sequence[str],
    candidate_names: Sequence[str] | None = None,
    n_trials: int = DEFAULT_TRIALS,
    n_splits: int = DEFAULT_CV_FOLDS,
    cost_false_negative: float = DEFAULT_COST_FALSE_NEGATIVE,
    cost_false_positive: float = DEFAULT_COST_FALSE_POSITIVE,
) -> list[CandidateResult]:
    """Tune every requested candidate and return results ordered by validation AP."""
    names = list(candidate_names or CANDIDATES)
    unknown = [name for name in names if name not in CANDIDATES]
    if unknown:
        raise ValueError(f"Unknown candidates: {unknown}")
    results = [
        evaluate_candidate(
            CANDIDATES[name],
            train,
            validation,
            test,
            feature_columns,
            n_trials=n_trials,
            n_splits=n_splits,
            cost_false_negative=cost_false_negative,
            cost_false_positive=cost_false_positive,
        )
        for name in names
    ]
    results.sort(key=lambda result: result.validation["average_precision"], reverse=True)
    return results
