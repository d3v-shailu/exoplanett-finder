"""Build the TCE-level phase-folded view dataset from cached raw light curves.

For every valid TCE whose star is cached, produce global (2001-bin) and local
(201-bin) phase views, save one npz per TCE under data/processed/lc_views/<split>/,
and write a dataset index JSONL joining sample_id, label, split, and paths.
Resumable: existing npz files are skipped.
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

import numpy as np

from src.data.lightcurve_loader import DEFAULT_CACHE_DIR, TceRecord, load_cached_lightcurve, cache_path
from src.preprocessing.lightcurve import preprocess_lightcurve
from src.preprocessing.phase_fold import make_phase_views

LOGGER = logging.getLogger(__name__)
DEFAULT_MANIFEST = Path("data/processed/lightcurves_tce/tce_manifest.jsonl")
DEFAULT_OUTPUT_DIR = Path("data/processed/lc_views")
DEFAULT_INDEX = Path("data/processed/lc_views/index.jsonl")


def npz_filename(sample_id: str) -> str:
    """Map a manifest sample_id to the npz file name used by the pilot."""
    return sample_id.replace(":", "__") + ".npz"


def process_tce(record: dict, cache_dir: Path, output_dir: Path) -> dict:
    """Process one TCE into phase views and save its npz; return an index row."""
    kepid = str(record["kepid"])
    tce = TceRecord(
        kepid=kepid,
        period_days=float(record["tce_period"]),
        epoch_bkjd=float(record["tce_time0bk"]),
        duration_hours=float(record["tce_duration"]),
    )
    cached = load_cached_lightcurve(cache_path(cache_dir, kepid))
    processed = preprocess_lightcurve(cached.time_bkjd, cached.flux, tce)
    global_view, local_view = make_phase_views(
        processed.time_bkjd, processed.flux, tce
    )
    split_dir = output_dir / record["split"]
    split_dir.mkdir(parents=True, exist_ok=True)
    path = split_dir / npz_filename(record["sample_id"])
    np.savez_compressed(
        path,
        sample_id=record["sample_id"],
        kepid=kepid,
        tce_plnt_num=str(record.get("tce_plnt_num", "1")),
        tce_period=tce.period_days,
        tce_time0bk=tce.epoch_bkjd,
        tce_duration=tce.duration_hours,
        global_phase=global_view.phase,
        global_flux=global_view.flux,
        global_counts=global_view.counts,
        local_phase=local_view.phase,
        local_flux=local_view.flux,
        local_counts=local_view.counts,
    )
    return {
        "sample_id": record["sample_id"],
        "kepid": kepid,
        "split": record["split"],
        "label": int(record["binary_label"]),
        "array_path": str(path),
        "tce_period": tce.period_days,
        "tce_duration": tce.duration_hours,
        "tce_depth": float(record.get("tce_depth", 0.0) or 0.0),
        "global_bins_covered": int(np.count_nonzero(global_view.counts)),
        "local_bins_covered": int(np.count_nonzero(local_view.counts)),
    }


def build_view_dataset(
    manifest_path: Path = DEFAULT_MANIFEST,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    index_path: Path = DEFAULT_INDEX,
) -> dict:
    """Process every valid TCE with a cached star; write npz files and an index."""
    with manifest_path.open("r", encoding="utf-8") as source:
        rows = [json.loads(line) for line in source if line.strip()]
    index_rows: list[dict] = []
    skipped_no_cache, failed = 0, 0
    started = time.monotonic()
    for record in rows:
        if not record.get("is_valid_tce", False):
            continue
        if not (cache_dir / f"kic_{record['kepid']}.npz").is_file():
            skipped_no_cache += 1
            continue
        out_path = output_dir / record["split"] / npz_filename(record["sample_id"])
        if out_path.is_file():
            index_rows.append(
                {
                    "sample_id": record["sample_id"],
                    "kepid": str(record["kepid"]),
                    "split": record["split"],
                    "label": int(record["binary_label"]),
                    "array_path": str(out_path),
                    "tce_period": float(record["tce_period"]),
                    "tce_duration": float(record["tce_duration"]),
                    "tce_depth": float(record.get("tce_depth", 0.0) or 0.0),
                    "global_bins_covered": -1,
                    "local_bins_covered": -1,
                }
            )
            continue
        try:
            index_rows.append(process_tce(record, cache_dir, output_dir))
        except Exception as error:  # noqa: BLE001 - record failure, keep going
            failed += 1
            LOGGER.warning("TCE %s failed: %s", record["sample_id"], error)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with index_path.open("w", encoding="utf-8") as destination:
        for row in index_rows:
            destination.write(json.dumps(row, sort_keys=True) + "\n")
    summary = {
        "index_rows": len(index_rows),
        "skipped_no_cache": skipped_no_cache,
        "failed": failed,
        "duration_s": round(time.monotonic() - started, 1),
        "index_path": str(index_path),
        "label_counts": {
            split: {
                str(label): sum(1 for r in index_rows if r["split"] == split and r["label"] == label)
                for label in (0, 1)
            }
            for split in ("train", "validation", "test")
        },
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    """Run the view-dataset builder from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    summary = build_view_dataset(args.manifest, args.cache_dir, args.output_dir, args.index)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
