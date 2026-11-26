"""Execute the approved KIC 1724961 canary after explicit user approval."""

from __future__ import annotations

import argparse
import copy
import json
import logging
import shutil
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

import src.data.lightcurve_loader as lightcurve_loader_module
import src.features.atomic_io as atomic_io_module
import src.features.tce_validation_pilot as pilot_module
import src.features.tce_validation_pilot_run as runner_module
import src.features.tce_validation_pilot_step6c as step6c_module
import src.preprocessing.lightcurve as preprocessing_module
import src.preprocessing.phase_fold as phase_fold_module
from src.data.lightcurve_loader import DEFAULT_CACHE_DIR
from src.features.atomic_io import (
    canonical_path,
    project_root,
    recovery_lock,
    sha256_file,
    write_text_atomically,
)
from src.features.tce_validation_pilot import read_manifest
from src.features.tce_validation_pilot_run import (
    DEFAULT_RETRY_DELAY_SECONDS,
    _ephemeris,
    _retrieve_with_retries,
    _output_path,
    _validated_cache,
    _write_array_atomically,
)
from src.features.tce_validation_pilot_step6c import (
    active_recovery_processes,
    canary_passes,
    validate_baseline,
    validate_canary_array,
    verify_canary_integrity,
)
from src.preprocessing.lightcurve import preprocess_lightcurve
from src.preprocessing.phase_fold import make_phase_views

LOGGER = logging.getLogger(__name__)
TARGET_KIC = "1724961"
DEFAULT_ROOT = project_root()
DEFAULT_BASELINE = Path("outputs/metrics/tce_validation_pilot_recovery_pre_hashes.json")
DEFAULT_PLAN = Path("outputs/metrics/tce_validation_pilot_step6b_plan.json")
DEFAULT_MANIFEST = Path("data/processed/lightcurves_tce/tce_manifest.jsonl")
DEFAULT_ARRAY_ROOT = Path("data/processed/lightcurves_tce/validation_pilot")
DEFAULT_REPORT_JSON = Path("outputs/metrics/tce_validation_pilot_step6c_canary.json")
DEFAULT_REPORT_MD = Path("outputs/metrics/tce_validation_pilot_step6c_canary.md")
DEFAULT_LOCK = Path("outputs/metrics/.recovery.lock")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rooted_path(root: Path, path: Path) -> Path:
    """Resolve a repository-relative path against a possibly relative root."""
    return path if path.is_absolute() else root / path


def _paths_equal(left: Path, right: Path) -> bool:
    """Compare paths even when one is absolute and the other is relative."""
    if left == right:
        return True
    return left.resolve() == right.resolve()


def _expected_paths(
    root: Path,
    array_root: Path,
    planned_row: dict[str, Any],
    row: dict[str, Any],
) -> tuple[Path, Path, Path]:
    """Derive plan, manifest, and cache paths consistently for any root form."""
    expected_array = _rooted_path(root, Path(planned_row["expected_output_path"]))
    expected_cache = _rooted_path(root, Path(planned_row["cache_path"]))
    manifest_expected = _output_path(_rooted_path(root, array_root), row)
    return expected_array, expected_cache, manifest_expected


def _derive_scope(
    canary_array: dict[str, Any],
    retrieval_status: str | None,
    row: dict[str, Any],
    attempts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Derive planned, attempted, completed, failed, and published scope."""
    attempts = attempts or []
    target_tce = str(row["sample_id"])
    planned_kics = {TARGET_KIC}
    planned_tces = {target_tce}
    attempted_kics = {TARGET_KIC} if attempts else set()
    attempted_tces = {target_tce} if attempts else set()
    completed = retrieval_status in {
        "cache_hit",
        "cache_reuse",
        "download_success",
        "retrieval_success",
    }
    completed_kics = {TARGET_KIC} if completed else set()
    completed_tces = {target_tce} if completed else set()
    failed_kics = attempted_kics - completed_kics
    failed_tces = attempted_tces - completed_tces
    published_kics: set[str] = set()
    published_tces: set[str] = set()
    if canary_array.get("valid") and canary_array.get("kepid"):
        published_kics.add(str(canary_array["kepid"]))
        published_tces.add(str(canary_array["sample_id"]))
    all_kics = planned_kics | attempted_kics | completed_kics | published_kics
    all_tces = planned_tces | attempted_tces | completed_tces | published_tces
    other_kics = sorted(kic for kic in all_kics if kic != TARGET_KIC)
    other_tces = sorted(tce for tce in all_tces if tce != target_tce)
    return {
        "planned_kics": sorted(planned_kics),
        "planned_tces": sorted(planned_tces),
        "attempted_kics": sorted(attempted_kics),
        "attempted_tces": sorted(attempted_tces),
        "completed_kics": sorted(completed_kics),
        "completed_tces": sorted(completed_tces),
        "failed_kics": sorted(failed_kics),
        "failed_tces": sorted(failed_tces),
        "published_kics": sorted(published_kics),
        "published_tces": sorted(published_tces),
        "processed_kics": sorted(attempted_kics | completed_kics | published_kics),
        "processed_tces": sorted(attempted_tces | completed_tces | published_tces),
        "other_kics_processed": other_kics,
        "other_kics_processed_flag": bool(other_kics),
        "remaining_71_tces_started": other_tces,
        "remaining_71_tces_started_flag": bool(other_tces),
        "derived_from": [
            "planned_target",
            "attempt_records",
            "retrieval_status",
            "published_canary_array",
        ],
    }


def _safe_sha256(path: Path) -> dict[str, Any]:
    """Return path metadata and a digest when the file is readable."""
    if not path.is_file():
        return {"path": str(path), "sha256": None, "size_bytes": None}
    try:
        return {
            "path": str(path),
            "sha256": sha256_file(path),
            "size_bytes": path.stat().st_size,
        }
    except OSError as error:
        return {
            "path": str(path),
            "sha256": None,
            "size_bytes": None,
            "error": f"{type(error).__name__}: {error}",
        }


def _archive_existing_reports(
    report_json: Path,
    report_md: Path,
    archive_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Move prior canary reports into an archive before writing new evidence."""
    archive_dir = archive_dir or (report_json.parent / "archive")
    archive_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archived: list[dict[str, Any]] = []
    for path in (report_json, report_md):
        if not path.is_file():
            continue
        destination = archive_dir / f"{path.stem}.prior-{timestamp}{path.suffix}"
        counter = 1
        while destination.exists():
            destination = archive_dir / (
                f"{path.stem}.prior-{timestamp}-{counter}{path.suffix}"
            )
            counter += 1
        shutil.move(str(path), str(destination))
        archived.append({"source": str(path), "archive": str(destination)})
    return archived


def _source_inputs(root: Path) -> dict[str, dict[str, Any]]:
    """Hash every behavior-determining module and the focused test file."""
    modules = {
        "atomic_io": atomic_io_module,
        "lightcurve_loader": lightcurve_loader_module,
        "tce_validation_pilot": pilot_module,
        "tce_validation_pilot_run": runner_module,
        "tce_validation_pilot_step6c": step6c_module,
        "preprocessing_lightcurve": preprocessing_module,
        "preprocessing_phase_fold": phase_fold_module,
    }
    inputs: dict[str, dict[str, Any]] = {}
    for name, module in modules.items():
        module_file = getattr(module, "__file__", None)
        inputs[name] = (
            _safe_sha256(Path(module_file))
            if module_file
            else {"path": None, "sha256": None, "size_bytes": None}
        )
    inputs["canary_script"] = _safe_sha256(Path(__file__))
    inputs["test_file"] = _safe_sha256(
        root / "tests" / "test_tce_validation_pilot_run.py"
    )
    return inputs


def _base_audit(
    root: Path,
    *,
    baseline_path: Path,
    plan_path: Path,
    manifest_path: Path,
    cache_dir: Path,
    array_root: Path,
    report_json: Path,
    report_md: Path,
    retries: int,
    retry_delay_seconds: float,
    timeout_seconds: float,
    command_line: list[str] | None,
) -> dict[str, Any]:
    return {
        "started_at": _utc_now(),
        "finished_at": None,
        "command_line": list(command_line if command_line is not None else sys.argv),
        "inputs": {
            "baseline": _safe_sha256(root / baseline_path),
            "plan": _safe_sha256(root / plan_path),
            "manifest": _safe_sha256(root / manifest_path),
            "canary_script": _safe_sha256(Path(__file__)),
            "source_modules": _source_inputs(root),
        },
        "retrieval_config": {
            "root": str(root),
            "cache_dir": str(root / cache_dir),
            "array_root": str(root / array_root),
            "report_json": str(root / report_json),
            "report_md": str(root / report_md),
            "retries": retries,
            "retry_delay_seconds": retry_delay_seconds,
            "timeout_seconds": timeout_seconds,
        },
        "lock": {},
        "process_gate": [],
        "scope": {
            "processed_kics": [],
            "processed_tces": [],
            "other_kics_processed": False,
            "remaining_71_tces_started": False,
        },
        "sample_id_comparison": {},
        "attempts": [],
        "report_serialization": {},
    }


def _commit_path(report_json: Path) -> Path:
    """Return the commit-marker path that validates the authoritative JSON."""
    return report_json.with_name(report_json.name + ".commit")


def _publication_is_committed(
    report_json: Path, report: dict[str, Any]
) -> bool:
    """Return True only when the JSON and its commit marker agree."""
    publication = report.get("publication") or {}
    if publication.get("state") != "committed" or not report.get("report_complete"):
        return False
    commit = _commit_path(report_json)
    if not commit.is_file():
        return False
    try:
        payload = json.loads(commit.read_text(encoding="utf-8"))
        return (
            payload.get("state") == "committed"
            and payload.get("json_sha256") == sha256_file(report_json)
        )
    except (OSError, ValueError, TypeError):
        return False


def _invalidate_existing_publication(report_json: Path) -> None:
    """Remove any prior commit marker so stale PASS evidence cannot validate."""
    commit = _commit_path(report_json)
    try:
        commit.unlink(missing_ok=True)
    except OSError as error:
        raise RuntimeError(
            f"Could not invalidate a prior publication commit: {error}"
        ) from error


def _write_commit_marker(report_json: Path) -> None:
    """Write the commit marker that makes the authoritative JSON valid."""
    payload = {
        "state": "committed",
        "json_sha256": sha256_file(report_json),
        "committed_at": _utc_now(),
    }
    write_text_atomically(
        _commit_path(report_json),
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
    )


def _markdown_report(report: dict[str, Any]) -> str:
    publication = report.get("publication") or {}
    state = publication.get("state", "pending")
    if state == "committed" and report.get("report_complete"):
        decision = report.get("decision", "FAIL")
    elif state == "failed":
        decision = "INVALID (publication failed; not PASS)"
    else:
        decision = "PENDING (publication incomplete)"
    lines = [
        "# Step 6C Controlled Recovery Canary",
        "",
        f"- Decision: **{decision}**",
        f"- Publication state: **{state}**",
        f"- Report complete: **{report.get('report_complete', False)}**",
        f"- Commit marker: `{publication.get('commit_marker')}`",
        f"- Target: KIC **{report.get('target_kic', TARGET_KIC)}**",
        f"- Published canary array: **{report.get('published', False)}**",
        (
            "- Original files unchanged: **"
            f"{report.get('post_integrity', {}).get('all_checks_pass', False)}**"
        ),
        f"- Other KICs processed: **{report.get('other_kics_processed', False)}**",
        f"- Remaining 71 TCEs started: **{report.get('remaining_71_tces_started', False)}**",
        "",
        "The JSON report is authoritative only when its commit marker exists and "
        "its recorded SHA-256 matches. This Markdown file is a derivative and is "
        "never the authority for a PASS decision.",
        "",
    ]
    artifacts = publication.get("artifacts") or {}
    if artifacts:
        lines.extend([
            "## Publication artifacts",
            "",
            f"`{json.dumps(artifacts, sort_keys=True)}`",
            "",
        ])
    errors = publication.get("errors") or []
    if errors:
        lines.extend([
            "## Publication errors",
            "",
            f"`{json.dumps(errors, sort_keys=True)}`",
            "",
        ])
    audit = report.get("audit") or {}
    if audit:
        lines.extend([
            "## Audit summary",
            "",
            f"- Started: `{audit.get('started_at')}`",
            f"- Finished: `{audit.get('finished_at')}`",
            f"- Command line: `{json.dumps(audit.get('command_line', []))}`",
            f"- Inputs: `{json.dumps(audit.get('inputs', {}), sort_keys=True)}`",
            f"- Retrieval config: `{json.dumps(audit.get('retrieval_config', {}), sort_keys=True)}`",
            f"- Lock: `{json.dumps(audit.get('lock', {}), sort_keys=True)}`",
            f"- Process gate results: `{json.dumps(audit.get('process_gate', []), sort_keys=True)}`",
            f"- Archive: `{json.dumps(audit.get('archive', {}), sort_keys=True)}`",
            f"- Scope: `{json.dumps(audit.get('scope', {}), sort_keys=True)}`",
            f"- Sample ID comparison: `{json.dumps(audit.get('sample_id_comparison', {}), sort_keys=True)}`",
            f"- Array publication: `{json.dumps(audit.get('array_publication', {}), sort_keys=True)}`",
            "",
        ])
    if report.get("failure"):
        lines.extend([
            "## Failure",
            "",
            f"`{json.dumps(report['failure'], sort_keys=True)}`",
            "",
        ])
    return "\n".join(lines) + "\n"


def _best_effort_invalid_report(
    report_json: Path,
    report_md: Path,
    report: dict[str, Any],
    error: BaseException,
) -> None:
    """Persist an INVALID marker without ever claiming PASS; never raise."""
    marker = copy.deepcopy(report)
    publication = marker.setdefault("publication", {})
    publication["state"] = "failed"
    publication["artifacts"] = dict(publication.get("artifacts") or {})
    publication["errors"] = list(publication.get("errors") or []) + [
        f"{type(error).__name__}: {error}"
    ]
    marker["decision"] = "INVALID"
    marker["report_complete"] = False
    marker["failure"] = {
        "exception_type": type(error).__name__,
        "message": str(error),
        "traceback": traceback.format_exc(),
    }
    try:
        write_text_atomically(
            report_json,
            json.dumps(marker, indent=2, sort_keys=True) + "\n",
        )
    except Exception:
        pass
    try:
        write_text_atomically(report_md, _markdown_report(marker))
    except Exception:
        pass


def _verify_pending_publication(report_json: Path, report_md: Path) -> None:
    """Verify provisional artifacts are visibly incomplete and not PASS."""
    persisted = json.loads(report_json.read_text(encoding="utf-8"))
    if persisted.get("decision") != "PENDING":
        raise RuntimeError("Provisional JSON does not report PENDING")
    if persisted.get("report_complete") is not False:
        raise RuntimeError("Provisional JSON claims report completion")
    if (persisted.get("publication") or {}).get("state") != "pending":
        raise RuntimeError("Provisional JSON is not in the pending state")
    markdown = report_md.read_text(encoding="utf-8")
    if "**PASS**" in markdown:
        raise RuntimeError("Provisional Markdown claims PASS")
    if "PENDING" not in markdown:
        raise RuntimeError("Provisional Markdown is not marked incomplete")


def _verify_authoritative_json(report_json: Path, intended: str) -> None:
    persisted = json.loads(report_json.read_text(encoding="utf-8"))
    if persisted.get("decision") != intended:
        raise RuntimeError("Authoritative JSON decision does not match intent")
    if persisted.get("report_complete") is not True:
        raise RuntimeError("Authoritative JSON is not complete")
    if (persisted.get("publication") or {}).get("state") != "committed":
        raise RuntimeError("Authoritative JSON is not committed")


def _verify_commit_marker(report_json: Path) -> None:
    persisted = json.loads(report_json.read_text(encoding="utf-8"))
    if not _publication_is_committed(report_json, persisted):
        raise RuntimeError("Authoritative JSON and commit marker do not agree")


def _publish_reports(
    report_json: Path,
    report_md: Path,
    report: dict[str, Any],
) -> dict[str, Any]:
    """Publish provisional artifacts, commit the JSON, then render Markdown.

    The two files are not published atomically as a pair. A PASS is valid only
    when the authoritative JSON is complete and its SHA-256 matches the commit
    marker. The Markdown is a derivative and never authorizes PASS.
    """
    report = copy.deepcopy(report)
    intended = report.get("decision")
    if intended not in {"PASS", "FAIL"}:
        raise ValueError("Report decision must be PASS or FAIL before publication")

    # Invalidate any prior PASS before touching the current report files. If the
    # marker cannot be removed, overwrite the old JSON with an INVALID marker so
    # its hash can no longer match any surviving commit marker.
    try:
        _invalidate_existing_publication(report_json)
    except Exception as error:
        _best_effort_invalid_report(report_json, report_md, report, error)
        raise

    publication = {
        "protocol": (
            "provisional-markdown -> provisional-json -> verify -> "
            "authoritative-json -> commit-marker -> final-markdown"
        ),
        "state": "pending",
        "intended_decision": intended,
        "commit_marker": str(_commit_path(report_json)),
        "artifacts": {
            "markdown_provisional": "pending",
            "json_provisional": "pending",
            "verification": "pending",
            "json_authoritative": "pending",
            "commit_marker": "pending",
            "markdown_final": "pending_after_commit",
        },
        "errors": [],
    }
    report["publication"] = publication
    report["decision"] = "PENDING"
    report["report_complete"] = False
    report["finished_at"] = _utc_now()
    report.setdefault("audit", {})["finished_at"] = report["finished_at"]

    try:
        write_text_atomically(report_md, _markdown_report(report))
        publication["artifacts"]["markdown_provisional"] = "published"
    except Exception as error:
        publication["artifacts"]["markdown_provisional"] = "failed"
        publication["errors"].append(
            f"markdown_provisional: {type(error).__name__}: {error}"
        )
        _best_effort_invalid_report(report_json, report_md, report, error)
        raise

    try:
        write_text_atomically(
            report_json,
            json.dumps(report, indent=2, sort_keys=True) + "\n",
        )
        publication["artifacts"]["json_provisional"] = "published"
    except Exception as error:
        publication["artifacts"]["json_provisional"] = "failed"
        publication["errors"].append(
            f"json_provisional: {type(error).__name__}: {error}"
        )
        _best_effort_invalid_report(report_json, report_md, report, error)
        raise

    try:
        _verify_pending_publication(report_json, report_md)
        publication["artifacts"]["verification"] = "passed"
    except Exception as error:
        publication["artifacts"]["verification"] = "failed"
        publication["errors"].append(
            f"verification: {type(error).__name__}: {error}"
        )
        _best_effort_invalid_report(report_json, report_md, report, error)
        raise

    # Commit the authoritative JSON.
    publication["state"] = "committed"
    report["decision"] = intended
    report["report_complete"] = True
    # The atomic write either lands this complete JSON or leaves the provisional
    # PENDING document untouched. The commit marker is written only afterwards,
    # so the sealed JSON records it as still pending.
    publication["artifacts"]["json_authoritative"] = "published"
    publication["artifacts"]["commit_marker"] = "pending"
    try:
        write_text_atomically(
            report_json,
            json.dumps(report, indent=2, sort_keys=True) + "\n",
        )
        _verify_authoritative_json(report_json, intended)
    except Exception as error:
        publication["state"] = "failed"
        publication["artifacts"]["json_authoritative"] = "failed"
        publication["errors"].append(
            f"json_authoritative: {type(error).__name__}: {error}"
        )
        report["decision"] = "INVALID"
        report["report_complete"] = False
        _best_effort_invalid_report(report_json, report_md, report, error)
        raise

    try:
        _write_commit_marker(report_json)
        publication["artifacts"]["commit_marker"] = "published"
        _verify_commit_marker(report_json)
    except Exception as error:
        publication["state"] = "failed"
        publication["artifacts"]["commit_marker"] = "failed"
        publication["errors"].append(
            f"commit_marker: {type(error).__name__}: {error}"
        )
        report["decision"] = "INVALID"
        report["report_complete"] = False
        _best_effort_invalid_report(report_json, report_md, report, error)
        raise

    # The authoritative PASS/FAIL is now durable. Render the final Markdown.
    try:
        write_text_atomically(report_md, _markdown_report(report))
        publication["artifacts"]["markdown_final"] = "published"
    except Exception as error:
        publication["artifacts"]["markdown_final"] = "failed"
        publication["errors"].append(
            f"markdown_final: {type(error).__name__}: {error}"
        )
        LOGGER.error("Could not write final Markdown derivative: %s", error)

    # Record the final per-artifact outcome in a sidecar so the committed JSON
    # and its commit marker remain untouched and valid. The sealed JSON cannot
    # describe its own later commit marker without changing its hash.
    try:
        status_path = report_md.with_name(report_md.name + ".status.json")
        write_text_atomically(
            status_path,
            json.dumps(
                {
                    "decision": report.get("decision"),
                    "report_complete": report.get("report_complete"),
                    "publication_state": publication["state"],
                    "artifacts": dict(publication["artifacts"]),
                    "json_sha256": (
                        sha256_file(report_json) if report_json.is_file() else None
                    ),
                    "commit_marker_sha256": (
                        sha256_file(_commit_path(report_json))
                        if _commit_path(report_json).is_file()
                        else None
                    ),
                    "markdown_sha256": (
                        sha256_file(report_md) if report_md.is_file() else None
                    ),
                    "recorded_at": _utc_now(),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
    except Exception as error:
        publication["errors"].append(
            f"publication_status_sidecar: {type(error).__name__}: {error}"
        )
    return report


def _run_canary_locked(
    root: Path,
    *,
    baseline_path: Path,
    plan_path: Path,
    manifest_path: Path,
    cache_dir: Path,
    array_root: Path,
    report_json: Path,
    report_md: Path,
    retries: int,
    retry_delay_seconds: float,
    timeout_seconds: float,
    audit: dict[str, Any],
    lock_result: dict[str, Any],
    gate_results: list[dict[str, Any]],
    archive_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the canary while the caller holds the exclusive recovery lock."""
    baseline = json.loads((root / baseline_path).read_text(encoding="utf-8"))
    validate_baseline(root, baseline)
    plan = json.loads((root / plan_path).read_text(encoding="utf-8"))
    records = [
        row for row in read_manifest(root / manifest_path)
        if str(row["kepid"]) == TARGET_KIC
    ]
    planned = [
        row for row in plan["all_missing_tces"] if str(row["kepid"]) == TARGET_KIC
    ]
    if len(records) != 1 or len(planned) != 1:
        raise ValueError("Canary selection must contain exactly one approved TCE")
    row = records[0]
    planned_row = planned[0]
    sample_id_match = str(planned_row["sample_id"]) == str(row["sample_id"])
    audit["sample_id_comparison"] = {
        "plan_sample_id": str(planned_row["sample_id"]),
        "manifest_sample_id": str(row["sample_id"]),
        "match": sample_id_match,
    }
    if not sample_id_match:
        raise ValueError("Step 6B and manifest sample IDs do not match")

    expected_array, expected_cache, manifest_expected = _expected_paths(
        root, array_root, planned_row, row
    )
    if not _paths_equal(expected_array, manifest_expected):
        raise ValueError("Step 6B output path does not match the manifest-derived path")
    approved_cache = _rooted_path(root, Path("data/raw/lightcurves/kic_1724961.npz"))
    if not _paths_equal(expected_cache, approved_cache):
        raise ValueError("Step 6B cache path is not the approved KIC 1724961 cache")
    audit["path_comparison"] = {
        "plan_expected_output_path": str(expected_array),
        "manifest_expected_output_path": str(manifest_expected),
        "output_path_match": _paths_equal(expected_array, manifest_expected),
        "plan_cache_path": str(expected_cache),
        "approved_cache_path": str(approved_cache),
        "cache_path_match": _paths_equal(expected_cache, approved_cache),
    }

    audit["scope"] = {
        "processed_kics": [],
        "processed_tces": [],
        "published_kics": [],
        "published_tces": [],
        "other_kics_processed": [],
        "other_kics_processed_flag": False,
        "remaining_71_tces_started": [],
        "remaining_71_tces_started_flag": False,
        "derived_from": [],
    }
    audit["lock"] = dict(lock_result)
    audit["archive"] = dict(archive_result or {})
    audit["array_publication"] = {
        "status": "not_attempted",
        "path": str(expected_array),
    }

    attempts: list[dict[str, Any]] = []
    failure: dict[str, Any] | None = None
    result: Any = None
    retrieval_status: str | None = None
    published = False
    provenance: list[dict[str, Any]] = []

    def process_gate(stage: str) -> None:
        try:
            active = active_recovery_processes()
        except Exception as error:
            gate_results.append({
                "stage": stage,
                "timestamp": _utc_now(),
                "active": [],
                "error": f"{type(error).__name__}: {error}",
            })
            raise
        gate_results.append({
            "stage": stage,
            "timestamp": _utc_now(),
            "active": active,
            "error": None,
        })
        if active:
            raise RuntimeError(f"Active recovery process detected at {stage}: {active}")

    pre_integrity = verify_canary_integrity(
        root,
        baseline,
        root / array_root,
        root / cache_dir,
        expected_array_path=expected_array,
        expected_cache_path=expected_cache if expected_cache.exists() else None,
    )
    try:
        if expected_array.exists():
            raise FileExistsError(f"Canary output already exists: {expected_array}")
        if expected_cache.exists() and not _validated_cache(
            root / cache_dir, TARGET_KIC
        ):
            raise ValueError(
                "Existing KIC 1724961 cache is invalid and requires explicit "
                "authorization"
            )
        if not pre_integrity["all_checks_pass"]:
            raise RuntimeError("Pre-retrieval integrity verification failed")

        process_gate("pre_retrieval")
        result, retrieval_status, _attempt_count = _retrieve_with_retries(
            TARGET_KIC,
            root / cache_dir,
            retries,
            retry_delay_seconds,
            timeout_seconds,
            provenance=provenance,
            pre_attempt_gate=lambda: process_gate("retrieval_attempt"),
        )
        attempts = list(provenance)
        tce = _ephemeris(row)
        processed = preprocess_lightcurve(result.time_bkjd, result.flux, tce)
        global_view, local_view = make_phase_views(
            processed.time_bkjd, processed.flux, tce
        )
        arrays = {
            "sample_id": np.asarray(str(row["sample_id"])),
            "kepid": np.asarray(TARGET_KIC),
            "original_label": np.asarray(str(row["original_label"])),
            "binary_label": np.asarray(int(row["binary_label"])),
            "split": np.asarray(str(row["split"])),
            "tce_period": np.asarray(tce.period_days),
            "tce_time0bk": np.asarray(tce.epoch_bkjd),
            "tce_duration": np.asarray(tce.duration_hours),
            "global_phase": global_view.phase,
            "global_flux": global_view.flux,
            "global_counts": global_view.counts,
            "local_phase": local_view.phase,
            "local_flux": local_view.flux,
            "local_counts": local_view.counts,
        }
        process_gate("pre_array_publication")
        _write_array_atomically(expected_array, arrays)
        published = True
        audit["array_publication"] = {
            "status": "published",
            "path": str(expected_array),
        }
        audit["array_publication"]["sha256"] = sha256_file(expected_array)
        audit["array_publication"]["size_bytes"] = expected_array.stat().st_size
    except Exception as error:
        failure = {
            "exception_type": type(error).__name__,
            "message": str(error),
            "traceback": traceback.format_exc(),
        }
        if not published:
            audit["array_publication"] = {
                "status": "failed",
                "path": str(expected_array),
                "error": f"{type(error).__name__}: {error}",
            }
        LOGGER.error("Step 6C canary failed: %s", error)

    attempts = list(provenance) if provenance else attempts
    cache_valid = _validated_cache(root / cache_dir, TARGET_KIC)
    post_integrity = verify_canary_integrity(
        root,
        baseline,
        root / array_root,
        root / cache_dir,
        expected_array_path=expected_array,
        expected_cache_path=expected_cache if cache_valid else None,
    )
    canary_array = validate_canary_array(
        expected_array,
        {
            "sample_id": row["sample_id"],
            "kepid": TARGET_KIC,
            "split": row["split"],
            "original_label": row["original_label"],
            "binary_label": row["binary_label"],
        },
    )
    decision = "PASS" if canary_passes(
        retrieval_succeeded=retrieval_status in {
            "cache_hit",
            "cache_reuse",
            "download_success",
            "retrieval_success",
        },
        canary_array_valid=canary_array["valid"],
        integrity=post_integrity,
        post_publish_error=RuntimeError(failure["message"]) if failure else None,
    ) and cache_valid else "FAIL"

    # Recheck the process gate immediately before publishing any report. A
    # recovery process appearing after the array write must never yield PASS.
    try:
        process_gate("pre_report_publication")
    except Exception as error:
        gate_failure = {
            "exception_type": type(error).__name__,
            "message": str(error),
            "traceback": traceback.format_exc(),
        }
        failure = (
            {**failure, "publication_gate": gate_failure}
            if failure is not None
            else gate_failure
        )
        decision = "FAIL"

    audit["attempts"] = attempts
    audit["process_gate"] = gate_results
    scope = _derive_scope(canary_array, retrieval_status, row, attempts)
    audit["scope"] = scope
    audit["execution_state"] = {
        "planned_kics": scope["planned_kics"],
        "planned_tces": scope["planned_tces"],
        "attempted_kics": scope["attempted_kics"],
        "attempted_tces": scope["attempted_tces"],
        "completed_kics": scope["completed_kics"],
        "completed_tces": scope["completed_tces"],
        "failed_kics": scope["failed_kics"],
        "failed_tces": scope["failed_tces"],
        "published_kics": scope["published_kics"],
        "published_tces": scope["published_tces"],
        "retrieval_status": retrieval_status,
        "array_publication": audit["array_publication"]["status"],
    }
    report = {
        "decision": decision,
        "target_kic": TARGET_KIC,
        "target_sample_id": row["sample_id"],
        "retrieval_status": retrieval_status,
        "attempts": attempts,
        "pre_integrity": pre_integrity,
        "post_integrity": post_integrity,
        "canary_array": canary_array,
        "canary_cache": post_integrity["canary_cache"],
        "provenance": provenance,
        "cache_valid": cache_valid,
        "published": published,
        "array_publication": audit["array_publication"],
        "execution_state": audit["execution_state"],
        "failure": failure,
        "other_kics_processed": scope["other_kics_processed_flag"],
        "remaining_71_tces_started": scope["remaining_71_tces_started_flag"],
        "audit": audit,
    }
    return _publish_reports(root / report_json, root / report_md, report)


def _run_canary(
    root: Path = DEFAULT_ROOT,
    *,
    baseline_path: Path = DEFAULT_BASELINE,
    plan_path: Path = DEFAULT_PLAN,
    manifest_path: Path = DEFAULT_MANIFEST,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    array_root: Path = DEFAULT_ARRAY_ROOT,
    report_json: Path = DEFAULT_REPORT_JSON,
    report_md: Path = DEFAULT_REPORT_MD,
    lock_path: Path = DEFAULT_LOCK,
    retries: int = 2,
    retry_delay_seconds: float = DEFAULT_RETRY_DELAY_SECONDS,
    timeout_seconds: float = 90.0,
    command_line: list[str] | None = None,
    archive_result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run only the approved canary and always serialize a diagnostic report."""
    audit = _base_audit(
        root,
        baseline_path=baseline_path,
        plan_path=plan_path,
        manifest_path=manifest_path,
        cache_dir=cache_dir,
        array_root=array_root,
        report_json=report_json,
        report_md=report_md,
        retries=retries,
        retry_delay_seconds=retry_delay_seconds,
        timeout_seconds=timeout_seconds,
        command_line=command_line,
    )
    lock_result: dict[str, Any] = {
        "path": str(canonical_path(lock_path, root)),
        "acquired": False,
        "error": None,
    }
    gate_results: list[dict[str, Any]] = []
    try:
        with recovery_lock(canonical_path(lock_path, root)) as lock_file:
            lock_result.update(acquired=True, path=str(lock_file), error=None)
            return _run_canary_locked(
                root,
                baseline_path=baseline_path,
                plan_path=plan_path,
                manifest_path=manifest_path,
                cache_dir=cache_dir,
                array_root=array_root,
                report_json=report_json,
                report_md=report_md,
                retries=retries,
                retry_delay_seconds=retry_delay_seconds,
                timeout_seconds=timeout_seconds,
                audit=audit,
                lock_result=lock_result,
                gate_results=gate_results,
                archive_result=archive_result,
            )
    except Exception as error:
        lock_result["error"] = f"{type(error).__name__}: {error}"
        audit["lock"] = dict(lock_result)
        audit["process_gate"] = gate_results
        audit["archive"] = dict(archive_result or {})
        audit["execution_state"] = {
            "planned_kics": [TARGET_KIC],
            "planned_tces": [],
            "attempted_kics": [],
            "attempted_tces": [],
            "completed_kics": [],
            "completed_tces": [],
            "failed_kics": [],
            "failed_tces": [],
            "published_kics": [],
            "published_tces": [],
        }
        failure = {
            "exception_type": type(error).__name__,
            "message": str(error),
            "traceback": traceback.format_exc(),
        }
        LOGGER.error("Step 6C canary failed before report completion: %s", error)
        report = {
            "decision": "FAIL",
            "target_kic": TARGET_KIC,
            "published": False,
            "other_kics_processed": False,
            "remaining_71_tces_started": False,
            "failure": failure,
            "audit": audit,
        }
        return _publish_reports(root / report_json, root / report_md, report)


def run_canary(root: Path = DEFAULT_ROOT, **kwargs: Any) -> dict[str, Any]:
    """Invalidate stale commits, archive prior evidence, then run the canary."""
    report_json = root / kwargs.get("report_json", DEFAULT_REPORT_JSON)
    report_md = root / kwargs.get("report_md", DEFAULT_REPORT_MD)
    try:
        _invalidate_existing_publication(report_json)
    except Exception as error:
        LOGGER.error("Could not invalidate prior canary commit: %s", error)
        _best_effort_invalid_report(
            report_json,
            report_md,
            {
                "decision": "FAIL",
                "target_kic": TARGET_KIC,
                "audit": {},
                "publication": {"state": "failed", "artifacts": {}, "errors": []},
            },
            error,
        )
        return {
            "decision": "FAIL",
            "target_kic": TARGET_KIC,
            "published": False,
            "other_kics_processed": False,
            "remaining_71_tces_started": False,
            "report_complete": False,
            "publication": {"state": "failed"},
            "failure": {
                "exception_type": type(error).__name__,
                "message": str(error),
                "traceback": traceback.format_exc(),
            },
        }
    archive_result: dict[str, Any] = {"status": "not_attempted", "archived": []}
    try:
        archived = _archive_existing_reports(report_json, report_md)
        archive_result = {"status": "success", "archived": archived, "error": None}
    except Exception as error:
        LOGGER.error("Could not archive prior canary evidence: %s", error)
        archive_result = {
            "status": "failed",
            "archived": [],
            "error": f"{type(error).__name__}: {error}",
        }
        # Never leave a stale report that could be mistaken for a current PASS.
        _best_effort_invalid_report(
            report_json,
            report_md,
            {
                "decision": "FAIL",
                "target_kic": TARGET_KIC,
                "audit": {},
                "publication": {"state": "failed", "artifacts": {}, "errors": []},
            },
            error,
        )
        return {
            "decision": "FAIL",
            "target_kic": TARGET_KIC,
            "published": False,
            "other_kics_processed": False,
            "remaining_71_tces_started": False,
            "report_complete": False,
            "publication": {"state": "failed"},
            "archive": archive_result,
            "archive_error": {
                "exception_type": type(error).__name__,
                "message": str(error),
                "traceback": traceback.format_exc(),
            },
        }
    return _run_canary(root, archive_result=archive_result, **kwargs)


def main() -> int:
    """Run the canary only when explicitly invoked by the operator."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    report = run_canary(args.root)
    committed = report.get("decision") == "PASS" and report.get("report_complete")
    if committed:
        try:
            report_json = args.root / DEFAULT_REPORT_JSON
            persisted = json.loads(report_json.read_text(encoding="utf-8"))
            committed = _publication_is_committed(report_json, persisted)
        except (OSError, ValueError, TypeError):
            committed = False
    return 0 if committed else 1


if __name__ == "__main__":
    raise SystemExit(main())
