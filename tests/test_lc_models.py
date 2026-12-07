"""Tests for the light-curve dataset, CNN, and fusion stacking."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import torch

from src.models.cnn import TceCNN, count_parameters
from src.models.lc_dataset import (
    GLOBAL_BINS,
    LOCAL_BINS,
    LCViewDataset,
    compute_tab_stats,
    filter_split,
    tab_vector,
)
from src.models.train_cnn import evaluate
from torch.utils.data import DataLoader

NPZ_DIR = Path("lc_views")


def _make_npz(root: Path, sample_id: str, seed: int, transit: bool) -> Path:
    """Write one synthetic phase-view npz."""
    rng = np.random.default_rng(seed)
    split_dir = root / NPZ_DIR / ("train" if seed % 3 else "validation")
    split_dir.mkdir(parents=True, exist_ok=True)
    path = split_dir / f"{sample_id.replace(':', '__')}.npz"
    g = rng.normal(0, 0.01, GLOBAL_BINS)
    l = rng.normal(0, 0.01, LOCAL_BINS)
    if transit:
        g[990:1010] -= 0.2
        l[95:105] -= 0.3
    np.savez_compressed(
        path,
        sample_id=sample_id,
        global_flux=g,
        global_counts=np.ones(GLOBAL_BINS, dtype=np.int64),
        local_flux=l,
        local_counts=np.ones(LOCAL_BINS, dtype=np.int64),
    )
    return path


def _make_index(root: Path, n: int = 30) -> list[dict]:
    rows = []
    for i in range(n):
        sid = f"q:t:{1000 + i}:{1}"
        path = _make_npz(root, sid, seed=i, transit=i % 2 == 0)
        rows.append(
            {
                "sample_id": sid,
                "kepid": str(1000 + i),
                "split": "validation" if i % 3 == 0 else "train",
                "label": 1 if i % 2 == 0 else 0,
                "array_path": str(path),
                "tce_period": 1.5 + i * 0.1,
                "tce_duration": 2.0 + i * 0.05,
                "tce_depth": 100.0 + i,
            }
        )
    index = root / "index.jsonl"
    with index.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return rows


def test_normalize_view_standardizes_and_pads(tmp_path: Path) -> None:
    from src.models.lc_dataset import _normalize_view

    flux = np.array([1.0, 2.0, 3.0], dtype=np.float64)
    counts = np.array([1, 1, 1])
    out = _normalize_view(flux, counts, 8)
    assert out.shape == (8,)
    assert out[3:].sum() == 0  # padded bins are zero
    assert abs(out[:3].mean()) < 1e-5  # standardized


def test_dataset_shapes(tmp_path: Path) -> None:
    rows = _make_index(tmp_path)
    stats = compute_tab_stats(filter_split(rows, "train"))
    ds = LCViewDataset(filter_split(rows, "train"), stats)
    item = ds[0]
    assert item["global"].shape == (1, GLOBAL_BINS)
    assert item["local"].shape == (1, LOCAL_BINS)
    assert item["tab"].shape == (3,)
    assert item["label"].item() in (0.0, 1.0)


def test_tab_vector_standardization(tmp_path: Path) -> None:
    rows = _make_index(tmp_path)
    stats = compute_tab_stats(filter_split(rows, "train"))
    v = tab_vector(rows[0], stats)
    assert np.isfinite(v).all()


def test_cnn_forward_shape() -> None:
    model = TceCNN()
    g = torch.randn(4, 1, GLOBAL_BINS)
    l = torch.randn(4, 1, LOCAL_BINS)
    out = model(g, l)
    assert out.shape == (4,)
    assert count_parameters(model) > 1000


def test_evaluate_returns_aligned_outputs(tmp_path: Path) -> None:
    rows = _make_index(tmp_path)
    stats = compute_tab_stats(filter_split(rows, "train"))
    ds = LCViewDataset(rows, stats)
    loader = DataLoader(ds, batch_size=8)
    torch.manual_seed(0)
    out = evaluate(TceCNN(), loader, torch.device("cpu"))
    assert len(out["probabilities"]) == len(rows)
    assert len(out["ids"]) == len(rows)
    assert 0.0 <= min(out["probabilities"]) and max(out["probabilities"]) <= 1.0


def test_train_cnn_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.models.train_cnn import train_cnn

    monkeypatch.chdir(tmp_path)
    _make_index(tmp_path, n=24)
    result = train_cnn(
        index_path=tmp_path / "index.jsonl",
        out_dir=tmp_path / "models/cnn",
        epochs=2,
        batch_size=8,
        patience=2,
    )
    assert (tmp_path / "models/cnn/cnn_best.pt").is_file()
    assert (tmp_path / "models/cnn/cnn_metrics.json").is_file()
    assert result["rows"]["train"] > 0
    assert result["seed_audit"]["runs"] == 1


def test_grouped_folds_disjoint_by_star() -> None:
    from src.models.fusion import grouped_folds

    rows = [
        {"kepid": str(100 + (i % 12)), "label": (i // 12) % 2, "split": "train"} for i in range(48)
    ]
    folds = grouped_folds(rows, k=4)
    seen_val: set[int] = set()
    for train_idx, val_idx in folds:
        assert not seen_val.intersection(val_idx)
        seen_val.update(val_idx)
        train_stars = {rows[i]["kepid"] for i in train_idx}
        val_stars = {rows[i]["kepid"] for i in val_idx}
        assert not train_stars.intersection(val_stars)
    assert seen_val == set(range(48))
