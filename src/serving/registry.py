"""Model registry: pin served artifacts to immutable, versioned directories.

Each version lives in ``models/registry/<version>/`` and contains the served
artifacts plus a ``metadata.json`` recording provenance (git SHA, source file
hashes, metrics, thresholds, feature columns). The API loads a pinned version
- never "whatever is currently in models/" - so a deployed model can always be
traced back to the run that produced it.

Usage::

    python -m src.serving.registry build     # register a new version
    python -m src.serving.registry list      # list registered versions
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)

REGISTRY_DIR = Path("models/registry")

# Artifact name in the registry -> default source path.
TABULAR_SOURCES: dict[str, Path] = {
    "tabular.joblib": Path("models/baseline_histgb.joblib"),
    "fusion_meta.pt": Path("models/fusion/fusion_meta.pt"),
    "cnn_best.pt": Path("models/cnn/cnn_best.pt"),
}
METRIC_SOURCES: dict[str, Path] = {
    "tabular": Path("outputs/metrics/baseline_metrics.json"),
    "fusion": Path("models/fusion/fusion_metrics.json"),
}


def sha256_of(path: Path) -> str:
    """SHA-256 hex digest of a file, streamed."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_sha() -> str | None:
    """Short git SHA of the working tree, or None outside a repo."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip() or None


def list_versions(registry_dir: Path = REGISTRY_DIR) -> list[dict[str, Any]]:
    """Summaries of every registered version, oldest first."""
    if not registry_dir.is_dir():
        return []
    versions = []
    for path in sorted(p for p in registry_dir.iterdir() if p.is_dir()):
        meta_path = path / "metadata.json"
        if not meta_path.is_file():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        versions.append(
            {
                "version": meta.get("version", path.name),
                "created_utc": meta.get("created_utc"),
                "git_sha": meta.get("git_sha"),
                "artifacts": sorted(meta.get("artifacts", {})),
            }
        )
    return versions


def resolve_version(
    requested: str | None, registry_dir: Path = REGISTRY_DIR
) -> tuple[str, Path]:
    """Resolve a version name (or None for latest) to (version, directory)."""
    if not registry_dir.is_dir() or not any(registry_dir.iterdir()):
        raise FileNotFoundError(
            f"No registered model versions in {registry_dir}; run "
            "`python -m src.serving.registry build` first"
        )
    if requested in (None, "", "latest"):
        requested = max(p.name for p in registry_dir.iterdir() if p.is_dir())
    directory = registry_dir / requested
    if not (directory / "metadata.json").is_file():
        raise FileNotFoundError(f"Model version not registered: {requested}")
    return requested, directory


def build_version(
    registry_dir: Path = REGISTRY_DIR,
    artifact_sources: dict[str, Path] | None = None,
    metric_sources: dict[str, Path] | None = None,
) -> dict[str, Any]:
    """Copy current artifacts into a new immutable version and write metadata."""
    artifact_sources = artifact_sources if artifact_sources is not None else TABULAR_SOURCES
    metric_sources = metric_sources if metric_sources is not None else METRIC_SOURCES
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = registry_dir / version
    if out_dir.exists():
        raise FileExistsError(f"Registry version already exists: {out_dir}")

    artifacts: dict[str, Any] = {}
    for name, source in artifact_sources.items():
        if not source.is_file():
            LOGGER.warning("Skipping missing artifact: %s", source)
            continue
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / name
        shutil.copy2(source, target)
        artifacts[name] = {
            "source": str(source),
            "source_sha256": sha256_of(source),
            "sha256": sha256_of(target),
            "bytes": target.stat().st_size,
        }
    if not artifacts:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise FileNotFoundError("No artifacts found to register")

    metrics: dict[str, Any] = {}
    for key, source in metric_sources.items():
        if source.is_file():
            try:
                metrics[key] = json.loads(source.read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                LOGGER.warning("Skipping unreadable metrics %s: %s", source, error)

    tabular_metrics = metrics.get("tabular", {})
    metadata: dict[str, Any] = {
        "version": version,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "artifacts": artifacts,
        "metrics": metrics,
        "feature_columns": tabular_metrics.get("feature_columns", []),
        "thresholds": {
            "tabular": (tabular_metrics.get("test") or {}).get("threshold"),
            "fusion": metrics.get("fusion", {}).get("threshold"),
        },
    }
    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    LOGGER.info("Registered model version %s (%d artifacts)", version, len(artifacts))
    return metadata


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "list"])
    parser.add_argument("--registry-dir", type=Path, default=REGISTRY_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.command == "build":
        metadata = build_version(args.registry_dir)
        print(json.dumps({"version": metadata["version"], "artifacts": sorted(metadata["artifacts"])}, indent=2))
    else:
        versions = list_versions(args.registry_dir)
        print(json.dumps(versions, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
