"""Dashboard routes: Explore data browsing and light-curve plot data.

Mounted by src/serving/api.py. The Explore table is built once from the
untouched test split and its predictions (row order is identical because
write_predictions() consumed the same CSV in the same order), then cached
in memory. Light-curve plot data is read from the phase-view npz cache on
demand and downsampled for the browser.
"""

from __future__ import annotations

import csv
import json
import logging
import threading
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from src.features.lc_fetch import fetch_star_views
from src.serving.registry import resolve_version

LOGGER = logging.getLogger("exoplanet.dashboard")

# All data paths in the index are relative; anchor them to the repo root so the
# server works no matter which directory uvicorn was started from.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

FEATURES_CSV = PROJECT_ROOT / "data/processed/features/test.csv"
PREDICTIONS_CSV = PROJECT_ROOT / "outputs/predictions/test_predictions.csv"
LC_INDEX = PROJECT_ROOT / "data/processed/lc_views/index.jsonl"
FIGURES_DIR = PROJECT_ROOT / "outputs/figures"
MODEL_COMPARISON_JSON = PROJECT_ROOT / "outputs/metrics/model_comparison.json"

SCORE_BANDS = ((0.0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 1.01))
PAGE_SIZE = 50

router = APIRouter()

_cache: dict[str, Any] = {}


def build_explore_table(
    features_path: Path = FEATURES_CSV, predictions_path: Path = PREDICTIONS_CSV
) -> list[dict[str, Any]]:
    """Join the test split with its predictions, row by row (fail-closed)."""
    if not features_path.is_file() or not predictions_path.is_file():
        raise FileNotFoundError(
            f"Explore data missing: {features_path} / {predictions_path}"
        )
    with features_path.open("r", encoding="utf-8-sig", newline="") as source:
        features = list(csv.DictReader(source))
    with predictions_path.open("r", encoding="utf-8-sig", newline="") as source:
        predictions = list(csv.DictReader(source))
    if len(features) != len(predictions):
        raise ValueError(
            f"Test features ({len(features)}) and predictions ({len(predictions)}) "
            "row counts differ; refusing to join by position"
        )
    rows = []
    for i, (feat, pred) in enumerate(zip(features, predictions)):
        if feat["kepid"] != pred["kepid"]:
            raise ValueError(f"Row {i}: kepid mismatch between features and predictions")
        probability = float(pred["predicted_probability"])
        rows.append(
            {
                "row": i,
                "kepid": feat["kepid"],
                "tce_period": float(feat["tce_period"]),
                "tce_duration": float(feat["tce_duration"]),
                "tce_depth": float(feat["tce_depth"]),
                "av_training_set": feat.get("av_training_set", ""),
                "label": int(float(pred["label"])),
                "probability": probability,
                "predicted_label": int(float(pred["predicted_label"])),
                "band": next(
                    b for b, (lo, hi) in enumerate(SCORE_BANDS) if lo <= probability < hi
                ),
                "correct": int(float(pred["label"])) == int(float(pred["predicted_label"])),
            }
        )
    return rows


def load_lc_index(path: Path = LC_INDEX) -> dict[str, dict[str, Any]]:
    """Map sample_id -> index row (with normalized array paths)."""
    if not path.is_file():
        return {}
    index: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            row = json.loads(line)
            # Index rows may be written on Windows (backslash separators);
    # normalize so the same index resolves on Linux containers too.
            row["array_path"] = str(Path(str(row["array_path"]).replace("\\", "/")))
            index[row["sample_id"]] = row
    return index


def _get_explore() -> list[dict[str, Any]]:
    if "explore" not in _cache:
        _cache["explore"] = build_explore_table(FEATURES_CSV, PREDICTIONS_CSV)
    return _cache["explore"]


def _get_lc_index() -> dict[str, dict[str, Any]]:
    if "lc_index" not in _cache:
        _cache["lc_index"] = load_lc_index(LC_INDEX)
    return _cache["lc_index"]


@router.get("/explore/summary")
def explore_summary() -> dict[str, Any]:
    """Band counts and accuracy summary for the Explore page."""
    rows = _get_explore()
    bands = [
        {
            "band": b,
            "lo": lo,
            "hi": min(hi, 1.0),
            "count": sum(1 for r in rows if r["band"] == b),
            "true_planets": sum(1 for r in rows if r["band"] == b and r["label"] == 1),
        }
        for b, (lo, hi) in enumerate(SCORE_BANDS)
    ]
    return {
        "total": len(rows),
        "true_planets": sum(r["label"] for r in rows),
        "accuracy_at_threshold": sum(r["correct"] for r in rows) / len(rows) if rows else None,
        "bands": bands,
        "with_lightcurve": sum(1 for r in rows if _lc_sample_for_kepid(r["kepid"])),
    }


def _lc_sample_for_kepid(kepid: str, sample_id: str | None = None) -> dict[str, Any] | None:
    """Index row for this kepid (optionally one specific TCE)."""
    index = _get_lc_index()
    if sample_id:
        row = index.get(sample_id)
        if row and row["kepid"] == str(kepid):
            return row
        return None
    for row in index.values():
        if row["kepid"] == str(kepid):
            return row
    return None


@router.get("/explore/rows")
def explore_rows(
    band: int | None = None,
    correct: bool | None = None,
    page: int = Query(0, ge=0),
) -> dict[str, Any]:
    """One page of Explore rows, filterable by score band and correctness."""
    rows = _get_explore()
    if band is not None:
        if not 0 <= band < len(SCORE_BANDS):
            raise HTTPException(status_code=422, detail=f"band must be 0..{len(SCORE_BANDS) - 1}")
        rows = [r for r in rows if r["band"] == band]
    if correct is not None:
        rows = [r for r in rows if r["correct"] == correct]
    start = page * PAGE_SIZE
    page_rows = rows[start:start + PAGE_SIZE]
    for row in page_rows:
        sample = _lc_sample_for_kepid(row["kepid"])
        row["sample_id"] = sample["sample_id"] if sample else None
    return {
        "total_filtered": len(rows),
        "page": page,
        "page_size": PAGE_SIZE,
        "rows": page_rows,
    }


@router.get("/explore/lightcurve/{kepid}")
def explore_lightcurve(kepid: str, sample_id: str | None = None) -> dict[str, Any]:
    """Phase-view plot data for one TCE of a kepid, downsampled for the browser."""
    sample = _lc_sample_for_kepid(kepid, sample_id)
    if sample is None:
        total = len(_get_lc_index())
        raise HTTPException(
            status_code=404,
            detail=(
                f"No cached light curve for kepid {kepid} — the phase-view cache "
                f"currently covers {total} TCEs. Use POST "
                f"/explore/lightcurve/{kepid}/fetch to download it from MAST."
            ),
        )
    return lightcurve_payload(sample)


_fetch_lock = threading.Lock()  # one MAST download at a time


@router.post("/explore/lightcurve/{kepid}/fetch")
def explore_lightcurve_fetch(kepid: str, sample_id: str | None = None) -> dict[str, Any]:
    """Download one star's light curves from MAST on demand and build views.

    Long-running (tens of seconds): a Kepler star has up to 18 quarterly FITS
    files. Serialized by a lock so parallel clicks do not double-download.
    """
    with _fetch_lock:
        try:
            summary = fetch_star_views(kepid)
        except ValueError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (RuntimeError, FileNotFoundError) as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
    _cache.pop("lc_index", None)  # the index changed; refresh the cache
    sample = _lc_sample_for_kepid(kepid, sample_id)
    if sample is None:
        raise HTTPException(status_code=503, detail="Phase views were built but are not visible yet")
    payload = lightcurve_payload(sample)
    payload["fetched"] = True
    payload["downloaded_from_mast"] = summary["downloaded"]
    payload["tce_count"] = summary["tce_count"]
    return payload


def lightcurve_payload(sample: dict[str, Any], max_points: int = 400) -> dict[str, Any]:
    """Downsampled global/local phase views for one sample."""
    raw = str(sample["array_path"]).replace("\\", "/")  # Windows -> portable
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not path.is_file():
        # fallback: honor the server's working directory if it differs
        if not Path(raw).is_file():
            raise HTTPException(status_code=404, detail=f"Light-curve npz missing: {Path(raw).name}")
        path = Path(raw)
    data = np.load(path)
    payload: dict[str, Any] = {
        "sample_id": sample["sample_id"],
        "kepid": sample["kepid"],
        "label": sample["label"],
        "split": sample["split"],
        "tce_period": sample["tce_period"],
        "tce_duration": sample["tce_duration"],
        "tce_depth": sample["tce_depth"],
        "views": {},
    }
    for name, flux_key, counts_key in (
        ("global", "global_flux", "global_counts"),
        ("local", "local_flux", "local_counts"),
    ):
        flux = np.asarray(data[flux_key], dtype=float)
        counts = np.asarray(data[counts_key]) > 0
        step = max(1, flux.size // max_points)
        covered = counts[::step]
        values = flux[::step]
        values = np.where(covered, values, np.nan)
        payload["views"][name] = {
            "n_bins": int(flux.size),
            "step": step,
            "flux": [None if np.isnan(v) else round(float(v), 5) for v in values],
        }
    return payload




@router.get("/model-comparison")
def model_comparison() -> dict[str, Any]:
    """U2 model-zoo comparison table (empty payload if compare has not run)."""
    if not MODEL_COMPARISON_JSON.is_file():
        return {"available": False, "candidates": []}
    try:
        payload = json.loads(MODEL_COMPARISON_JSON.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        LOGGER.warning("Unreadable model comparison metrics: %s", error)
        return {"available": False, "candidates": []}
    return {
        "available": True,
        "best_candidate": payload.get("best_candidate"),
        "feature_count": len(payload.get("feature_columns", [])),
        "tuning": payload.get("tuning", {}),
        "threshold_policy": payload.get("threshold_policy", {}),
        "candidates": payload.get("candidates", []),
    }


@router.get("/dashboard-info")
def dashboard_info() -> dict[str, Any]:
    """Small bundle for the dashboard header: version + figures present."""
    try:
        version, directory = resolve_version(None)
    except FileNotFoundError:
        version, directory = None, None
    return {
        "model_version": version,
        "figures": sorted(p.name for p in FIGURES_DIR.glob("*.png")) if FIGURES_DIR.is_dir() else [],
    }
