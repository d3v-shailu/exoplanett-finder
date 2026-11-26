"""Load and validate the central pipeline configuration (config.yaml)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Mapping

try:
    import yaml
except ImportError as error:  # pragma: no cover - depends on environment
    raise ImportError(
        "PyYAML is required to read config.yaml; install it with: pip install pyyaml"
    ) from error

DEFAULT_CONFIG_PATH = Path("config.yaml")

_REQUIRED_SECTIONS = ("data", "labels", "split", "features", "model", "outputs")


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load config.yaml and validate its required sections and keys."""
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"Config file does not exist: {config_path}")
    with config_path.open("r", encoding="utf-8") as source:
        config = yaml.safe_load(source)
    if not isinstance(config, Mapping):
        raise ValueError(f"Config root must be a mapping: {config_path}")
    config = copy.deepcopy(dict(config))
    for section in _REQUIRED_SECTIONS:
        if section not in config:
            raise ValueError(f"Config is missing required section: {section}")
    mapping = config["labels"].get("mapping", {})
    if set(mapping.values()) != {0, 1}:
        raise ValueError("labels.mapping must encode exactly the binary labels 0 and 1")
    if config["model"].get("threshold", 0.5) <= 0 or config["model"]["threshold"] >= 1:
        raise ValueError("model.threshold must be strictly between 0 and 1")
    return config


def data_paths(config: Mapping[str, Any]) -> dict[str, Path]:
    """Return the data-section paths as Path objects."""
    return {key: Path(value) for key, value in config["data"].items() if isinstance(value, str)}
