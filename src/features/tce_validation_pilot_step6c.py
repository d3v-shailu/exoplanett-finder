"""Fail-closed, offline verification helpers for the Step 6C canary."""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import subprocess
import zipfile
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np

from src.features.atomic_io import sha256_file

EXPECTED_ARRAY_COUNT = 127
EXPECTED_CACHE_COUNT = 76
EXPECTED_INVALID_BACKUP_COUNT = 1
EXPECTED_ARRAY_ROOT = "data/processed/lightcurves_tce/validation_pilot/"
EXPECTED_CACHE_ROOT = "data/raw/lightcurves/"
EXPECTED_INVALID_BACKUP = "data/raw/lightcurves/kic_7025526.npz.invalid"
RECOVERY_MODULES = {
    "src.features.tce_validation_pilot_run",
    "src.features.tce_validation_pilot_step6c",
}
RECOVERY_SCRIPTS = {
    "tce_validation_pilot_run.py",
    "tce_validation_pilot_step6c_canary.py",
}
SENSITIVE_PROCESS_NAMES = {
    "python.exe",
    "pythonw.exe",
    "py.exe",
    "powershell.exe",
    "pwsh.exe",
    "cmd.exe",
    "wsl.exe",
    "wslhost.exe",
}


def _relative_to_root(path: Path, root: Path) -> str:
    """Return a root-relative POSIX path for relative or absolute roots."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        # A relative non-dot root and an absolute path (or vice versa) cannot be
        # compared directly. Resolve both before deriving the relative path.
        return path.resolve().relative_to(root.resolve()).as_posix()


def _file_record(path: Path, root: Path) -> dict[str, Any]:
    """Return the relative path, size, and SHA-256 for one file."""
    return {
        "relative_path": _relative_to_root(path, root),
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }


def _inventory(paths: Iterable[Path], root: Path) -> dict[str, dict[str, Any]]:
    """Inventory files by relative path without modifying them."""
    return {
        record["relative_path"]: record
        for record in (_file_record(path, root) for path in paths if path.is_file())
    }


def _directories(paths: Iterable[Path], root: Path) -> set[str]:
    """Inventory directories by relative path without following file contents."""
    return {
        _relative_to_root(path, root)
        for path in paths
        if path.is_dir()
    }


def _allowed_directories(relative_files: Iterable[str]) -> set[str]:
    """Return every directory that is an ancestor of an allowed file."""
    allowed: set[str] = set()
    for relative in relative_files:
        parent = Path(relative).parent
        while parent.as_posix() not in {".", ""}:
            allowed.add(parent.as_posix())
            parent = parent.parent
    return allowed


def _baseline_map(
    entries: Iterable[Mapping[str, Any]],
    *,
    root: Path,
    expected_count: int,
    path_prefix: str,
    suffix: str,
    kind: str,
    strict_paths: bool,
    valid_statuses: set[str],
) -> dict[str, dict[str, Any]]:
    """Validate and normalize an immutable baseline section."""
    records = list(entries)
    if len(records) != expected_count:
        raise ValueError(
            f"Baseline must contain exactly {expected_count} {kind}; "
            f"found {len(records)}"
        )
    normalized: dict[str, dict[str, Any]] = {}
    sample_ids: set[str] = set()
    for entry in records:
        required = {"relative_path", "size_bytes", "sha256", "validation_status"}
        if not required.issubset(entry):
            raise ValueError(f"Malformed {kind} baseline record: {entry!r}")
        relative = str(entry["relative_path"])
        if relative in normalized:
            raise ValueError(f"Duplicate {kind} baseline path: {relative}")
        if (
            (strict_paths and not relative.startswith(path_prefix))
            or not relative.endswith(suffix)
        ):
            raise ValueError(f"Unexpected {kind} baseline path: {relative}")
        if int(entry["size_bytes"]) < 0:
            raise ValueError(f"Negative {kind} baseline size: {relative}")
        digest = str(entry["sha256"]).lower()
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError(f"Invalid {kind} baseline SHA-256: {relative}")
        if entry["validation_status"] not in valid_statuses:
            raise ValueError(f"Baseline {kind} is not valid: {relative}")
        path = root / relative
        if not path.is_file():
            raise ValueError(f"Baseline {kind} is missing: {relative}")
        sample_id = str(entry.get("sample_id", relative))
        if sample_id in sample_ids:
            raise ValueError(f"Duplicate {kind} sample ID: {sample_id}")
        sample_ids.add(sample_id)
        normalized[relative] = {
            "relative_path": relative,
            "size_bytes": int(entry["size_bytes"]),
            "sha256": digest,
        }
    return normalized


def validate_baseline(
    root: Path,
    baseline: Mapping[str, Any],
    *,
    expected_array_count: int = EXPECTED_ARRAY_COUNT,
    expected_cache_count: int = EXPECTED_CACHE_COUNT,
) -> dict[str, dict[str, dict[str, Any]]]:
    """Validate the complete Step 5E baseline before any canary operation."""
    arrays = _baseline_map(
        baseline.get("arrays", []),
        root=root,
        expected_count=expected_array_count,
        path_prefix=EXPECTED_ARRAY_ROOT,
        suffix=".npz",
        kind="array",
        strict_paths=expected_array_count == EXPECTED_ARRAY_COUNT,
        valid_statuses={"valid"},
    )
    caches = _baseline_map(
        baseline.get("caches", []),
        root=root,
        expected_count=expected_cache_count,
        path_prefix=EXPECTED_CACHE_ROOT,
        suffix=".npz",
        kind="cache",
        strict_paths=expected_cache_count == EXPECTED_CACHE_COUNT,
        valid_statuses={"valid", "valid_approved_cache"},
    )
    backups = list(baseline.get("invalid_backups", []))
    if len(backups) != EXPECTED_INVALID_BACKUP_COUNT:
        raise ValueError("Baseline must contain exactly one invalid backup")
    backup = backups[0]
    required = {"relative_path", "size_bytes", "sha256", "validation_status"}
    if not required.issubset(backup):
        raise ValueError("Malformed invalid-backup baseline record")
    if (
        expected_array_count == EXPECTED_ARRAY_COUNT
        and str(backup["relative_path"]) != EXPECTED_INVALID_BACKUP
    ):
        raise ValueError("Unexpected invalid-backup path")
    if backup["validation_status"] not in {"invalid", "invalid_backup"}:
        raise ValueError("Invalid backup baseline status must be 'invalid'")
    if int(backup["size_bytes"]) < 0:
        raise ValueError("Invalid backup baseline size is negative")
    digest = str(backup["sha256"]).lower()
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError("Invalid backup baseline SHA-256 is malformed")
    backup_path = root / str(backup["relative_path"])
    if not backup_path.is_file():
        raise ValueError("Invalid backup baseline file is missing")
    return {"arrays": arrays, "caches": caches, "invalid_backups": {"invalid": backup}}


def _compare_original_files(
    baseline: Mapping[str, Mapping[str, Any]],
    current: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare every baseline file individually, including size and digest."""
    deleted = sorted(set(baseline) - set(current))
    unexpected = sorted(set(current) - set(baseline))
    modified = sorted(
        path for path in set(baseline) & set(current)
        if (
            int(baseline[path]["size_bytes"]) != int(current[path]["size_bytes"])
            or str(baseline[path]["sha256"]) != str(current[path]["sha256"])
        )
    )
    return {
        "baseline_count": len(baseline),
        "current_count": len(current),
        "deleted": deleted,
        "unexpected": unexpected,
        "modified": modified,
        "all_original_files_match": not deleted and not modified and not unexpected,
    }


def verify_canary_integrity(
    root: Path,
    baseline: Mapping[str, Any],
    array_root: Path,
    cache_dir: Path,
    *,
    expected_array_path: Path,
    expected_cache_path: Path | None = None,
    expected_array_count: int = EXPECTED_ARRAY_COUNT,
    expected_cache_count: int = EXPECTED_CACHE_COUNT,
) -> dict[str, Any]:
    """Verify immutable files and explicitly permitted canary publications."""
    normalized = validate_baseline(
        root,
        baseline,
        expected_array_count=expected_array_count,
        expected_cache_count=expected_cache_count,
    )
    baseline_arrays = normalized["arrays"]
    baseline_caches = normalized["caches"]
    invalid_backup = normalized["invalid_backups"]["invalid"]
    invalid_backup_relative = str(invalid_backup["relative_path"])

    current_arrays = _inventory(array_root.rglob("*"), root)
    current_caches = _inventory(cache_dir.rglob("*"), root)
    current_invalid_backups = _inventory(cache_dir.rglob("*.invalid"), root)
    current_array_dirs = _directories(array_root.rglob("*"), root)
    current_cache_dirs = _directories(cache_dir.rglob("*"), root)

    unexpected_invalid_backups = sorted(
        set(current_invalid_backups) - {invalid_backup_relative}
    )
    expected_array_relative = _relative_to_root(expected_array_path, root)
    permitted_new_array = (
        expected_array_relative if expected_array_relative not in baseline_arrays else None
    )
    expected_cache_relative = (
        _relative_to_root(expected_cache_path, root)
        if expected_cache_path is not None
        else None
    )
    permitted_new_cache = (
        expected_cache_relative
        if expected_cache_relative is not None
        and expected_cache_relative not in baseline_caches
        else None
    )

    allowed_array_dirs = _allowed_directories(
        [*baseline_arrays, expected_array_relative]
    )
    allowed_cache_dirs = _allowed_directories(
        [*baseline_caches, *([expected_cache_relative] if expected_cache_relative else [])]
    )
    unexpected_array_dirs = sorted(current_array_dirs - allowed_array_dirs)
    unexpected_cache_dirs = sorted(current_cache_dirs - allowed_cache_dirs)

    array_comparison = _compare_original_files(
        baseline_arrays,
        {
            path: record
            for path, record in current_arrays.items()
            if path != permitted_new_array
        },
    )
    unexpected_arrays = sorted(
        set(array_comparison["unexpected"])
        - ({permitted_new_array} if permitted_new_array else set())
    )
    cache_comparison = _compare_original_files(
        baseline_caches,
        {
            path: record
            for path, record in current_caches.items()
            if path not in {permitted_new_cache, invalid_backup_relative}
        },
    )
    unexpected_caches = sorted(
        set(cache_comparison["unexpected"])
        - ({permitted_new_cache} if permitted_new_cache else set())
    )
    array_comparison["unexpected"] = unexpected_arrays
    array_comparison["unexpected_directories"] = unexpected_array_dirs
    array_comparison["all_original_files_match"] = not (
        array_comparison["deleted"]
        or array_comparison["modified"]
        or unexpected_arrays
        or unexpected_array_dirs
    )
    cache_comparison["unexpected"] = unexpected_caches
    cache_comparison["unexpected_directories"] = unexpected_cache_dirs
    cache_comparison["all_original_files_match"] = not (
        cache_comparison["deleted"]
        or cache_comparison["modified"]
        or unexpected_caches
        or unexpected_cache_dirs
    )

    invalid_path = root / invalid_backup_relative
    invalid_current = _file_record(invalid_path, root)
    invalid_match = (
        invalid_current["size_bytes"] == int(invalid_backup["size_bytes"])
        and invalid_current["sha256"] == str(invalid_backup["sha256"]).lower()
    )
    canary_array = (
        _file_record(expected_array_path, root)
        if expected_array_path.is_file()
        else None
    )
    canary_cache = (
        _file_record(expected_cache_path, root)
        if expected_cache_path is not None and expected_cache_path.is_file()
        else None
    )
    return {
        "arrays": array_comparison,
        "caches": cache_comparison,
        "invalid_backup": {"match": invalid_match, "record": invalid_current},
        "unexpected_invalid_backups": unexpected_invalid_backups,
        "invalid_backup_match": invalid_match,
        "canary_array": canary_array,
        "canary_cache": canary_cache,
        "canary_array_present": canary_array is not None,
        "canary_cache_present": canary_cache is not None,
        "all_checks_pass": (
            array_comparison["all_original_files_match"]
            and cache_comparison["all_original_files_match"]
            and invalid_match
            and not unexpected_invalid_backups
        ),
    }


def validate_canary_array(path: Path, expected: Mapping[str, Any]) -> dict[str, Any]:
    """Validate complete canary NPZ schema, scientific values, and metadata."""
    required = {
        "sample_id", "kepid", "split", "original_label", "binary_label",
        "tce_period", "tce_time0bk", "tce_duration",
        "global_phase", "global_flux", "global_counts",
        "local_phase", "local_flux", "local_counts",
    }
    details: dict[str, Any] = {
        "path": str(path),
        "valid": False,
        "sample_id": None,
        "kepid": None,
        "split": None,
        "original_label": None,
        "binary_label": None,
        "global_shape": None,
        "local_shape": None,
        "finite_populated_values": False,
        "empty_bins_are_nan": False,
        "counts_valid": False,
        "phase_values_finite": False,
    }
    try:
        with np.load(path, allow_pickle=False) as archive:
            if not required.issubset(archive.files):
                return details
            arrays = {key: np.asarray(archive[key]) for key in required}
            global_shape = arrays["global_flux"].shape
            local_shape = arrays["local_flux"].shape
            details.update(
                sample_id=str(arrays["sample_id"].item()),
                kepid=str(arrays["kepid"].item()),
                split=str(arrays["split"].item()),
                original_label=str(arrays["original_label"].item()),
                binary_label=int(arrays["binary_label"].item()),
                global_shape=list(global_shape),
                local_shape=list(local_shape),
            )
            shapes_valid = (
                global_shape == (2001,)
                and local_shape == (201,)
                and arrays["global_phase"].shape == (2001,)
                and arrays["global_counts"].shape == (2001,)
                and arrays["local_phase"].shape == (201,)
                and arrays["local_counts"].shape == (201,)
            )
            counts_valid = all(
                np.issubdtype(arrays[key].dtype, np.integer)
                and np.isfinite(arrays[key]).all()
                and (arrays[key] >= 0).all()
                for key in ("global_counts", "local_counts")
            )
            phase_values_finite = (
                np.isfinite(arrays["global_phase"]).all()
                and np.isfinite(arrays["local_phase"]).all()
            )
            finite_populated = (
                np.isfinite(arrays["global_flux"][arrays["global_counts"] > 0]).all()
                and np.isfinite(arrays["local_flux"][arrays["local_counts"] > 0]).all()
            )
            empty_are_nan = (
                np.isnan(arrays["global_flux"][arrays["global_counts"] == 0]).all()
                and np.isnan(arrays["local_flux"][arrays["local_counts"] == 0]).all()
            )
            scalars_valid = (
                details["binary_label"] in (0, 1)
                and np.isfinite(float(arrays["tce_period"].item()))
                and float(arrays["tce_period"].item()) > 0
                and np.isfinite(float(arrays["tce_time0bk"].item()))
                and np.isfinite(float(arrays["tce_duration"].item()))
                and float(arrays["tce_duration"].item()) > 0
            )
            details.update(
                finite_populated_values=bool(finite_populated),
                empty_bins_are_nan=bool(empty_are_nan),
                counts_valid=bool(counts_valid),
                phase_values_finite=bool(phase_values_finite),
            )
            details["valid"] = bool(
                shapes_valid
                and counts_valid
                and phase_values_finite
                and finite_populated
                and empty_are_nan
                and scalars_valid
                and details["sample_id"] == str(expected["sample_id"])
                and details["kepid"] == str(expected["kepid"])
                and details["split"] == str(expected["split"])
                and details["original_label"] == str(expected["original_label"])
                and details["binary_label"] == int(expected["binary_label"])
            )
    except (OSError, ValueError, TypeError, KeyError, zipfile.BadZipFile):
        return details
    return details


def _normalize_token(token: str) -> str:
    """Normalize a Windows command-line token for identity comparison."""
    return token.strip().strip("\"'").lower().replace("\\", "/")


RECOVERY_MODULE_BASENAMES = {module.rsplit(".", 1)[-1] for module in RECOVERY_MODULES}
SHELL_WRAPPER_SWITCHES = {
    "-command",
    "/command",
    "-c",
    "/c",
    "-encodedcommand",
    "/encodedcommand",
}


def _strip_quotes(token: str) -> str:
    """Remove balanced outer quotes and common Windows escapes from one token."""
    token = token.strip()
    while len(token) >= 2 and token[0] == token[-1] and token[0] in {'"', "'"}:
        token = token[1:-1].strip()
    return token.replace('\\"', '"').replace("\\'", "'")


def _tokenize(command_line: str) -> list[str]:
    """Tokenize a Windows command line without losing quoted payloads."""
    try:
        raw = shlex.split(command_line, posix=False)
    except ValueError as error:
        raise RuntimeError("Unparseable Windows process command line") from error
    tokens: list[str] = []
    for token in raw:
        cleaned = _strip_quotes(token)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _inline_is_recovery(code: str) -> bool:
    """Match recovery modules, split imports, and scripts inside inline code."""
    code = code.replace('\\"', '"').replace("\\'", "'")
    for token in (_normalize_token(item) for item in _tokenize(code)):
        if token in RECOVERY_MODULES:
            return True
        if token.rsplit("/", 1)[-1] in RECOVERY_SCRIPTS:
            return True
        if token.rsplit("/", 1)[-1] in {
            name + ".py" for name in RECOVERY_MODULE_BASENAMES
        }:
            return True
    lowered = code.lower().replace("\\", "/")
    for match in re.finditer(
        r"\bfrom\s+([a-z0-9_.]+)\s+import\s+([a-z0-9_,.\s]+)", lowered
    ):
        package = match.group(1).strip()
        for name in re.split(r"[,\s]+", match.group(2)):
            name = name.strip()
            if not name or name == "*":
                continue
            if f"{package}.{name}" in RECOVERY_MODULES:
                return True
            if name in RECOVERY_MODULES:
                return True
    for match in re.finditer(r"\bimport\s+([a-z0-9_.]+)", lowered):
        candidate = match.group(1).strip()
        if candidate in RECOVERY_MODULES:
            return True
    for match in re.finditer(
        r"run_module\s*\(\s*['\"]([a-z0-9_.]+)['\"]", lowered
    ):
        if match.group(1) in RECOVERY_MODULES:
            return True
    for script in RECOVERY_SCRIPTS:
        if re.search(
            rf"(?<![a-z0-9_]){re.escape(script.lower())}(?![a-z0-9_])", lowered
        ):
            return True
    return False


def _tokens_are_recovery(tokens: list[str], *, depth: int = 0) -> bool:
    """Match recovery invocations, unwrapping shell wrappers recursively."""
    if depth > 4:
        raise RuntimeError("Nested shell command depth exceeded")
    normalized = [_normalize_token(token) for token in tokens]
    index = 0
    while index < len(normalized):
        token = normalized[index]
        if token in SHELL_WRAPPER_SWITCHES:
            if index + 1 >= len(normalized):
                if token in {"-encodedcommand", "/encodedcommand"}:
                    raise RuntimeError("Encoded command switch without a payload")
                index += 1
                continue
            if token in {"-encodedcommand", "/encodedcommand"}:
                try:
                    decoded = base64.b64decode(
                        tokens[index + 1], validate=True
                    ).decode("utf-16-le", errors="strict")
                except (ValueError, UnicodeDecodeError) as error:
                    raise RuntimeError("Unparseable encoded command") from error
                if _tokens_are_recovery(_tokenize(decoded), depth=depth + 1):
                    return True
                index += 2
                continue
            payload_text = " ".join(tokens[index + 1:])
            if _tokens_are_recovery(
                _tokenize(payload_text), depth=depth + 1
            ) or _inline_is_recovery(payload_text):
                return True
            index += 1
            continue
        if token in {"-m", "/m"} and index + 1 < len(normalized):
            module = normalized[index + 1].removesuffix(".py")
            if module in RECOVERY_MODULES:
                return True
        if token in RECOVERY_MODULES:
            return True
        basename = token.rsplit("/", 1)[-1]
        if basename in RECOVERY_SCRIPTS:
            return True
        if basename in {name + ".py" for name in RECOVERY_MODULE_BASENAMES}:
            return True
        index += 1
    return False


def _parse_windows_process_output(output: str) -> list[dict[str, Any]]:
    """Parse the JSON-lines process listing emitted by PowerShell."""
    processes: list[dict[str, Any]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            pid = int(record["ProcessId"])
            name = str(record.get("Name", ""))
            command_line = record.get("CommandLine")
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
            raise RuntimeError("Untrusted Windows process enumeration output") from error
        if command_line is not None and not isinstance(command_line, str):
            raise RuntimeError("Windows process enumeration returned a non-text command line")
        processes.append({
            "pid": pid,
            "name": name,
            "command_line": command_line,
        })
    return processes


def _is_recovery_command(command_line: str) -> bool:
    """Match approved recovery modules, scripts, wrappers, and inline imports."""
    return _tokens_are_recovery(_tokenize(command_line))


def _default_excluded_pids() -> set[int]:
    """Exclude this process and its immediate parent from conflict detection."""
    excluded = {os.getpid()}
    try:
        excluded.add(os.getppid())
    except (AttributeError, OSError):
        pass
    return excluded


def active_recovery_processes(
    *,
    process_lines: Iterable[Mapping[str, Any] | tuple[int, str]] | None = None,
    excluded_pids: Iterable[int] | None = None,
) -> list[dict[str, Any]]:
    """Return other exact recovery processes; fail closed on sensitive nulls."""
    if process_lines is None:
        completed = subprocess.run(
            [
                "powershell", "-NoProfile", "-NonInteractive", "-Command",
                "Get-CimInstance Win32_Process | "
                "ForEach-Object { "
                "[pscustomobject]@{ProcessId=$_.ProcessId;Name=$_.Name;CommandLine=$_.CommandLine} | "
                "ConvertTo-Json -Compress }",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        if not completed.stdout.strip():
            raise RuntimeError("Windows process enumeration returned no data")
        records = _parse_windows_process_output(completed.stdout)
    else:
        records = []
        for item in process_lines:
            if isinstance(item, Mapping):
                records.append({
                    "pid": int(item["pid"]),
                    "name": str(item.get("name", "")),
                    "command_line": item.get("command_line"),
                })
            else:
                pid, command_line = item
                records.append({
                    "pid": int(pid),
                    "name": "",
                    "command_line": command_line,
                })
    excluded = _default_excluded_pids() | set(excluded_pids or ())
    active: list[dict[str, Any]] = []
    for record in records:
        pid = int(record["pid"])
        if pid in excluded:
            continue
        command_line = record.get("command_line")
        name = str(record.get("name", "")).lower()
        if command_line is None or not str(command_line).strip():
            if not name or name in SENSITIVE_PROCESS_NAMES:
                raise RuntimeError(
                    f"Windows process enumeration omitted a command line for "
                    f"PID {pid} ({name or 'unknown'})"
                )
            continue
        try:
            matched = _is_recovery_command(str(command_line))
        except RuntimeError:
            if name in SENSITIVE_PROCESS_NAMES:
                raise
            continue
        if matched:
            active.append({
                "pid": pid,
                "name": name,
                "command_line": command_line,
            })
    return active


def assert_no_active_recovery_process(
    *,
    process_lines: Iterable[Mapping[str, Any] | tuple[int, str]] | None = None,
    excluded_pids: Iterable[int] | None = None,
) -> None:
    """Abort before retrieval when another exact recovery process is detected."""
    active = active_recovery_processes(
        process_lines=process_lines,
        excluded_pids=excluded_pids,
    )
    if active:
        raise RuntimeError(f"Active recovery process detected: {active}")


def canary_passes(
    *,
    retrieval_succeeded: bool,
    canary_array_valid: bool,
    integrity: Mapping[str, Any],
    post_publish_error: BaseException | None = None,
) -> bool:
    """Allow PASS only when observed execution and integrity checks succeed."""
    return (
        retrieval_succeeded
        and canary_array_valid
        and bool(integrity["all_checks_pass"])
        and post_publish_error is None
    )
