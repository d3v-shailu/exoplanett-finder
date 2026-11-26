"""PyTorch dataset over phase-folded global/local TCE views.

Reads the dataset index produced by src/features/lc_dataset_build.py and yields
normalized global (2001-bin) and local (201-bin) views plus the tabular TCE
features, ready for the two-branch CNN.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import Dataset

GLOBAL_BINS = 2001
LOCAL_BINS = 201
TAB_FEATURES = ("tce_period", "tce_duration", "tce_depth")


def load_index(path: Path) -> list[dict[str, Any]]:
    """Read the dataset index JSONL."""
    with path.open("r", encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def filter_split(rows: list[dict[str, Any]], split: str) -> list[dict[str, Any]]:
    """Keep rows of one split."""
    return [row for row in rows if row["split"] == split]


def compute_tab_stats(rows: list[dict[str, Any]]) -> dict[str, list[float]]:
    """Mean/std of log-transformed tabular features, fit on train only."""
    matrix = np.array(
        [[math.log(max(float(row[f]) if row[f] > 0 else 1e-6, 1e-6)) for f in TAB_FEATURES]
         for row in rows],
        dtype=np.float64,
    )
    return {
        "mean": matrix.mean(axis=0).tolist(),
        "std": [s if s > 1e-6 else 1.0 for s in matrix.std(axis=0).tolist()],
    }


def _normalize_view(flux: np.ndarray, counts: np.ndarray, size: int) -> np.ndarray:
    """Zero-pad/trim to size and per-sample standardize over covered bins."""
    x = np.asarray(flux, dtype=np.float32)
    c = np.asarray(counts) > 0
    if x.size > size:
        x, c = x[:size], c[:size]
    elif x.size < size:
        pad = size - x.size
        x, c = np.pad(x, (0, pad)), np.pad(c, (0, pad))
    covered = x[c]
    if covered.size > 1:
        mean = float(covered.mean())
        std = max(float(covered.std()), 1e-6)
        x = np.where(c, (x - mean) / std, 0.0).astype(np.float32)
    else:
        x = np.zeros_like(x, dtype=np.float32)
    return x


def tab_vector(row: dict[str, Any], stats: dict[str, list[float]]) -> np.ndarray:
    """Log-transform and standardize the tabular features."""
    values = []
    for i, f in enumerate(TAB_FEATURES):
        raw = float(row.get(f) or 0)
        values.append(math.log(max(raw, 1e-6)))
    v = (np.array(values, dtype=np.float32) - np.array(stats["mean"], dtype=np.float32)) / np.array(
        stats["std"], dtype=np.float32
    )
    return v


class LCViewDataset(Dataset):
    """Global/local phase views + tabular features for one split."""

    def __init__(self, rows: list[dict[str, Any]], tab_stats: dict[str, list[float]]) -> None:
        self.rows = rows
        self.tab_stats = tab_stats

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, i: int) -> dict[str, torch.Tensor]:
        row = self.rows[i]
        data = np.load(row["array_path"])
        glob = _normalize_view(data["global_flux"], data["global_counts"], GLOBAL_BINS)
        loc = _normalize_view(data["local_flux"], data["local_counts"], LOCAL_BINS)
        return {
            "global": torch.from_numpy(glob).unsqueeze(0),
            "local": torch.from_numpy(loc).unsqueeze(0),
            "tab": torch.from_numpy(tab_vector(row, self.tab_stats)),
            "label": torch.tensor(float(row["label"]), dtype=torch.float32),
            "sample_id": row["sample_id"],
        }
