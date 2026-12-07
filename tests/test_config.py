"""Tests for the central config loader."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.config import load_config


def _write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


VALID_CONFIG = """
data:
  raw_tce_csv: data/raw/tce/q1_q17_dr24_tce.csv
  cleaned_tce_csv: data/processed/cleaned_tce.csv
labels:
  mapping:
    PC: 1
    AFP: 0
    NTP: 0
split:
  random_state: 42
features:
  columns: [tce_period, tce_duration, tce_depth]
model:
  threshold: 0.5
outputs:
  metrics_dir: outputs/metrics
"""


def test_load_config_returns_all_sections(tmp_path: Path) -> None:
    config = load_config(_write_config(tmp_path, VALID_CONFIG))
    assert set(config) >= {"data", "labels", "split", "features", "model", "outputs"}
    assert config["labels"]["mapping"] == {"PC": 1, "AFP": 0, "NTP": 0}


def test_load_config_rejects_missing_section(tmp_path: Path) -> None:
    broken = VALID_CONFIG.replace("outputs:", "removed:")
    with pytest.raises(ValueError, match="outputs"):
        load_config(_write_config(tmp_path, broken))


def test_load_config_rejects_bad_label_mapping(tmp_path: Path) -> None:
    broken = VALID_CONFIG.replace("AFP: 0", "AFP: 2")
    with pytest.raises(ValueError, match="binary"):
        load_config(_write_config(tmp_path, broken))


def test_load_config_rejects_bad_threshold(tmp_path: Path) -> None:
    broken = VALID_CONFIG.replace("threshold: 0.5", "threshold: 1.5")
    with pytest.raises(ValueError, match="threshold"):
        load_config(_write_config(tmp_path, broken))


def test_project_config_yaml_is_valid() -> None:
    config = load_config(Path("config.yaml"))
    assert config["split"]["random_state"] == 42
    assert config["features"]["columns"][:3] == ["tce_period", "tce_duration", "tce_depth"]
    assert "tce_mesmad" in config["features"]["columns"]
