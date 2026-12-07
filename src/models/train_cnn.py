"""Train the TceCNN v2 with production discipline.

U3 training rules:
- data augmentation: random phase shifts (circular roll), Gaussian noise
  injection, random depth scaling (train split only)
- class-weighted BCE loss
- AdamW optimizer with a cosine annealing schedule
- early stopping on validation PR-AUC (average precision)
- seed audit: the model is trained across several seeds and the metrics are
  reported as mean +/- std; the best-by-validation-AP seed is checkpointed

The test split is evaluated exactly once per seed, after configuration freezes.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import statistics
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


def augment_batch(
    global_view: torch.Tensor,
    local_view: torch.Tensor,
    rng: random.Random,
    p_phase: float = 0.5,
    p_noise: float = 0.5,
    p_scale: float = 0.5,
) -> tuple[torch.Tensor, torch.Tensor]:
    """Apply the three U3 augmentations independently per sample.

    - random phase shift: circular roll of the global view (the transit phase
      is arbitrary)
    - Gaussian noise injection: multiplicative factor on the standardized flux
    - random depth scaling: uniform factor on the whole normalized view,
      approximating shallower/deeper transits
    """
    g = global_view.clone()
    l = local_view.clone()
    n = g.shape[0]
    for i in range(n):
        if rng.random() < p_phase:
            shift = rng.randrange(g.shape[2])
            g[i] = torch.roll(g[i], shifts=shift, dims=1)
        if rng.random() < p_noise:
            sigma = rng.uniform(0.02, 0.15)
            g[i] = g[i] + torch.randn_like(g[i]) * sigma
            l[i] = l[i] + torch.randn_like(l[i]) * sigma
        if rng.random() < p_scale:
            factor = rng.uniform(0.8, 1.2)
            g[i] = g[i] * factor
            l[i] = l[i] * factor
    return g, l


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


def train_one_seed(
    index_path: Path,
    out_dir: Path,
    epochs: int,
    batch_size: int,
    lr: float,
    seed: int,
    patience: int,
    weight_decay: float,
    augment: bool,
) -> dict[str, Any]:
    """One full training run; returns metrics and saves per-seed checkpoint."""
    set_seed(seed)
    rng = random.Random(seed)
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
    val_loader = DataLoader(val_ds, batch_size=max(len(val_ds), 1))
    test_loader = DataLoader(test_ds, batch_size=max(len(test_ds), 1)) if test_rows else None

    model = TceCNN().to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)

    seed_dir = out_dir / f"seed_{seed}"
    seed_dir.mkdir(parents=True, exist_ok=True)
    log_path = seed_dir / "train_log.jsonl"
    best_ap, best_epoch, best_state, bad_epochs = -1.0, 0, None, 0
    with log_path.open("w", encoding="utf-8") as log:
        for epoch in range(1, epochs + 1):
            model.train()
            total_loss = 0.0
            for batch in train_loader:
                optimizer.zero_grad()
                g, l = batch["global"], batch["local"]
                if augment:
                    g, l = augment_batch(g, l, rng)
                logits = model(g.to(device), l.to(device), batch["tab"].to(device))
                loss = loss_fn(logits, batch["label"].to(device))
                loss.backward()
                optimizer.step()
                total_loss += float(loss) * len(batch["label"])
            scheduler.step()
            val = evaluate(model, val_loader, device)
            entry = {
                "epoch": epoch,
                "loss": round(total_loss / len(train_ds), 4),
                "val_roc_auc": val["roc_auc"],
                "val_ap": val["average_precision"],
                "lr": round(scheduler.get_last_lr()[0], 6),
            }
            log.write(json.dumps(entry, sort_keys=True) + "\n")
            log.flush()
            if val["average_precision"] is not None and val["average_precision"] > best_ap:
                best_ap, best_epoch = val["average_precision"], epoch
                best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
                bad_epochs = 0
            else:
                bad_epochs += 1
                if bad_epochs >= patience:
                    LOGGER.info("Seed %d early stop at epoch %d", seed, epoch)
                    break

    if best_state is not None:
        model.load_state_dict(best_state)
    torch.save(
        {"state_dict": model.state_dict(), "tab_stats": tab_stats, "best_epoch": best_epoch},
        seed_dir / "cnn_best.pt",
    )

    val_final = evaluate(model, val_loader, device)
    result: dict[str, Any] = {
        "model": "TceCNN v2 (SE attention + 1D U-Net global branch)",
        "parameters": count_parameters(model),
        "device": str(device),
        "seed": seed,
        "train_rows": len(train_rows),
        "val_rows": len(val_rows),
        "test_rows": len(test_rows),
        "pos_weight": float(pos_weight),
        "best_epoch": best_epoch,
        "best_val_ap": best_ap,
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
    return result


def train_cnn(
    index_path: Path = DEFAULT_INDEX,
    out_dir: Path = DEFAULT_OUT_DIR,
    epochs: int = 120,
    batch_size: int = 16,
    lr: float = 1e-3,
    seed: int = 42,
    patience: int = 25,
    weight_decay: float = 0.01,
    augment: bool = True,
    seeds: tuple[int, ...] | None = None,
) -> dict[str, Any]:
    """Train across one or more seeds; aggregate a mean +/- std audit."""
    seed_list = list(seeds) if seeds else [seed]
    out_dir.mkdir(parents=True, exist_ok=True)
    per_seed: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    for run_seed in seed_list:
        LOGGER.info("Training seed %d", run_seed)
        result = train_one_seed(
            index_path, out_dir, epochs, batch_size, lr, run_seed, patience, weight_decay, augment
        )
        per_seed.append(result)
        if best is None or (result["best_val_ap"] or -1) > (best["best_val_ap"] or -1):
            best = result

    def _agg(key_path: tuple[str, str]) -> tuple[float | None, float | None]:
        values = []
        for r in per_seed:
            node = r.get(key_path[0]) or {}
            value = node.get(key_path[1])
            if value is not None:
                values.append(float(value))
        if not values:
            return None, None
        if len(values) == 1:
            return values[0], 0.0
        return statistics.mean(values), statistics.stdev(values)

    audit: dict[str, Any] = {"seeds": seed_list, "runs": len(per_seed)}
    for split in ("validation", "test"):
        for metric in ("roc_auc", "average_precision"):
            mean, std = _agg((split, metric))
            audit[f"{split}_{metric}_mean"] = mean
            audit[f"{split}_{metric}_std"] = std
    audit["best_val_ap_mean"] = statistics.mean([r["best_val_ap"] for r in per_seed])

    # promote the best seed's checkpoint to the served artifact
    if best is not None:
        import shutil

        shutil.copyfile(out_dir / f"seed_{best['seed']}" / "cnn_best.pt", out_dir / "cnn_best.pt")

    aggregate: dict[str, Any] = {
        "model": "TceCNN v2 (SE attention + 1D U-Net global branch)",
        "augmentation": augment,
        "optimizer": "AdamW + cosine annealing",
        "weight_decay": weight_decay,
        "epochs": epochs,
        "batch_size": batch_size,
        "lr": lr,
        "patience": patience,
        "parameters": best["parameters"] if best else None,
        "rows": {
            "train": best["train_rows"] if best else 0,
            "validation": best["val_rows"] if best else 0,
            "test": best["test_rows"] if best else 0,
        },
        "seed_audit": audit,
        "best_seed": best["seed"] if best else None,
        "best_seed_validation": best["validation"] if best else None,
        "best_seed_test": best.get("test") if best else None,
        "per_seed": [
            {
                "seed": r["seed"],
                "best_epoch": r["best_epoch"],
                "best_val_ap": r["best_val_ap"],
                "validation": r["validation"],
                "test": r.get("test"),
            }
            for r in per_seed
        ],
    }
    with (out_dir / "cnn_metrics.json").open("w", encoding="utf-8") as dest:
        json.dump(aggregate, dest, indent=2, sort_keys=True, default=str)
        dest.write("\n")
    return aggregate


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--seeds", type=int, nargs="*", default=None,
                        help="Run a seed audit across these seeds (>= 3 recommended)")
    parser.add_argument("--patience", type=int, default=25)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--no-augment", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    seed_list = args.seeds if args.seeds else [args.seed]
    result = train_cnn(
        args.index, args.out_dir, args.epochs, args.batch_size, args.lr,
        args.seed, args.patience, args.weight_decay, not args.no_augment,
        seeds=tuple(seed_list),
    )
    audit = result["seed_audit"]
    LOGGER.info(
        "CNN done: val AP %.4f+/-%.4f, test AP %s over %d seed(s)",
        audit["validation_average_precision_mean"] or -1,
        audit["validation_average_precision_std"] or 0,
        audit["test_average_precision_mean"], audit["runs"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
