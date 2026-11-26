"""CNN + tabular fusion model with grouped out-of-fold stacking.

The CNN probability and a HistGradientBoosting tabular probability are combined
by a logistic-regression meta-model fitted on grouped out-of-fold train
predictions, then calibrated (Platt) and threshold-tuned on validation only.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score

from src.models.cnn import TceCNN
from src.models.lc_dataset import LCViewDataset, compute_tab_stats, filter_split, load_index
from src.models.train_cnn import evaluate, set_seed
from torch.utils.data import DataLoader

LOGGER = logging.getLogger(__name__)
DEFAULT_INDEX = Path("data/processed/lc_views/index.jsonl")
DEFAULT_CKPT = Path("models/cnn/cnn_best.pt")
DEFAULT_OUT_DIR = Path("models/fusion")
TAB_RAW = ("tce_period", "tce_duration", "tce_depth")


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


def _tab_matrix(rows: list[dict[str, Any]]) -> np.ndarray:
    return np.array(
        [[float(r.get(f) or 0) for f in TAB_RAW] for r in rows], dtype=np.float64
    )


def _fit_tab(train_rows: list[dict[str, Any]], pred_rows: list[dict[str, Any]], seed: int) -> np.ndarray:
    model = HistGradientBoostingClassifier(random_state=seed)
    model.fit(_tab_matrix(train_rows), [r["label"] for r in train_rows])
    return model.predict_proba(_tab_matrix(pred_rows))[:, 1]


def _train_mini_cnn(
    train_rows: list[dict[str, Any]],
    device: torch.device,
    epochs: int,
    seed: int,
) -> TceCNN:
    """Train a small CNN on a subset (used for OOF folds)."""
    from src.models.train_cnn import train_cnn as _unused  # noqa: F401 - keep import graph obvious

    set_seed(seed)
    stats = compute_tab_stats(train_rows)
    ds = LCViewDataset(train_rows, stats)
    loader = DataLoader(ds, batch_size=min(16, len(ds)), shuffle=True)
    model = TceCNN().to(device)
    pos = sum(r["label"] for r in train_rows)
    neg = len(train_rows) - pos
    loss_fn = torch.nn.BCEWithLogitsLoss(
        pos_weight=torch.tensor(neg / max(pos, 1), dtype=torch.float32)
    )
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    model.train()
    for _ in range(epochs):
        for batch in loader:
            optimizer.zero_grad()
            logits = model(batch["global"].to(device), batch["local"].to(device), batch["tab"].to(device))
            loss = loss_fn(logits, batch["label"].to(device))
            loss.backward()
            optimizer.step()
    return model


def _cnn_probs(model: TceCNN, rows: list[dict[str, Any]], stats: dict[str, list[float]], device: torch.device) -> np.ndarray:
    ds = LCViewDataset(rows, stats)
    loader = DataLoader(ds, batch_size=max(len(ds), 1))
    out = evaluate(model, loader, device)
    return np.array(out["probabilities"], dtype=np.float64)


def train_fusion(
    index_path: Path = DEFAULT_INDEX,
    ckpt_path: Path = DEFAULT_CKPT,
    out_dir: Path = DEFAULT_OUT_DIR,
    folds_k: int = 5,
    oof_epochs: int = 30,
    seed: int = 42,
) -> dict[str, Any]:
    """Stack CNN + tabular probabilities and produce the comparison report."""
    set_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    rows = load_index(index_path)
    train_rows, val_rows, test_rows = (filter_split(rows, s) for s in ("train", "validation", "test"))
    if not train_rows or not val_rows:
        raise ValueError("Fusion needs train and validation rows in the light-curve index")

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
        oof_tab[va_idx] = _fit_tab(tr_rows, va_rows, seed + fi)
        mini = _train_mini_cnn(tr_rows, device, oof_epochs, seed + fi)
        oof_cnn[va_idx] = _cnn_probs(mini, va_rows, compute_tab_stats(tr_rows), device)

    stack_x = np.column_stack([oof_cnn, oof_tab])
    stack_y = np.array([r["label"] for r in train_rows], dtype=np.int8)
    meta = LogisticRegression(C=1.0, max_iter=500)
    meta.fit(stack_x, stack_y)

    # --- final probabilities on validation and test ---
    tab_model = HistGradientBoostingClassifier(random_state=seed)
    tab_model.fit(_tab_matrix(train_rows), [r["label"] for r in train_rows])
    cnn_train_stats = final_stats

    def fused(rs: list[dict[str, Any]]) -> np.ndarray:
        if not rs:
            return np.array([])
        p_cnn = _cnn_probs(cnn, rs, cnn_train_stats, device)
        p_tab = tab_model.predict_proba(_tab_matrix(rs))[:, 1]
        return meta.predict_proba(np.column_stack([p_cnn, p_tab]))[:, 1]

    val_p, test_p = fused(val_rows), fused(test_rows)
    val_y = np.array([r["label"] for r in val_rows], dtype=np.int8)
    test_y = np.array([r["label"] for r in test_rows], dtype=np.int8)

    # --- Platt calibration on validation ---
    eps = 1e-6
    val_logit = np.log(np.clip(val_p, eps, 1 - eps) / np.clip(1 - val_p, eps, 1 - eps)).reshape(-1, 1)
    platt = LogisticRegression(C=1e3, max_iter=500)
    platt.fit(val_logit, val_y)

    def calibrate(p: np.ndarray) -> np.ndarray:
        if p.size == 0:
            return p
        lg = np.log(np.clip(p, eps, 1 - eps) / np.clip(1 - p, eps, 1 - eps)).reshape(-1, 1)
        return platt.predict_proba(lg)[:, 1]

    val_cal, test_cal = calibrate(val_p), calibrate(test_p)

    # --- threshold sweep on validation (max F1) ---
    best_threshold, best_f1 = 0.5, -1.0
    for t in np.linspace(0.05, 0.95, 19):
        f1 = f1_score(val_y, (val_cal >= t).astype(int), zero_division=0)
        if f1 > best_f1:
            best_f1, best_threshold = float(f1), float(t)

    def summary(y: np.ndarray, p: np.ndarray) -> dict[str, Any]:
        out: dict[str, Any] = {"rows": int(y.size)}
        if len(set(y.tolist())) == 2:
            out["roc_auc"] = float(roc_auc_score(y, p))
            out["average_precision"] = float(average_precision_score(y, p))
        pred = (p >= best_threshold).astype(int)
        out["threshold"] = best_threshold
        out["f1_at_threshold"] = float(f1_score(y, pred, zero_division=0))
        out["accuracy_at_threshold"] = float((pred == y).mean()) if y.size else None
        return out

    result: dict[str, Any] = {
        "model": "Fusion: LogisticRegression(CNN prob, HistGB prob) + Platt calibration",
        "meta_coefficients": {"cnn": float(meta.coef_[0][0]), "tabular": float(meta.coef_[0][1])},
        "meta_intercept": float(meta.intercept_[0]),
        "threshold": best_threshold,
        "validation": summary(val_y, val_cal),
        "test": summary(test_y, test_cal) if test_rows else None,
        "rows": {"train": len(train_rows), "validation": len(val_rows), "test": len(test_rows)},
        "folds": folds_k,
    }

    # --- comparison with the tabular baseline ---
    baseline_path = Path("outputs/metrics/baseline_metrics.json")
    if baseline_path.is_file():
        base = json.loads(baseline_path.read_text(encoding="utf-8"))
        result["comparison"] = {
            "baseline_tabular": {
                "validation_roc_auc": base["validation"]["roc_auc"],
                "test_roc_auc": base["test"]["roc_auc"],
                "test_average_precision": base["test"]["average_precision"],
            },
            "fusion": {
                "validation_roc_auc": result["validation"].get("roc_auc"),
                "test_roc_auc": (result["test"] or {}).get("roc_auc"),
                "test_average_precision": (result["test"] or {}).get("average_precision"),
            },
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"meta_coefficients": result["meta_coefficients"], "meta_intercept": result["meta_intercept"],
         "threshold": best_threshold, "tab_model": tab_model, "platt": platt},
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
        "# Model Comparison",
        "",
        f"- Rows: train {result['rows']['train']}, validation {result['rows']['validation']}, test {result['rows']['test']}",
        f"- Fusion threshold: {result['threshold']:.2f} (tuned on validation)",
        "",
    ]
    if comp:
        b, f = comp["baseline_tabular"], comp["fusion"]
        lines += [
            "| Model | Val ROC-AUC | Test ROC-AUC | Test AP |",
            "|---|---|---|---|",
            f"| Tabular baseline (HistGB) | {b['validation_roc_auc']:.4f} | {b['test_roc_auc']:.4f} | {b['test_average_precision']:.4f} |",
            f"| Fusion (CNN + tabular) | {_fmt(f['validation_roc_auc'])} | {_fmt(f['test_roc_auc'])} | {_fmt(f['test_average_precision'])} |",
            "",
            "> Pilot-scale caveat: the light-curve set is still small; the fusion",
            "> comparison becomes meaningful as the bulk download fills the cache.",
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
