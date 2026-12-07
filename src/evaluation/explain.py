"""SHAP interpretability for the tabular exoplanet model.

U4 deliverables:
- global feature importance (mean |SHAP|) over a split, saved as JSON + figure
- per-prediction drivers: the top features pushing a single verdict up or
  down, served by the API and shown on the dashboard's Predict page

SHAP values are computed on the underlying gradient-boosting model (before
probability calibration); they explain the model's score, not the calibrated
probability, and the reports say so.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any, Mapping, Sequence

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

LOGGER = logging.getLogger(__name__)
DEFAULT_BUNDLE = Path("models/best_tabular.joblib")
DEFAULT_FEATURES = Path("data/processed/features/validation.csv")
DEFAULT_JSON = Path("outputs/metrics/shap_global_importance.json")
DEFAULT_FIGURE = Path("outputs/figures/shap_global_importance.png")
TOP_K = 3


def _unwrap_model(model: Any) -> Any:
    """Return the underlying tree model from calibration wrappers."""
    calibrated = getattr(model, "calibrated_classifiers_", None)
    if calibrated:
        frozen = getattr(calibrated[0], "estimator", None)
        inner = getattr(frozen, "estimator", None)
        if inner is not None:
            return inner
    return model


def load_model_bundle(
    bundle_path: Path = DEFAULT_BUNDLE,
) -> tuple[Any, list[str], Any]:
    """Load the best tabular bundle; return (base model, feature columns, bundle)."""
    if not bundle_path.is_file():
        raise FileNotFoundError(f"Model bundle not found: {bundle_path}")
    bundle = joblib.load(bundle_path)
    model = bundle.get("base_model") or bundle.get("model")
    if model is None:
        raise ValueError(f"Bundle has no model: {bundle_path}")
    columns = list(bundle.get("feature_columns", []))
    if not columns:
        raise ValueError(f"Bundle has no feature_columns: {bundle_path}")
    return model, columns, bundle


class ShapExplainer:
    """TreeExplainer wrapper for global and per-prediction explanations."""

    def __init__(self, model: Any, feature_columns: Sequence[str]) -> None:
        import shap

        self.model = _unwrap_model(model)
        self.feature_columns = list(feature_columns)
        self.explainer = shap.TreeExplainer(self.model)

    def shap_values(self, matrix: np.ndarray) -> np.ndarray:
        """SHAP values (rows, features); handles list-of-classes output."""
        values = self.explainer.shap_values(np.asarray(matrix, dtype=float))
        if isinstance(values, list):
            values = values[-1]  # positive-class contribution
        return np.asarray(values, dtype=float)

    def global_importance(self, matrix: np.ndarray) -> dict[str, Any]:
        """Mean |SHAP| per feature, ranked."""
        values = self.shap_values(matrix)
        mean_abs = np.abs(values).mean(axis=0)
        order = np.argsort(mean_abs)[::-1]
        ranked = [
            {"feature": self.feature_columns[i], "mean_abs_shap": float(mean_abs[i])}
            for i in order
        ]
        return {
            "model_output": "raw margin of the underlying boosting model",
            "rows": int(matrix.shape[0]),
            "ranking": ranked,
        }

    def explain_row(self, row: Mapping[str, float], top_k: int = TOP_K) -> list[dict[str, Any]]:
        """Top-k drivers for one prediction: feature, shap value, direction."""
        vector = np.array([[float(row.get(c) or 0.0) for c in self.feature_columns]], dtype=float)
        values = self.shap_values(vector)[0]
        order = np.argsort(np.abs(values))[::-1][:top_k]
        return [
            {
                "feature": self.feature_columns[i],
                "shap_value": round(float(values[i]), 4),
                "direction": "toward_planet" if values[i] > 0 else "toward_false_positive",
            }
            for i in order
        ]


def _plot_global_importance(ranking: Sequence[Mapping[str, Any]], path: Path, top_n: int = 15) -> None:
    """Horizontal bar chart of the top features by mean |SHAP|."""
    path.parent.mkdir(parents=True, exist_ok=True)
    top = ranking[:top_n][::-1]
    figure, axis = plt.subplots(figsize=(7, 0.4 * len(top) + 1.2))
    names = [item["feature"] for item in top]
    values = [item["mean_abs_shap"] for item in top]
    axis.barh(names, values, color="#56b9ff")
    axis.set_xlabel("mean |SHAP| (raw margin)")
    axis.set_title("Global feature importance — tabular model")
    figure.tight_layout()
    figure.savefig(path, dpi=150)
    plt.close(figure)


def run_explain(
    bundle_path: Path = DEFAULT_BUNDLE,
    features_path: Path = DEFAULT_FEATURES,
    json_path: Path = DEFAULT_JSON,
    figure_path: Path = DEFAULT_FIGURE,
    max_rows: int = 2000,
) -> dict[str, Any]:
    """Compute and persist the global SHAP importance report."""
    model, columns, _bundle = load_model_bundle(bundle_path)
    if not features_path.is_file():
        raise FileNotFoundError(f"Features CSV not found: {features_path}")
    import csv as _csv

    with features_path.open("r", encoding="utf-8-sig", newline="") as source:
        rows = [dict(row) for row in _csv.DictReader(source)][:max_rows]
    matrix = np.array([[float(row[c]) for c in columns] for row in rows], dtype=float)
    explainer = ShapExplainer(model, columns)
    report = explainer.global_importance(matrix)
    report["feature_columns"] = columns
    report["source"] = {
        "bundle": str(bundle_path),
        "features": str(features_path),
        "rows_used": int(matrix.shape[0]),
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    with json_path.open("w", encoding="utf-8") as destination:
        json.dump(report, destination, indent=2, sort_keys=True)
        destination.write("\n")
    _plot_global_importance(report["ranking"], figure_path)
    LOGGER.info(
        "SHAP global importance: top driver %s (%.4f)",
        report["ranking"][0]["feature"], report["ranking"][0]["mean_abs_shap"],
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--features", type=Path, default=DEFAULT_FEATURES)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--figure", type=Path, default=DEFAULT_FIGURE)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        run_explain(args.bundle, args.features, args.json, args.figure)
    except (OSError, ValueError) as error:
        LOGGER.error("Explainability report failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
