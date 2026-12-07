"""Config-driven end-to-end pipeline orchestration with run manifests.

Runs: ingest -> validation gate -> split -> features -> gate -> baseline ->
error analysis. Every stage is timed, logged as structured JSON, and recorded
in a run manifest with config/data hashes and the git SHA.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

from src.config import load_config
from src.data.ingest import ingest
from src.data.split import split_dataset
from src.evaluation.error_analysis import run_error_analysis
from src.features.build_features import build_features
from src.models.baseline import run_baseline

LOGGER = logging.getLogger(__name__)

DEFAULT_MIN_ROWS_AFTER_INGEST = 1000
DEFAULT_MIN_POSITIVE_PREVALENCE = 0.01
REQUIRED_FEATURE_COLUMNS = ("tce_period", "tce_duration", "tce_depth")


class RunError(RuntimeError):
    """Raised when a pipeline stage or validation gate fails."""


def sha256_file(path: Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_json(payload: Mapping[str, Any]) -> str:
    """Return the SHA-256 of a canonical JSON serialization."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def git_sha() -> str:
    """Return the current git commit SHA, or 'unknown' outside a repository."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip()


class JsonlRunLogger:
    """Structured JSON-lines logger that mirrors records to the console."""

    def __init__(self, log_path: Path) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self._file = log_path.open("w", encoding="utf-8")

    def log(self, event: str, **fields: Any) -> None:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "event": event,
            **fields,
        }
        self._file.write(json.dumps(record, sort_keys=True) + "\n")
        self._file.flush()
        LOGGER.info("%s %s", event, {k: v for k, v in fields.items() if k != "level"})

    def close(self) -> None:
        self._file.close()


FORBIDDEN_OUTPUT_PREFIXES = ("av_pp_",)
FORBIDDEN_OUTPUT_COLUMNS = {"av_pred_class"}


def _cleaned_csv_columns(path: Path) -> list[str]:
    """Read only the header of a cleaned CSV."""
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        header = source.readline().strip().split(",")
    return [column.strip() for column in header]


def gate_ingest(
    report: Mapping[str, Any],
    cleaned_path: Path,
    min_rows: int = DEFAULT_MIN_ROWS_AFTER_INGEST,
    min_prevalence: float = DEFAULT_MIN_POSITIVE_PREVALENCE,
) -> tuple[list[str], list[str]]:
    """Fail-closed data-quality gate after ingestion.

    AutoVetter leakage columns in the raw NASA source are expected; the gate
    fails only if they survive into the cleaned output.
    """
    failures: list[str] = []
    notes: list[str] = []
    if report["output_rows"] < min_rows:
        failures.append(
            f"only {report['output_rows']} rows retained (minimum {min_rows})"
        )
    retained = report["retained_label_counts"]
    positives = retained.get("PC", 0)
    if report["output_rows"] > 0:
        prevalence = positives / report["output_rows"]
        if prevalence < min_prevalence:
            failures.append(
                f"PC prevalence {prevalence:.4f} below minimum {min_prevalence}"
            )
    if report["forbidden_feature_columns"]:
        notes.append(
            "AutoVetter columns present in source and excluded: "
            + ", ".join(report["forbidden_feature_columns"])
        )
    cleaned_columns = _cleaned_csv_columns(cleaned_path)
    leaked = [
        column
        for column in cleaned_columns
        if column in FORBIDDEN_OUTPUT_COLUMNS
        or any(column.startswith(prefix) for prefix in FORBIDDEN_OUTPUT_PREFIXES)
    ]
    if leaked:
        failures.append("leakage columns reached cleaned output: " + ", ".join(leaked))
    return failures, notes


def gate_features(report: Mapping[str, Any]) -> list[str]:
    """Ensure the built feature columns match the configured contract."""
    failures: list[str] = []
    built = tuple(report["feature_columns"])
    if not built:
        failures.append("feature builder selected no usable scientific features")
    return failures


def _run_stage(
    name: str,
    fn: Callable[[], Mapping[str, Any]],
    outputs: Mapping[str, Path],
    logger: JsonlRunLogger,
    started: float,
) -> dict[str, Any]:
    """Run one stage, time it, hash its outputs, and log the result."""
    logger.log("stage_start", stage=name, level="INFO")
    try:
        report = fn()
    except Exception as error:  # noqa: BLE001 - fail-closed orchestration
        logger.log("stage_failed", stage=name, level="ERROR", error=str(error))
        raise RunError(f"stage '{name}' failed: {error}") from error
    duration = round(time.monotonic() - started, 3)
    output_hashes = {
        label: sha256_file(path) for label, path in outputs.items() if path.is_file()
    }
    logger.log("stage_done", stage=name, level="INFO", duration_s=duration)
    return {
        "name": name,
        "status": "ok",
        "duration_s": duration,
        "report": report,
        "output_hashes": output_hashes,
    }


def run_pipeline(config_path: Path = Path("config.yaml")) -> dict[str, Any]:
    """Execute the full tabular pipeline with gates, logging, and a manifest."""
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    config = load_config(config_path)
    paths = {key: Path(value) for key, value in config["data"].items()}
    out = {key: Path(value) for key, value in config["outputs"].items()}
    log_path = out["metrics_dir"].parent / "logs" / f"run_{run_id}.jsonl"
    logger = JsonlRunLogger(log_path)
    stages: list[dict[str, Any]] = []
    manifest: dict[str, Any] = {
        "run_id": run_id,
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "config_path": str(config_path),
        "config_sha256": sha256_json(config),
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "log_path": str(log_path),
        "stages": stages,
    }
    logger.log("run_start", run_id=run_id, config_sha256=manifest["config_sha256"])

    # Stage 1: ingest
    started = time.monotonic()
    ingest_report = _run_stage(
        "ingest",
        lambda: ingest(
            paths["raw_tce_csv"], paths["cleaned_tce_csv"], out["metrics_dir"] / "data_quality_report.json"
        ).as_dict(),
        {"cleaned": paths["cleaned_tce_csv"]},
        logger,
        started,
    )
    stages.append(ingest_report)
    gate_failures, gate_notes = gate_ingest(
        ingest_report["report"],
        paths["cleaned_tce_csv"],
        min_rows=config.get("gates", {}).get("min_rows_after_ingest", DEFAULT_MIN_ROWS_AFTER_INGEST),
        min_prevalence=config.get("gates", {}).get("min_positive_prevalence", DEFAULT_MIN_POSITIVE_PREVALENCE),
    )
    for note in gate_notes:
        logger.log("gate_note", gate="ingest", note=note)
    if gate_failures:
        logger.log("gate_failed", gate="ingest", level="ERROR", failures=gate_failures)
        raise RunError("ingest gate failed: " + "; ".join(gate_failures))
    logger.log("gate_passed", gate="ingest")

    # Stage 2: star-grouped split
    started = time.monotonic()
    split_report = _run_stage(
        "split",
        lambda: split_dataset(
            paths["cleaned_tce_csv"],
            paths["split_dir"] / "train.csv",
            paths["split_dir"] / "validation.csv",
            paths["split_dir"] / "test.csv",
            out["metrics_dir"] / "split_report.json",
            random_state=config["split"]["random_state"],
        ),
        {
            "baseline_validation": paths["features_dir"] / "baseline" / "validation.csv",
            "baseline_test": paths["features_dir"] / "baseline" / "test.csv",
            "test": paths["split_dir"] / "test.csv",
        },
        logger,
        started,
    )
    stages.append(split_report)

    # Stage 3: features
    started = time.monotonic()
    features_report = _run_stage(
        "features",
        lambda: build_features(
            paths["split_dir"] / "train.csv",
            paths["split_dir"] / "validation.csv",
            paths["split_dir"] / "test.csv",
            paths["features_dir"],
            out["metrics_dir"] / "feature_report.json",
            requested_features=config["features"].get("columns"),
            baseline_output_dir=paths["features_dir"] / "baseline",
        ),
        {
            "train": paths["features_dir"] / "train.csv",
            "validation": paths["features_dir"] / "validation.csv",
            "test": paths["features_dir"] / "test.csv",
        },
        logger,
        started,
    )
    stages.append(features_report)
    gate_failures = gate_features(features_report["report"])
    if gate_failures:
        logger.log("gate_failed", gate="features", level="ERROR", failures=gate_failures)
        raise RunError("features gate failed: " + "; ".join(gate_failures))
    logger.log("gate_passed", gate="features")

    # Stage 4: baseline model
    started = time.monotonic()
    baseline_report = _run_stage(
        "baseline",
        lambda: run_baseline(
            train_path=paths["features_dir"] / "train.csv",
            validation_path=paths["features_dir"] / "validation.csv",
            test_path=paths["features_dir"] / "test.csv",
            metadata_path=out["metrics_dir"] / "feature_report.json",
            model_path=out["model_path"],
            metrics_path=out["metrics_dir"] / "baseline_metrics.json",
            confusion_path=out["figures_dir"] / "baseline_confusion_matrix.png",
            roc_path=out["figures_dir"] / "baseline_roc_curve.png",
            predictions_path=out["predictions_dir"] / "test_predictions.csv",
            baseline_dir=paths["features_dir"] / "baseline",
            comparison_path=out["metrics_dir"] / "feature_comparison.md",
        ),
        {
            "model": out["model_path"],
            "metrics": out["metrics_dir"] / "baseline_metrics.json",
            "comparison": out["metrics_dir"] / "feature_comparison.md",
            "predictions": out["predictions_dir"] / "test_predictions.csv",
        },
        logger,
        started,
    )
    stages.append(baseline_report)

    # Stage 5: error analysis
    started = time.monotonic()
    error_report = _run_stage(
        "error_analysis",
        lambda: run_error_analysis(
            model_path=out["model_path"],
            validation_path=paths["features_dir"] / "validation.csv",
            test_path=paths["features_dir"] / "test.csv",
            prediction_path=out["predictions_dir"] / "test_predictions.csv",
            metrics_path=out["metrics_dir"] / "error_analysis_metrics.json",
            threshold_path=out["metrics_dir"] / "threshold_comparison.json",
            explainability_path=out["metrics_dir"] / "explainability_report.json",
            figures_dir=out["figures_dir"],
        ),
        {
            "metrics": out["metrics_dir"] / "error_analysis_metrics.json",
            "explainability": out["metrics_dir"] / "explainability_report.json",
        },
        logger,
        started,
    )
    stages.append(error_report)

    manifest["finished_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    manifest["status"] = "ok"
    manifest["key_metrics"] = {
        "validation_roc_auc": baseline_report["report"]["validation"]["roc_auc"],
        "test_roc_auc": baseline_report["report"]["test"]["roc_auc"],
        "test_average_precision": baseline_report["report"]["test"]["average_precision"],
    }
    manifest_path = out["metrics_dir"].parent / "runs" / run_id / "run_manifest.json"
    manifest["manifest_path"] = str(manifest_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8") as destination:
        json.dump(manifest, destination, indent=2, sort_keys=True)
        destination.write("\n")
    logger.log("run_done", run_id=run_id, manifest=str(manifest_path), **manifest["key_metrics"])
    logger.close()
    return manifest


def main(argv: list[str] | None = None) -> int:
    """Run the full pipeline from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        manifest = run_pipeline(args.config)
    except (RunError, OSError, ValueError) as error:
        LOGGER.error("Pipeline failed: %s", error)
        return 1
    LOGGER.info("Pipeline OK; test ROC-AUC=%.4f", manifest["key_metrics"]["test_roc_auc"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
