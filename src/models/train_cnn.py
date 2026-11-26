"""Train the TCE CNN with early stopping on validation PR-AUC.

Saves the best checkpoint, per-epoch JSONL log, tab statistics, and a metrics
JSON (validation for tuning, test evaluated exactly once at the end).
"""

from __future__ import annotations

import argparse
import json
import logging
import random
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from sklearn.metrics import average_precision_score, roc_auc_score

from src.models.cnn import TceCNN, count_parameters
from src.models.lc_dataset import LCViewDataset, compute_tab_stats, filter_split, load_index

LOGGER = logging.getLogger(__name__)
DEFAULT_INDEX = Path("data/processed/lc_views/index.jsonl")
DEFAULT_OUT_DIR = Path("models/cnn")


def set_seed(seed: int) -> None:
    """Seed python, numpy, and torch for reproducibility."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def evaluate(model: TceCNN, loader: DataLoader, device: torch.device) -> dict[str, Any]:
    """Run inference and return probabilities aligned with labels."""
    model.eval()
    probs, labels, ids = [], [], []
    with torch.no_grad():
        for batch in loader:
            logits = model(batch["global"].to(device), batch["local"].to(device), batch["tab"].to(device))
            probs.extend(torch.sigmoid(logits).cpu().tolist())
            labels.extend(batch["label"].tolist())
            ids.extend(batch["sample_id"])
    probs_arr, labels_arr = np.array(probs), np.array(labels, dtype=np.int8)
    metrics: dict[str, Any] = {"probabilities": probs, "labels": labels_arr.tolist(), "ids": ids}
    if len(set(labels_arr.tolist())) == 2:
        metrics["roc_auc"] = float(roc_auc_score(labels_arr, probs_arr))
        metrics["average_precision"] = float(average_precision_score(labels_arr, probs_arr))
    else:
        metrics["roc_auc"] = None
        metrics["average_precision"] = None
    return metrics


def train_cnn(
    index_path: Path = DEFAULT_INDEX,
    out_dir: Path = DEFAULT_OUT_DIR,
    epochs: int = 80,
    batch_size: int = 16,
    lr: float = 1e-3,
    seed: int = 42,
    patience: int = 20,
) -> dict[str, Any]:
    """Train on the train split, early-stop on validation, evaluate test once."""
    set_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    rows = load_index(index_path)
    train_rows, val_rows, test_rows = (
        filter_split(rows, s) for s in ("train", "validation", "test")
    )
    if not train_rows or not val_rows:
        raise ValueError("Light-curve index needs train and validation rows; run the dataset builder first")
    tab_stats = compute_tab_stats(train_rows)
    train_ds = LCViewDataset(train_rows, tab_stats)
    val_ds = LCViewDataset(val_rows, tab_stats)
    test_ds = LCViewDataset(test_rows, tab_stats)

    pos = sum(r["label"] for r in train_rows)
    neg = len(train_rows) - pos
    pos_weight = torch.tensor(neg / max(pos, 1), dtype=torch.float32)

    train_loader = DataLoader(train_ds, batch_size=min(batch_size, len(train_ds)), shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=len(val_ds))
    test_loader = DataLoader(test_ds, batch_size=max(len(test_ds), 1)) if test_rows else None

    model = TceCNN().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-4)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)

    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "train_log.jsonl"
    best_ap, best_epoch, best_state, bad_epochs = -1.0, 0, None, 0
    with log_path.open("w", encoding="utf-8") as log:
        for epoch in range(1, epochs + 1):
            model.train()
            total_loss = 0.0
            for batch in train_loader:
                optimizer.zero_grad()
                logits = model(batch["global"].to(device), batch["local"].to(device), batch["tab"].to(device))
                loss = loss_fn(logits, batch["label"].to(device))
                loss.backward()
                optimizer.step()
                total_loss += float(loss) * len(batch["label"])
            val = evaluate(model, val_loader, device)
            entry = {
                "epoch": epoch,
                "loss": round(total_loss / len(train_ds), 4),
                "val_roc_auc": val["roc_auc"],
                "val_ap": val["average_precision"],
            }
            log.write(json.dumps(entry, sort_keys=True) + "\n")
            log.flush()
            LOGGER.info("epoch %d loss=%.4f val_ap=%s", epoch, entry["loss"], val["average_precision"])
            if val["average_precision"] is not None and val["average_precision"] > best_ap:
                best_ap, best_epoch = val["average_precision"], epoch
                best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
                bad_epochs = 0
            else:
                bad_epochs += 1
                if bad_epochs >= patience:
                    LOGGER.info("Early stop at epoch %d", epoch)
                    break

    if best_state is not None:
        model.load_state_dict(best_state)
    torch.save(
        {"state_dict": model.state_dict(), "tab_stats": tab_stats, "best_epoch": best_epoch},
        out_dir / "cnn_best.pt",
    )

    val_final = evaluate(model, val_loader, device)
    result: dict[str, Any] = {
        "model": "TceCNN (global+local 1D CNN)",
        "parameters": count_parameters(model),
        "device": str(device),
        "train_rows": len(train_rows),
        "val_rows": len(val_rows),
        "test_rows": len(test_rows),
        "pos_weight": float(pos_weight),
        "best_epoch": best_epoch,
        "best_val_ap": best_ap,
        "tab_stats": tab_stats,
        "validation": {k: val_final[k] for k in ("roc_auc", "average_precision")},
    }
    if test_loader is not None and test_rows:
        test_final = evaluate(model, test_loader, device)
        result["test"] = {k: test_final[k] for k in ("roc_auc", "average_precision")}
        result["test_probabilities"] = {
            "ids": test_final["ids"],
            "probs": test_final["probabilities"],
            "labels": test_final["labels"],
        }
    with (out_dir / "cnn_metrics.json").open("w", encoding="utf-8") as dest:
        json.dump(result, dest, indent=2, sort_keys=True)
        dest.write("\n")
    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=20)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    result = train_cnn(args.index, args.out_dir, args.epochs, args.batch_size, args.lr, args.seed, args.patience)
    LOGGER.info(
        "CNN done: best_val_ap=%.4f test_ap=%s",
        result["best_val_ap"],
        result.get("test", {}).get("average_precision"),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
