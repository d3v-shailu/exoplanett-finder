"""CNN + tabular fusion v2 with grouped out-of-fold stacking.

Upgrades over the pilot fusion:
- the meta-model consumes the full 23-feature U1 tabular vector, not just
  period/duration/depth
- the tabular OOF probabilities come from a grouped-fold HistGB; the CNN OOF
  probabilities from mini TceCNN v2 runs (SE attention + U-Net trunk)
- calibration is isotonic-vs-Platt on validation, chosen by Brier score
- the operating threshold is the U2 cost-based policy (missed planet costs
  5x a wasted follow-up), tuned on validation and frozen for test

The test split is evaluated exactly once, after everything is frozen.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.models.cnn import TceCNN
from src.models.lc_dataset import LCViewDataset, compute_tab_stats, filter_split, load_index
from src.models.train_cnn import evaluate, set_seed, train_one_seed  # noqa: F401 (train_one_seed re-exported)
from torch.utils.data import DataLoader

LOGGER = logging.getLogger(__name__)
DEFAULT_INDEX = Path("data/processed/lc_views/index.jsonl")
DEFAULT_CKPT = Path("models/cnn/cnn_best.pt")
DEFAULT_OUT_DIR = Path("models/fusion")
DEFAULT_FEATURES_DIR = Path("data/processed/features")
DEFAULT_SPLITS_DIR = Path("data/processed")
COST_FALSE_NEGATIVE = 5.0
COST_FALSE_POSITIVE = 1.0


def grouped_folds(rows: list[dict[str, Any]], k: int = 5, seed: int = 42) -> list[tuple[list[int], list[int]]]:
    """K folds disjoint by kepid, each fold attempt keeping both classes."""
    rng = np.random.RandomState(seed)
    stars = list({r["kepid"] for r in rows})
    rng.shuffle(stars)
    by_star: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        by_star[r["kepid"]].append(i)
    assignments = {s: i % k for i, s in enumerate(stars)}
    folds: list[tuple[list[int], list[int]]] = []
    labels = np.array([r["label"] for r in rows])
    for attempt in range(k * 20):
        shift = attempt % k
        folds = []
        ok = True
        for f in range(k):
            val_idx = [i for s in stars if assignments[s] == (f + shift) % k for i in by_star[s]]
            train_idx = [i for i in range(len(rows)) if i not in set(val_idx)]
            folds.append((train_idx, val_idx))
            if len(set(labels[val_idx].tolist())) < 2 or len(set(labels[train_idx].tolist())) < 2:
                ok = False
                break
        if ok:
            return folds
    raise ValueError("Could not build grouped folds with both classes present")


class FeatureJoiner:
    """Join the 23 standardized U1 features onto light-curve index rows.

    The index rows carry the sample_id whose last field is the per-star TCE
    number (1-based); the features CSVs keep the catalog order within each
    kepid, so TCE n maps onto the n-th row of that star. A raw-value spot
    check (period) guards against misalignment.
    """

    def __init__(self, features_dir: Path = DEFAULT_FEATURES_DIR, splits_dir: Path = DEFAULT_SPLITS_DIR) -> None:
        self.columns: list[str] | None = None
        self.lookup: dict[tuple[str, str, int], dict[str, float]] = {}
        for split in ("train", "validation", "test"):
            feature_rows = self._read_csv(features_dir / f"{split}.csv")
            raw_rows = self._read_csv(splits_dir / f"{split}.csv")
            if len(feature_rows) != len(raw_rows):
                raise ValueError(
                    f"{split}: features rows ({len(feature_rows)}) != raw rows ({len(raw_rows)})"
                )
            if self.columns is None:
                self.columns = [
                    c for c in feature_rows[0]
                    if c not in {"kepid", "label", "av_training_set"}
                    and c != "av_pred_class" and not c.startswith("av_pp_")
                ]
            per_star: dict[str, list[int]] = defaultdict(list)
            for i, row in enumerate(feature_rows):
                per_star[str(row["kepid"])].append(i)
            for kepid, indices in per_star.items():
                for position, row_index in enumerate(indices, start=1):
                    raw = raw_rows[row_index]
                    features = {c: float(feature_rows[row_index][c]) for c in self.columns}
                    self.lookup[(split, kepid, position)] = features | {
                        "_raw_period": float(raw.get("tce_period") or 0),
                        "_raw_duration": float(raw.get("tce_duration") or 0),
                    }

    @staticmethod
    def _read_csv(path: Path) -> list[dict[str, str]]:
        if not path.is_file():
            raise FileNotFoundError(f"Expected CSV not found: {path}")
        with path.open("r", encoding="utf-8-sig", newline="") as source:
            return [dict(row) for row in csv.DictReader(source)]

    def row_for(self, row: dict[str, Any]) -> dict[str, float] | None:
        """Features for one index row, or None when the join fails."""
        try:
            plnt_num = int(str(row["sample_id"]).rstrip().split(":")[-1])
        except (KeyError, ValueError):
            return None
        entry = self.lookup.get((row["split"], str(row["kepid"]), plnt_num))
        if entry is None:
            return None
        period = float(row.get("tce_period") or 0)
        if entry["_raw_period"] > 0 and period > 0:
            if abs(entry["_raw_period"] - period) > max(1e-3, 1e-3 * period):
                LOGGER.warning(
                    "Feature join period mismatch for %s: %.6f vs %.6f",
                    row["sample_id"], entry["_raw_period"], period,
                )
        return {c: entry[c] for c in (self.columns or [])}

    def matrix_for(self, rows: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
        """(matrix of features with 0.0 for failed joins, matched_mask)."""
        if not self.columns:
            raise ValueError("Feature joiner has no columns")
        matrix = np.zeros((len(rows), len(self.columns)), dtype=np.float64)
        matched = np.zeros(len(rows), dtype=bool)
        for i, row in enumerate(rows):
            features = self.row_for(row)
            if features is not None:
                matrix[i] = [features[c] for c in self.columns]
                matched[i] = True
        return matrix, matched


def _cnn_probs(model: TceCNN, rows: list[dict[str, Any]], stats: dict[str, list[float]], device: torch.device) -> np.ndarray:
    ds = LCViewDataset(rows, stats)
    loader = DataLoader(ds, batch_size=max(len(ds), 1))
    out = evaluate(model, loader, device)
    return np.array(out["probabilities"], dtype=np.float64)


def _train_mini_cnn(
    train_rows: list[dict[str, Any]],
    device: torch.device,
    epochs: int,
    seed: int,
) -> TceCNN:
    """Train a small TceCNN v2 on a fold subset (used for OOF folds)."""
    from src.models.train_cnn import augment_batch

    set_seed(seed)
    rng = __import__("random").Random(seed)
    stats = compute_tab_stats(train_rows)
    ds = LCViewDataset(train_rows, stats)
    loader = DataLoader(ds, batch_size=min(16, len(ds)), shuffle=True)
    model = TceCNN().to(device)
    pos = sum(r["label"] for r in train_rows)
    neg = len(train_rows) - pos
    loss_fn = torch.nn.BCEWithLogitsLoss(
        pos_weight=torch.tensor(neg / max(pos, 1), dtype=torch.float32)
    )
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=0.01)
    model.train()
    for _ in range(epochs):
        for batch in loader:
            optimizer.zero_grad()
            g, l = augment_batch(batch["global"], batch["local"], rng)
            logits = model(g.to(device), l.to(device), batch["tab"].to(device))
            loss = loss_fn(logits, batch["label"].to(device))
            loss.backward()
            optimizer.step()
    return model


def train_fusion(
    index_path: Path = DEFAULT_INDEX,
    ckpt_path: Path = DEFAULT_CKPT,
    out_dir: Path = DEFAULT_OUT_DIR,
    folds_k: int = 5,
    oof_epochs: int = 40,
    seed: int = 42,
    features_dir: Path = DEFAULT_FEATURES_DIR,
    splits_dir: Path = DEFAULT_SPLITS_DIR,
) -> dict[str, Any]:
    """Stack CNN + tabular signals and produce the comparison report."""
    set_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    rows = load_index(index_path)
    train_rows, val_rows, test_rows = (filter_split(rows, s) for s in ("train", "validation", "test"))
    if not train_rows or not val_rows:
        raise ValueError("Fusion needs train and validation rows in the light-curve index")

    joiner = FeatureJoiner(features_dir, splits_dir)
    tab_train, train_matched = joiner.matrix_for(train_rows)
    tab_val, val_matched = joiner.matrix_for(val_rows)
    tab_test, test_matched = joiner.matrix_for(test_rows)
    if tab_train.size and train_matched.mean() < 0.95:
        LOGGER.warning("Feature join matched only %.1f%% of train rows", 100 * train_matched.mean())
    meta_features = list(joiner.columns or [])

    ckpt = torch.load(ckpt_path, map_location=device, weights_only=False)
    final_stats = ckpt["tab_stats"]
    cnn = TceCNN().to(device)
    cnn.load_state_dict(ckpt["state_dict"])

    # --- grouped out-of-fold stacking on train ---
    folds = grouped_folds(train_rows, folds_k, seed)
    oof_cnn = np.zeros(len(train_rows))
    oof_tab = np.zeros(len(train_rows))
    for fi, (tr_idx, va_idx) in enumerate(folds):
        tr_rows = [train_rows[i] for i in tr_idx]
        va_rows = [train_rows[i] for i in va_idx]
        tab_model_fold = HistGradientBoostingClassifier(random_state=seed + fi)
        tab_model_fold.fit(tab_train[tr_idx], [train_rows[i]["label"] for i in tr_idx])
        oof_tab[va_idx] = tab_model_fold.predict_proba(tab_train[va_idx])[:, 1]
        mini = _train_mini_cnn(tr_rows, device, oof_epochs, seed + fi)
        oof_cnn[va_idx] = _cnn_probs(mini, va_rows, compute_tab_stats(tr_rows), device)

    stack_y = np.array([r["label"] for r in train_rows], dtype=np.int8)
    train_meta_x = np.column_stack([oof_cnn, oof_tab, tab_train])
    meta = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
    meta.fit(train_meta_x, stack_y)

    # --- final tabular model + CNN probabilities on val/test ---
    tab_model = HistGradientBoostingClassifier(random_state=seed)
    tab_model.fit(tab_train, stack_y)
    p_tab_val = tab_model.predict_proba(tab_val)[:, 1] if len(val_rows) else np.array([])
    p_tab_test = tab_model.predict_proba(tab_test)[:, 1] if len(test_rows) else np.array([])
    p_cnn_val = _cnn_probs(cnn, val_rows, final_stats, device) if val_rows else np.array([])
    p_cnn_test = _cnn_probs(cnn, test_rows, final_stats, device) if test_rows else np.array([])
    val_meta_x = np.column_stack([p_cnn_val, p_tab_val, tab_val]) if len(val_rows) else np.zeros((0, 3 + len(meta_features)))
    test_meta_x = np.column_stack([p_cnn_test, p_tab_test, tab_test]) if len(test_rows) else np.zeros((0, 3 + len(meta_features)))
    val_y = np.array([r["label"] for r in val_rows], dtype=np.int8)
    test_y = np.array([r["label"] for r in test_rows], dtype=np.int8)

    # --- calibration: isotonic vs Platt on validation (Brier decides) ---
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.frozen import FrozenEstimator

    best: tuple[float, str, Any] | None = None
    for method in ("isotonic", "sigmoid"):
        calibrated = CalibratedClassifierCV(FrozenEstimator(meta), method=method)
        calibrated.fit(val_meta_x, val_y)
        brier = float(brier_score_loss(val_y, calibrated.predict_proba(val_meta_x)[:, 1]))
        LOGGER.info("Fusion calibration %s: validation Brier=%.5f", method, brier)
        if best is None or brier < best[0]:
            best = (brier, method, calibrated)
    assert best is not None
    calibration_method, calibrated_meta = best[1], best[2]

    val_cal = calibrated_meta.predict_proba(val_meta_x)[:, 1]

    # --- cost-based threshold on validation, frozen for test ---
    from src.models.tune import cost_based_threshold

    threshold, threshold_policy = cost_based_threshold(
        val_y, val_cal, COST_FALSE_NEGATIVE, COST_FALSE_POSITIVE
    )

    def summary(y: np.ndarray, p: np.ndarray) -> dict[str, Any]:
        out: dict[str, Any] = {"rows": int(y.size)}
        if y.size and len(set(y.tolist())) == 2:
            out["roc_auc"] = float(roc_auc_score(y, p))
            out["average_precision"] = float(average_precision_score(y, p))
            out["brier"] = float(brier_score_loss(y, p))
        pred = (p >= threshold).astype(int) if y.size else np.array([])
        out["threshold"] = threshold
        out["accuracy_at_threshold"] = float((pred == y).mean()) if y.size else None
        return out

    result: dict[str, Any] = {
        "model": "Fusion v2: LogisticRegression(CNN prob, tab HistGB prob, 23 U1 features) "
                 f"+ {calibration_method} calibration",
        "meta_features": ["p_cnn", "p_tab_grouped_oof"] + meta_features,
        "calibration_method": calibration_method,
        "threshold": threshold,
        "threshold_policy": threshold_policy,
        "feature_join_matched": {
            "train": float(train_matched.mean()) if len(train_rows) else None,
            "validation": float(val_matched.mean()) if len(val_rows) else None,
            "test": float(test_matched.mean()) if len(test_rows) else None,
        },
        "validation": summary(val_y, val_cal),
        "test": summary(test_y, calibrated_meta.predict_proba(test_meta_x)[:, 1]) if test_rows else None,
        "rows": {"train": len(train_rows), "validation": len(val_rows), "test": len(test_rows)},
        "folds": folds_k,
    }

    # --- comparison against the U2 model zoo and the v1 baseline ---
    comparison_path = Path("outputs/metrics/model_comparison.json")
    if comparison_path.is_file():
        zoo = json.loads(comparison_path.read_text(encoding="utf-8"))
        best_zoo = next(
            (c for c in zoo.get("candidates", []) if c["name"] == zoo.get("best_candidate")),
            None,
        )
        if best_zoo:
            result["comparison"] = {
                "u2_best_tabular": {
                    "name": best_zoo["name"],
                    "test_average_precision": best_zoo["test"]["average_precision"],
                    "test_roc_auc": best_zoo["test"]["roc_auc"],
                },
                "fusion_v2": {
                    "test_average_precision": (result["test"] or {}).get("average_precision"),
                    "test_roc_auc": (result["test"] or {}).get("roc_auc"),
                },
                "note": "fusion is trained on the light-curve subset only; the "
                        "tabular model sees the full training split, so this "
                        "comparison is indicative until the cache reaches scale",
            }

    out_dir.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "meta": calibrated_meta,
            "meta_features": result["meta_features"],
            "tab_model": tab_model,
            "tab_feature_columns": meta_features,
            "calibration_method": calibration_method,
            "threshold": threshold,
            # legacy keys so older serving code still loads the bundle
            "meta_coefficients": {"cnn": 0.0, "tabular": 0.0},
            "meta_intercept": 0.0,
        },
        out_dir / "fusion_meta.pt",
    )
    with (out_dir / "fusion_metrics.json").open("w", encoding="utf-8") as dest:
        json.dump(result, dest, indent=2, sort_keys=True, default=str)
        dest.write("\n")
    _write_comparison_md(result, out_dir / "model_comparison.md")
    return result


def _write_comparison_md(result: dict[str, Any], path: Path) -> None:
    """Human-readable model comparison."""
    comp = result.get("comparison")
    lines = [
        "# U3 Fusion v2 Comparison",
        "",
        f"- Rows: train {result['rows']['train']}, validation {result['rows']['validation']}, test {result['rows']['test']}",
        f"- Meta features: {len(result['meta_features'])} (CNN prob + grouped-OOF tab prob + 23 U1 features)",
        f"- Calibration: {result['calibration_method']} (validation Brier-selected)",
        f"- Threshold: {result['threshold']:.3f} (cost-based, FN:FP = 5:1, tuned on validation)",
        "",
    ]
    if comp:
        b, f = comp["u2_best_tabular"], comp["fusion_v2"]
        lines += [
            "| Model | Test ROC-AUC | Test AP |",
            "|---|---|---|",
            f"| U2 best tabular ({b['name']}, full split) | {b['test_roc_auc']:.4f} | {b['test_average_precision']:.4f} |",
            f"| Fusion v2 (light-curve subset) | {_fmt(f['test_roc_auc'])} | {_fmt(f['test_average_precision'])} |",
            "",
            "> " + comp["note"],
        ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _fmt(v: Any) -> str:
    return f"{float(v):.4f}" if v is not None else "n/a"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--ckpt", type=Path, default=DEFAULT_CKPT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    result = train_fusion(args.index, args.ckpt, args.out_dir, args.folds, seed=args.seed)
    LOGGER.info("Fusion done: test=%s", result.get("test"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
