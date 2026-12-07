"""On-demand light-curve retrieval and phase-view building for one star.

The Explore dashboard covers every test TCE, but the phase-view cache is built
from the (small) pilot download. This module lets the dashboard fetch a single
star's long-cadence light curves from MAST on demand, build its phase views,
and merge the resulting index rows into the dataset index — so any clicked
TCE can show its light curve without waiting for the bulk download.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from src.data.lightcurve_loader import (
    DEFAULT_CACHE_DIR,
    cache_path,
    retrieve_lightcurve,
)
from src.features.lc_dataset_build import (
    DEFAULT_INDEX,
    DEFAULT_MANIFEST,
    DEFAULT_OUTPUT_DIR,
    npz_filename,
    process_tce,
)

LOGGER = logging.getLogger(__name__)


def load_manifest_rows(manifest_path: Path) -> list[dict]:
    """Read all TCE manifest rows."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"TCE manifest not found: {manifest_path}")
    with manifest_path.open("r", encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def merge_index_rows(new_rows: list[dict], index_path: Path = DEFAULT_INDEX) -> int:
    """Merge index rows by sample_id into the JSONL index; returns total rows."""
    existing: dict[str, dict] = {}
    if index_path.is_file():
        with index_path.open("r", encoding="utf-8") as source:
            for line in source:
                if not line.strip():
                    continue
                row = json.loads(line)
                existing[row["sample_id"]] = row
    for row in new_rows:
        existing[row["sample_id"]] = row
    index_path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(row, sort_keys=True) + "\n" for row in existing.values())
    # atomic replace so a concurrent reader never sees a partial index
    with tempfile.NamedTemporaryFile(
        dir=index_path.parent, prefix=f".{index_path.name}.", suffix=".tmp",
        delete=False, mode="w", encoding="utf-8",
    ) as handle:
        handle.write(payload)
        temporary = Path(handle.name)
    os.replace(temporary, index_path)
    return len(existing)


def fetch_star_views(
    kepid: str,
    manifest_path: Path = DEFAULT_MANIFEST,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    index_path: Path = DEFAULT_INDEX,
) -> dict:
    """Download (or reuse) one star's light curves and build its phase views.

    Returns a summary including one index row per valid TCE of the star.
    Raises ValueError when the kepid has no valid TCE, and RuntimeError when
    the MAST download fails.
    """
    kepid = str(kepid).strip()
    rows = [
        record
        for record in load_manifest_rows(manifest_path)
        if str(record["kepid"]) == kepid and record.get("is_valid_tce", False)
    ]
    if not rows:
        raise ValueError(f"No valid TCE for kepid {kepid} in the manifest")
    downloaded = not cache_path(cache_dir, kepid).is_file()
    retrieve_lightcurve(kepid, cache_dir=cache_dir)
    built: list[dict] = []
    failures: list[str] = []
    for record in rows:
        out_path = output_dir / record["split"] / npz_filename(record["sample_id"])
        if out_path.is_file():
            built.append({"sample_id": record["sample_id"], "path": str(out_path), "created": False})
            continue
        try:
            index_row = process_tce(record, cache_dir, output_dir)
        except Exception as error:  # noqa: BLE001 - report per-TCE failures
            failures.append(f"{record['sample_id']}: {error}")
            LOGGER.warning("Phase views failed for %s: %s", record["sample_id"], error)
            continue
        built.append({"sample_id": record["sample_id"], "path": str(out_path), "created": True})
        merge_index_rows([index_row], index_path)
    if not built:
        raise RuntimeError(f"No phase views could be built for kepid {kepid}: {failures}")
    return {
        "kepid": kepid,
        "downloaded": downloaded,
        "tce_count": len(rows),
        "views_built": sum(1 for item in built if item["created"]),
        "failures": failures,
        "samples": built,
    }
