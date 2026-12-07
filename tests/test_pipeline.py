"""End-to-end tests for the pipeline orchestrator on a tiny synthetic dataset."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from src.pipeline import RunError, gate_features, gate_ingest, run_pipeline, sha256_file

STARS = 40
CONFIG_TEMPLATE = """
data:
  raw_tce_csv: {raw}
  cleaned_tce_csv: {cleaned}
  split_dir: {split_dir}
  features_dir: {features_dir}
  lightcurve_cache_dir: {root}/data/raw/lightcurves
  lightcurve_out_dir: {root}/data/processed/lightcurves_tce
labels:
  mapping:
    PC: 1
    AFP: 0
    NTP: 0
split:
  random_state: 42
gates:
  min_rows_after_ingest: 10
  min_positive_prevalence: 0.01
features:
  columns: [tce_period, tce_duration, tce_depth]
  imputation: median
model:
  threshold: 0.5
  params:
    learning_rate: 0.1
    max_iter: 100
    max_leaf_nodes: 31
    random_state: 42
outputs:
  metrics_dir: {root}/outputs/metrics
  figures_dir: {root}/outputs/figures
  predictions_dir: {root}/outputs/predictions
  model_path: {root}/models/baseline_histgb.joblib
"""


def _write_synthetic_raw_csv(path: Path) -> None:
    """Write a small valid DR24-style TCE CSV with mixed star labels."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "kepid", "tce_period", "tce_time0bk", "tce_duration",
        "tce_depth", "tce_depth_err", "av_training_set",
    ]
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.writer(destination)
        writer.writerow(header)
        for star in range(1, STARS + 1):
            label = "PC" if star % 2 else ("AFP" if star % 4 else "NTP")
            for planet in range(1, 3):
                writer.writerow(
                    [
                        star * 101,
                        round(1.0 + 0.37 * star + planet, 5),
                        132.5,
                        round(2.0 + 0.1 * planet, 3),
                        round(100.0 * star, 2),
                        5.0,
                        label,
                    ]
                )


def _write_config(tmp_path: Path) -> Path:
    root = tmp_path.as_posix()
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        CONFIG_TEMPLATE.format(
            raw=f"{root}/data/raw/tce.csv",
            cleaned=f"{root}/data/processed/cleaned_tce.csv",
            split_dir=f"{root}/data/processed",
            features_dir=f"{root}/data/processed/features",
            root=root,
        ),
        encoding="utf-8",
    )
    return config_path


def test_run_pipeline_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_synthetic_raw_csv(tmp_path / "data/raw/tce.csv")
    config_path = _write_config(tmp_path)
    manifest = run_pipeline(config_path)
    assert manifest["status"] == "ok"
    assert [stage["name"] for stage in manifest["stages"]] == [
        "ingest", "split", "features", "baseline", "error_analysis",
    ]
    assert manifest["key_metrics"]["test_roc_auc"] >= 0.0
    manifest_file = Path(manifest["manifest_path"])
    assert manifest_file.is_file()
    on_disk = json.loads(manifest_file.read_text(encoding="utf-8"))
    assert on_disk["run_id"] == manifest["run_id"]
    # Every stage hashed at least one output artifact.
    assert all(stage["output_hashes"] for stage in manifest["stages"])
    # Structured log exists and is valid JSON lines.
    log_lines = Path(manifest["log_path"]).read_text(encoding="utf-8").strip().splitlines()
    assert any(json.loads(line)["event"] == "run_done" for line in log_lines)


def test_run_pipeline_manifest_records_hashes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_synthetic_raw_csv(tmp_path / "data/raw/tce.csv")
    config_path = _write_config(tmp_path)
    manifest = run_pipeline(config_path)
    cleaned = tmp_path / "data/processed/cleaned_tce.csv"
    ingest_stage = manifest["stages"][0]
    assert ingest_stage["output_hashes"]["cleaned"] == sha256_file(cleaned)


def test_gate_ingest_rejects_low_prevalence(tmp_path: Path) -> None:
    cleaned = tmp_path / "cleaned.csv"
    cleaned.write_text("kepid,tce_period,label\n1,2.0,0\n", encoding="utf-8")
    report = {
        "output_rows": 2000,
        "retained_label_counts": {"PC": 5, "AFP": 1995},
        "forbidden_feature_columns": [],
    }
    failures, _ = gate_ingest(report, tmp_path / "cleaned.csv")
    assert any("prevalence" in failure for failure in failures)


def test_gate_ingest_accepts_source_leakage_but_flags_output(tmp_path: Path) -> None:
    cleaned = tmp_path / "cleaned.csv"
    cleaned.write_text("kepid,tce_period,label\n1,2.0,0\n", encoding="utf-8")
    report = {
        "output_rows": 5000,
        "retained_label_counts": {"PC": 1000, "AFP": 4000},
        "forbidden_feature_columns": ["av_pred_class", "av_pp_pc"],
    }
    failures, notes = gate_ingest(report, cleaned)
    assert not failures  # excluded from source is fine
    assert any("av_pred_class" in note for note in notes)


def test_gate_ingest_rejects_leakage_in_cleaned_output(tmp_path: Path) -> None:
    cleaned = tmp_path / "cleaned.csv"
    cleaned.write_text("kepid,av_pred_class,av_pp_pc,label\n1,PC,0.9,0\n", encoding="utf-8")
    report = {
        "output_rows": 5000,
        "retained_label_counts": {"PC": 1000, "AFP": 4000},
        "forbidden_feature_columns": ["av_pred_class"],
    }
    failures, _ = gate_ingest(report, cleaned)
    assert any("av_pred_class" in failure for failure in failures)


def test_gate_features_accepts_expanded_and_rejects_empty() -> None:
    # U1: the feature set is config-driven; the gate only fails closed on an empty set.
    assert not gate_features({"feature_columns": ["tce_period", "tce_depth", "tce_model_snr"]})
    assert gate_features({"feature_columns": []})


def test_run_pipeline_fails_closed_on_bad_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    raw = tmp_path / "data/raw/tce.csv"
    _write_synthetic_raw_csv(raw)
    # Corrupt the raw CSV so ingestion rejects every row -> gate must fail the run.
    raw.write_text("kepid,tce_period,tce_time0bk,tce_duration,tce_depth,tce_depth_err,av_training_set\n", encoding="utf-8")
    config_path = _write_config(tmp_path)
    with pytest.raises(RunError, match="ingest"):
        run_pipeline(config_path)
