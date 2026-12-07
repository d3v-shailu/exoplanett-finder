"""Build leakage-safe numerical features from grouped Kepler splits."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
from pathlib import Path
from typing import Mapping, Sequence

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

LOGGER = logging.getLogger(__name__)
TARGET_COLUMN = "label"
GROUP_COLUMN = "kepid"
ORIGINAL_LABEL_COLUMN = "av_training_set"
BASELINE_FEATURES = ("tce_period", "tce_duration", "tce_depth")
OPTIONAL_RAW_FEATURES = (
    "tce_time0bk", "tce_depth_err", "tce_period_err", "tce_duration_err",
    "tce_model_snr", "tce_mesmad", "tce_maxmes", "tce_minmes",
    "tce_prad", "tce_sma", "tce_eqt",
    "tce_steff", "tce_sradius", "tce_slogg",
)
SOLAR_LOGG = 4.438  # cgs; stellar mass from surface gravity: M/Msun = 10^(logg - logg_sun) * (R/Rsun)^2
DERIVED_FEATURES = (
    "planet_radius_est", "stellar_mass_est", "semi_major_axis", "insolation",
    "depth_duration_ratio", "snr_proxy",
)
PREFERRED_FEATURES = (*BASELINE_FEATURES, *OPTIONAL_RAW_FEATURES, *DERIVED_FEATURES)
FORBIDDEN_PREFIXES = ("av_pp_",)
FORBIDDEN_COLUMNS = {GROUP_COLUMN, TARGET_COLUMN, ORIGINAL_LABEL_COLUMN, "av_pred_class"}


def read_split(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read one split and validate its required audit columns."""
    if not path.is_file():
        raise FileNotFoundError(f"Split file does not exist: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        columns = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    if not columns or not rows:
        raise ValueError(f"Split must contain a header and rows: {path}")
    missing = [column for column in (GROUP_COLUMN, TARGET_COLUMN) if column not in columns]
    if missing:
        raise ValueError(f"{path} is missing required columns: {', '.join(missing)}")
    return columns, rows


def select_features(columns: Sequence[str]) -> tuple[list[str], list[str]]:
    """Select preferred scientific measurements and report unavailable ones."""
    available = [column for column in PREFERRED_FEATURES if column in columns]
    missing = [column for column in PREFERRED_FEATURES if column not in columns]
    if not available:
        raise ValueError("No supported scientific feature columns are available")
    forbidden = [
        column
        for column in columns
        if column in FORBIDDEN_COLUMNS
        or any(column.startswith(prefix) for prefix in FORBIDDEN_PREFIXES)
    ]
    leakage = set(available).intersection(forbidden)
    if leakage:
        raise ValueError(f"Selected features overlap excluded columns: {sorted(leakage)}")
    return available, missing


def _derive_physics_features(rows: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    """Add unit-aware physics features; unavailable/invalid inputs remain missing."""
    derived_rows: list[dict[str, str]] = []
    for row in rows:
        result = dict(row)
        def number(name: str) -> float | None:
            try:
                value = float((row.get(name) or "").strip())
            except (ValueError, TypeError):
                return None
            return value if math.isfinite(value) else None

        period, depth, duration = number("tce_period"), number("tce_depth"), number("tce_duration")
        radius, temperature, depth_err = (
            number("tce_sradius") if "tce_sradius" in row else number("koi_srad"),
            number("tce_steff") if "tce_steff" in row else number("koi_steff"),
            number("tce_depth_err"),
        )
        mass = number("koi_smass") if "koi_smass" in row else None
        logg = number("tce_slogg") if "tce_slogg" in row else number("koi_slogg")
        if mass is None and logg is not None and logg > 0 and radius is not None and radius > 0:
            # M/Msun = 10^(logg - logg_sun) * (R/Rsun)^2 (from g = GM/R^2)
            mass = (10.0 ** (logg - SOLAR_LOGG)) * radius ** 2
        if radius is not None and radius >= 0 and depth is not None and depth >= 0:
            result["planet_radius_est"] = str(radius * math.sqrt(depth / 1_000_000.0))
        else:
            result["planet_radius_est"] = ""
        result["stellar_mass_est"] = str(mass) if mass is not None and mass > 0 else ""
        if period is not None and period > 0 and mass is not None and mass > 0:
            # Kepler's third law in solar/AU/year units; period is supplied in days.
            axis = (mass * (period / 365.25) ** 2) ** (1.0 / 3.0)
            result["semi_major_axis"] = str(axis)
            if temperature is not None and temperature > 0 and radius is not None and radius > 0:
                result["insolation"] = str((radius ** 2) * (temperature / 5772.0) ** 4 / axis ** 2)
            else:
                result["insolation"] = ""
        else:
            result["semi_major_axis"] = ""
            result["insolation"] = ""
        result["depth_duration_ratio"] = str(depth / duration) if depth is not None and duration is not None and duration > 0 else ""
        result["snr_proxy"] = str(depth / depth_err) if depth is not None and depth_err is not None and depth_err > 0 else ""
        derived_rows.append(result)
    return derived_rows


def _numeric_matrix(
    rows: Sequence[Mapping[str, str]], feature_columns: Sequence[str]
) -> tuple[np.ndarray, dict[str, int], dict[str, int]]:
    """Convert measurements to finite floats, marking invalid values as missing."""
    values: list[list[float]] = []
    missing_counts = {column: 0 for column in feature_columns}
    invalid_counts = {column: 0 for column in feature_columns}
    for row in rows:
        numeric_row: list[float] = []
        for column in feature_columns:
            raw = (row.get(column) or "").strip()
            if not raw:
                missing_counts[column] += 1
                numeric_row.append(np.nan)
                continue
            try:
                value = float(raw)
            except ValueError:
                invalid_counts[column] += 1
                numeric_row.append(np.nan)
                continue
            if not math.isfinite(value):
                invalid_counts[column] += 1
                numeric_row.append(np.nan)
            else:
                numeric_row.append(value)
        values.append(numeric_row)
    return np.asarray(values, dtype=float), missing_counts, invalid_counts


def _has_finite_value(
    rows: Sequence[Mapping[str, str]], column: str
) -> bool:
    """Return whether a column contains at least one finite numeric value."""
    for row in rows:
        try:
            value = float((row.get(column) or "").strip())
        except (ValueError, TypeError):
            continue
        if math.isfinite(value):
            return True
    return False


class FeaturePreprocessor:
    """Training-fitted median imputer and standard scaler."""

    def __init__(self, feature_columns: Sequence[str]) -> None:
        """Create an unfitted preprocessor for the selected columns."""
        self.feature_columns = list(feature_columns)
        self.imputer = SimpleImputer(strategy="median")
        self.scaler = StandardScaler()
        self.fitted = False

    def fit_transform(self, values: np.ndarray) -> np.ndarray:
        """Fit both transformations on training values and transform them."""
        if values.shape[1] != len(self.feature_columns):
            raise ValueError("Feature matrix width does not match selected features")
        imputed = self.imputer.fit_transform(values)
        transformed = self.scaler.fit_transform(imputed)
        self.fitted = True
        return transformed

    def transform(self, values: np.ndarray) -> np.ndarray:
        """Transform values using parameters already fitted on training data."""
        if not self.fitted:
            raise RuntimeError("Feature preprocessing must be fitted on training data first")
        return self.scaler.transform(self.imputer.transform(values))

    def metadata(self) -> dict[str, object]:
        """Return fitted preprocessing parameters for reproducibility."""
        if not self.fitted:
            raise RuntimeError("Cannot report an unfitted preprocessor")
        return {
            "fit_on": "train",
            "imputation": "median",
            "imputer_statistics": {
                column: float(value)
                for column, value in zip(self.feature_columns, self.imputer.statistics_)
            },
            "scaler_mean": {
                column: float(value)
                for column, value in zip(self.feature_columns, self.scaler.mean_)
            },
            "scaler_scale": {
                column: float(value)
                for column, value in zip(self.feature_columns, self.scaler.scale_)
            },
        }


def transform_split(
    rows: Sequence[Mapping[str, str]],
    feature_columns: Sequence[str],
    preprocessor: FeaturePreprocessor,
    fit: bool = False,
) -> tuple[list[dict[str, int | float | str]], dict[str, object]]:
    """Transform one split while preserving audit identifiers and target."""
    matrix, missing_counts, invalid_counts = _numeric_matrix(rows, feature_columns)
    transformed = (
        preprocessor.fit_transform(matrix) if fit else preprocessor.transform(matrix)
    )
    output: list[dict[str, int | float | str]] = []
    for row, values in zip(rows, transformed):
        record: dict[str, int | float | str] = {
            GROUP_COLUMN: row[GROUP_COLUMN],
            TARGET_COLUMN: row[TARGET_COLUMN],
        }
        if ORIGINAL_LABEL_COLUMN in row:
            record[ORIGINAL_LABEL_COLUMN] = row[ORIGINAL_LABEL_COLUMN]
        record.update({column: float(value) for column, value in zip(feature_columns, values)})
        output.append(record)
    return output, {
        "row_count": len(rows),
        "missing_values": missing_counts,
        "invalid_numeric_values": invalid_counts,
    }


def write_rows(rows: Sequence[Mapping[str, object]], path: Path, columns: Sequence[str]) -> None:
    """Write transformed feature rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def build_features(
    train_path: Path = Path("data/processed/train.csv"),
    validation_path: Path = Path("data/processed/validation.csv"),
    test_path: Path = Path("data/processed/test.csv"),
    output_dir: Path = Path("data/processed/features"),
    report_path: Path = Path("outputs/metrics/feature_report.json"),
    requested_features: Sequence[str] | None = None,
    baseline_output_dir: Path | None = None,
) -> dict[str, object]:
    """Build and save leakage-safe features for all three data splits."""
    train_columns, train_rows = read_split(train_path)
    validation_columns, validation_rows = read_split(validation_path)
    test_columns, test_rows = read_split(test_path)
    if train_columns != validation_columns or train_columns != test_columns:
        raise ValueError("Train, validation, and test schemas must match")
    train_rows, validation_rows, test_rows = tuple(
        _derive_physics_features(rows) for rows in (train_rows, validation_rows, test_rows)
    )
    available_columns = list(train_columns)
    available_columns.extend(name for name in DERIVED_FEATURES if name not in available_columns)
    feature_columns, missing_features = select_features(available_columns)
    if requested_features is not None:
        invalid_requested = [
            name for name in requested_features
            if name in FORBIDDEN_COLUMNS or any(name.startswith(prefix) for prefix in FORBIDDEN_PREFIXES)
        ]
        if invalid_requested:
            raise ValueError(f"Requested features include blocked leakage columns: {invalid_requested}")
        missing_requested = [name for name in requested_features if name not in PREFERRED_FEATURES]
        if missing_requested:
            raise ValueError(f"Unsupported requested features: {missing_requested}")
        missing_features.extend(name for name in requested_features if name not in available_columns)
        feature_columns = [name for name in requested_features if name in available_columns]
        if not feature_columns:
            LOGGER.warning("Configured features are unavailable; using discovered scientific features")
            feature_columns, _ = select_features(available_columns)
    invalid_optional_features = [
        column
        for column in feature_columns
        if not _has_finite_value(train_rows, column)
    ]
    for column in invalid_optional_features:
        feature_columns.remove(column)
        if requested_features is not None:
            missing_features.append(f"{column} (no valid training values)")
    if not feature_columns:
        feature_columns = [
            name for name in available_columns if name in PREFERRED_FEATURES
            and _has_finite_value(train_rows, name)
        ]
    if not feature_columns:
        raise ValueError("No supported scientific features have valid training values")
    preprocessor = FeaturePreprocessor(feature_columns)
    transformed_train, train_quality = transform_split(train_rows, feature_columns, preprocessor, fit=True)
    # Keep a canonical three-column artifact for an apples-to-apples comparison.
    baseline_output_dir = baseline_output_dir or output_dir / "baseline"
    if set(BASELINE_FEATURES).issubset(feature_columns):
        legacy_preprocessor = FeaturePreprocessor(BASELINE_FEATURES)
        legacy_train, _ = transform_split(train_rows, BASELINE_FEATURES, legacy_preprocessor, fit=True)
        write_rows(legacy_train, baseline_output_dir / "train.csv", [GROUP_COLUMN, *BASELINE_FEATURES, ORIGINAL_LABEL_COLUMN, TARGET_COLUMN])
        for split_name, split_rows in (("validation", validation_rows), ("test", test_rows)):
            legacy_rows, _ = transform_split(split_rows, BASELINE_FEATURES, legacy_preprocessor)
            write_rows(legacy_rows, baseline_output_dir / f"{split_name}.csv", [GROUP_COLUMN, *BASELINE_FEATURES, ORIGINAL_LABEL_COLUMN, TARGET_COLUMN])
    transformed_validation, validation_quality = transform_split(validation_rows, feature_columns, preprocessor)
    transformed_test, test_quality = transform_split(test_rows, feature_columns, preprocessor)
    output_columns = [GROUP_COLUMN, *feature_columns, ORIGINAL_LABEL_COLUMN, TARGET_COLUMN]
    for rows, path in (
        (transformed_train, output_dir / "train.csv"),
        (transformed_validation, output_dir / "validation.csv"),
        (transformed_test, output_dir / "test.csv"),
    ):
        write_rows(rows, path, output_columns)
    report: dict[str, object] = {
        "input_paths": {
            "train": str(train_path),
            "validation": str(validation_path),
            "test": str(test_path),
        },
        "feature_columns": feature_columns,
        "missing_requested_features": missing_features,
        "excluded_columns": sorted(
            column
            for column in train_columns
            if column in FORBIDDEN_COLUMNS
            or any(column.startswith(prefix) for prefix in FORBIDDEN_PREFIXES)
        ),
        "audit_columns": [GROUP_COLUMN, ORIGINAL_LABEL_COLUMN, TARGET_COLUMN],
        "target_column": TARGET_COLUMN,
        "preprocessing": preprocessor.metadata(),
        "quality": {
            "train": train_quality,
            "validation": validation_quality,
            "test": test_quality,
        },
    }
    write_report(report, report_path)
    LOGGER.info("Built features %s; depth available=%s", feature_columns, "tce_depth" in feature_columns)
    return report


def write_report(report: Mapping[str, object], path: Path) -> None:
    """Write feature metadata as deterministic JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as destination:
        json.dump(report, destination, indent=2, sort_keys=True)
        destination.write("\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Run feature construction from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, default=Path("data/processed/train.csv"))
    parser.add_argument("--validation", type=Path, default=Path("data/processed/validation.csv"))
    parser.add_argument("--test", type=Path, default=Path("data/processed/test.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("data/processed/features"))
    parser.add_argument("--report", type=Path, default=Path("outputs/metrics/feature_report.json"))
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        build_features(args.train, args.validation, args.test, args.output_dir, args.report)
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.error("Feature construction failed: %s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
