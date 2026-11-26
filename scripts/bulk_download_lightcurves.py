"""Bulk-download Kepler long-cadence light curves with a stratified, resumable plan.

Reads the TCE manifest, builds a stratified download plan (split x label),
skips stars already cached, retrieves the rest via lightkurve/MAST, and logs
progress as JSONL so the job can be monitored and resumed.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import time
from collections import Counter
from pathlib import Path

from src.data.lightcurve_loader import DEFAULT_CACHE_DIR, retrieve_lightcurve

LOGGER = logging.getLogger(__name__)


def load_manifest(path: Path) -> list[dict]:
    """Read the TCE manifest JSONL."""
    with path.open("r", encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def build_plan(
    rows: list[dict],
    targets: dict[str, dict[str, int]],
    cache_dir: Path,
    seed: int = 42,
) -> list[dict]:
    """Select stars to download, stratified by split and label.

    targets maps split -> {label: star_count}. Stars already cached are
    skipped; counts are per unique star (label taken from the star's TCEs).
    """
    by_star: dict[str, dict] = {}
    for row in rows:
        kepid = str(row["kepid"])
        star = by_star.setdefault(kepid, {"kepid": kepid, "split": row["split"], "labels": set()})
        star["labels"].add(int(row["binary_label"]))
    rng = random.Random(seed)
    plan: list[dict] = []
    for split, label_targets in targets.items():
        for label_text, count in label_targets.items():
            label = int(label_text)
            candidates = [
                star
                for star in by_star.values()
                if star["split"] == split and label in star["labels"] and not (cache_dir / f"kic_{star['kepid']}.npz").is_file()
            ]
            rng.shuffle(candidates)
            for star in candidates[:count]:
                plan.append({"kepid": star["kepid"], "split": split, "label": label})
    return plan


def run_download(
    plan: list[dict],
    cache_dir: Path,
    log_path: Path,
    max_failures: int = 50,
    delay_s: float = 0.5,
) -> dict:
    """Download planned stars, resumable, logging one JSONL line per attempt."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    succeeded, failed = 0, 0
    with log_path.open("a", encoding="utf-8") as log:
        for index, item in enumerate(plan, start=1):
            kepid = item["kepid"]
            try:
                retrieve_lightcurve(kepid, cache_dir=cache_dir)
                succeeded += 1
                status, error = "ok", ""
            except Exception as error:  # noqa: BLE001 - keep downloading on failure
                failed += 1
                status, error = "failed", str(error)[:300]
                if failed >= max_failures:
                    LOGGER.error("Stopping: %d failures reached", max_failures)
                    log.write(json.dumps({"ts": time.time(), "stop": "max_failures"}) + "\n")
                    break
            log.write(
                json.dumps(
                    {
                        "ts": time.time(),
                        "index": index,
                        "planned": len(plan),
                        "kepid": kepid,
                        "split": item["split"],
                        "label": item["label"],
                        "status": status,
                        "error": error,
                    }
                )
                + "\n"
            )
            log.flush()
            time.sleep(delay_s)
    return {"planned": len(plan), "succeeded": succeeded, "failed": failed}


def main(argv: list[str] | None = None) -> int:
    """Run the bulk download from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/processed/lightcurves_tce/tce_manifest.jsonl"))
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--log", type=Path, default=Path("outputs/logs/bulk_download.jsonl"))
    parser.add_argument("--train-pc", type=int, default=300)
    parser.add_argument("--train-nonpc", type=int, default=150)
    parser.add_argument("--validation-pc", type=int, default=40)
    parser.add_argument("--validation-nonpc", type=int, default=60)
    parser.add_argument("--test-pc", type=int, default=40)
    parser.add_argument("--test-nonpc", type=int, default=60)
    parser.add_argument("--delay", type=float, default=0.5)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    rows = load_manifest(args.manifest)
    targets = {
        "train": {"1": args.train_pc, "0": args.train_nonpc},
        "validation": {"1": args.validation_pc, "0": args.validation_nonpc},
        "test": {"1": args.test_pc, "0": args.test_nonpc},
    }
    plan = build_plan(rows, targets, args.cache_dir)
    print(f"Planned {len(plan)} downloads: {Counter((i['split'], i['label']) for i in plan)}")
    summary = run_download(plan, args.cache_dir, args.log, delay_s=args.delay)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
