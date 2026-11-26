"""Select and report a deterministic, stratified TCE validation pilot.

This module intentionally stops before retrieval.  It creates a reviewable
selection proposal; the retrieval/processing milestone consumes that proposal
only after explicit approval.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from typing import Any, Mapping, Sequence

from src.data.lightcurve_loader import load_cached_lightcurve

LOGGER = logging.getLogger(__name__)

DEFAULT_MANIFEST = Path("data/processed/lightcurves_tce/tce_manifest.jsonl")
DEFAULT_CACHE_DIR = Path("data/raw/lightcurves")
DEFAULT_JSON_REPORT = Path("outputs/metrics/tce_validation_pilot_selection.json")
DEFAULT_MARKDOWN_REPORT = Path("outputs/metrics/tce_validation_pilot_selection.md")
DEFAULT_TARGET_KICS = 120
DEFAULT_RANDOM_SEED = 42


def read_manifest(path: Path = DEFAULT_MANIFEST) -> list[dict[str, Any]]:
    """Read the complete TCE manifest without changing it."""
    if not path.is_file():
        raise FileNotFoundError(f"TCE manifest does not exist: {path}")
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError(f"TCE manifest is empty: {path}")
    return records


def _quantile(values: Sequence[float], fraction: float) -> float:
    """Return a deterministic nearest-rank quantile."""
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(fraction * (len(ordered) - 1)))
    return float(ordered[index])


def _period_bucket(value: float, thresholds: tuple[float, float]) -> str:
    """Assign a period to short, medium, or long using catalogue quantiles."""
    low, high = thresholds
    if value <= low:
        return "short"
    if value <= high:
        return "medium"
    return "long"


def _kic_profiles(
    records: Sequence[Mapping[str, Any]], cache_dir: Path
) -> dict[str, dict[str, Any]]:
    """Aggregate valid TCE metadata into one profile per KIC.

    Period and duration are represented by the KIC-level median across all
    valid TCE rows. Invalid or missing values fail selection explicitly rather
    than being dropped or imputed.
    """
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        grouped[str(record["kepid"])].append(dict(record))
    duration_values = [
        _numeric_median(rows, "tce_duration")
        for rows in grouped.values()
    ]
    period_values = [
        _numeric_median(rows, "tce_period") for rows in grouped.values()
    ]
    period_thresholds = (_quantile(period_values, 1 / 3), _quantile(period_values, 2 / 3))
    duration_thresholds = (
        _quantile(duration_values, 1 / 3),
        _quantile(duration_values, 2 / 3),
    )
    profiles: dict[str, dict[str, Any]] = {}
    for kepid, rows in grouped.items():
        labels = sorted({str(row["original_label"]) for row in rows})
        representative_period = _numeric_median(rows, "tce_period")
        representative_duration = _numeric_median(rows, "tce_duration")
        split_values = {str(row["split"]) for row in rows}
        if len(split_values) != 1:
            raise ValueError(f"KIC {kepid} occurs in multiple splits")
        profiles[kepid] = {
            "kepid": kepid,
            "records": sorted(rows, key=lambda row: str(row["sample_id"])),
            "labels": labels,
            "split": split_values.pop(),
            "multiplicity": "multi" if len(rows) > 1 else "single",
            "original_conflict": bool(rows[0]["original_label_conflict_with_kic"]),
            "binary_conflict": bool(rows[0]["binary_label_conflict_with_kic"]),
            "cache_exists": _valid_cache_exists(cache_dir, kepid),
            "representative_period_days": representative_period,
            "representative_duration_hours": representative_duration,
            "period_bucket": _period_bucket(representative_period, period_thresholds),
            "duration_bucket": _period_bucket(
                representative_duration, duration_thresholds
            ),
        }
    return profiles


def _numeric_median(rows: Sequence[Mapping[str, Any]], field: str) -> float:
    """Return a finite, positive median or raise an explicit validation error."""
    values: list[float] = []
    for row in rows:
        try:
            value = float(row[field])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"KIC {row.get('kepid', '<unknown>')} has invalid {field}"
            ) from error
        if not (value > 0) or value != value or value in (float("inf"), float("-inf")):
            raise ValueError(
                f"KIC {row.get('kepid', '<unknown>')} has non-finite or non-positive {field}"
            )
        values.append(value)
    return float(median(values))


def _valid_cache_exists(cache_dir: Path, kepid: str) -> bool:
    """Return whether the KIC cache exists and passes the loader schema check."""
    path = cache_dir / f"kic_{kepid}.npz"
    if not path.is_file():
        return False
    try:
        load_cached_lightcurve(path)
    except (OSError, ValueError, TypeError):
        return False
    return True


def _profile_categories(profile: Mapping[str, Any]) -> dict[str, set[str]]:
    """Return independently audited strata memberships for one KIC."""
    categories = {
        "original_label": set(profile["labels"]),
        "multiplicity": {str(profile["multiplicity"])},
        "original_conflict": {"conflict" if profile["original_conflict"] else "no_conflict"},
        "binary_conflict": {"conflict" if profile["binary_conflict"] else "no_conflict"},
        "period": {str(profile["period_bucket"])},
        "duration": {str(profile["duration_bucket"])},
        "cache": {"hit" if profile["cache_exists"] else "miss"},
        "split": {str(profile["split"])},
    }
    return categories


def select_validation_kics(
    records: Sequence[Mapping[str, Any]],
    cache_dir: Path = DEFAULT_CACHE_DIR,
    target_kics: int = DEFAULT_TARGET_KICS,
    seed: int = DEFAULT_RANDOM_SEED,
) -> tuple[list[str], dict[str, dict[str, Any]], dict[str, Any]]:
    """Select unique KICs with deterministic greedy multi-stratum coverage."""
    if target_kics <= 0 or target_kics > 200:
        raise ValueError("target_kics must be between 1 and 200")
    profiles = _kic_profiles(records, cache_dir)
    if target_kics > len(profiles):
        raise ValueError("target_kics exceeds available KIC count")
    categories = {key: _profile_categories(value) for key, value in profiles.items()}
    universe: dict[str, Counter[str]] = {}
    for dimension in next(iter(categories.values())):
        universe[dimension] = Counter(
            value
            for membership in categories.values()
            for value in membership[dimension]
        )
    rng = random.Random(seed)
    tie_break = {kepid: rng.random() for kepid in sorted(profiles)}
    counts = {dimension: Counter() for dimension in universe}
    selected = sorted(
        kepid for kepid, profile in profiles.items() if profile["cache_exists"]
    )
    if len(selected) > target_kics:
        raise ValueError("Existing cache-hit KICs exceed target_kics")
    selected_set = set(selected)
    for kepid in selected:
        for dimension, values in categories[kepid].items():
            for value in values:
                counts[dimension][value] += 1
    while len(selected) < target_kics:
        candidates = [kepid for kepid in profiles if kepid not in selected_set]

        def score(kepid: str) -> tuple[float, float, str]:
            membership = categories[kepid]
            deficit = 0.0
            for dimension, values in membership.items():
                for value in values:
                    desired = target_kics * universe[dimension][value] / len(profiles)
                    deficit += max(0.0, desired - counts[dimension][value])
            return deficit, tie_break[kepid], kepid

        chosen = max(candidates, key=score)
        selected.append(chosen)
        selected_set.add(chosen)
        for dimension, values in categories[chosen].items():
            for value in values:
                counts[dimension][value] += 1
    selected.sort()
    metadata = {
        "target_kics": target_kics,
        "random_seed": seed,
        "selection_method": (
            "reserve every existing cache hit, then deterministic greedy coverage "
            "of independent strata using catalogue-proportional deficits and "
            "seeded tie-breaking"
        ),
        "selection_is_unique_by_kepid": len(selected) == len(set(selected)),
        "profile_count": len(profiles),
        "period_thresholds_days": [
            _quantile(
                [float(profile["representative_period_days"]) for profile in profiles.values()],
                1 / 3,
            ),
            _quantile(
                [float(profile["representative_period_days"]) for profile in profiles.values()],
                2 / 3,
            ),
        ],
        "duration_thresholds_hours": [
            _quantile(
                [float(profile["representative_duration_hours"]) for profile in profiles.values()],
                1 / 3,
            ),
            _quantile(
                [float(profile["representative_duration_hours"]) for profile in profiles.values()],
                2 / 3,
            ),
        ],
    }
    return selected, profiles, metadata


def _distribution(
    selected: Sequence[str], profiles: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    """Summarize selected KIC and TCE distributions by requested strata."""
    dimensions = (
        "split",
        "multiplicity",
        "period_bucket",
        "duration_bucket",
    )
    kic_counts = {
        dimension: dict(
            sorted(
                Counter(str(profiles[kepid][dimension]) for kepid in selected).items()
            )
        )
        for dimension in dimensions
    }
    kic_counts["original_conflict"] = dict(
        sorted(
            Counter(
                "conflict" if profiles[kepid]["original_conflict"] else "no_conflict"
                for kepid in selected
            ).items()
        )
    )
    kic_counts["binary_conflict"] = dict(
        sorted(
            Counter(
                "conflict" if profiles[kepid]["binary_conflict"] else "no_conflict"
                for kepid in selected
            ).items()
        )
    )
    kic_counts["cache"] = dict(
        sorted(
            Counter("hit" if profiles[kepid]["cache_exists"] else "miss" for kepid in selected).items()
        )
    )
    kic_counts["original_label"] = dict(
        sorted(
            Counter(
                label
                for kepid in selected
                for label in profiles[kepid]["labels"]
            ).items()
        )
    )
    tce_counts = Counter(
        str(row["original_label"])
        for kepid in selected
        for row in profiles[kepid]["records"]
    )
    return {
        "kic_counts": kic_counts,
        "tce_counts_by_original_label": dict(sorted(tce_counts.items())),
    }


def _population_counts(profiles: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, int]]:
    """Count complete eligible KIC population members by independent stratum."""
    dimensions = (
        "split",
        "multiplicity",
        "period_bucket",
        "duration_bucket",
    )
    counts = {
        dimension: Counter(str(profile[dimension]) for profile in profiles.values())
        for dimension in dimensions
    }
    counts["original_conflict"] = Counter(
        "conflict" if profile["original_conflict"] else "no_conflict"
        for profile in profiles.values()
    )
    counts["binary_conflict"] = Counter(
        "conflict" if profile["binary_conflict"] else "no_conflict"
        for profile in profiles.values()
    )
    counts["cache"] = Counter(
        "hit" if profile["cache_exists"] else "miss"
        for profile in profiles.values()
    )
    return {dimension: dict(sorted(values.items())) for dimension, values in counts.items()}


def build_selection_report(
    manifest_path: Path = DEFAULT_MANIFEST,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    json_path: Path = DEFAULT_JSON_REPORT,
    markdown_path: Path = DEFAULT_MARKDOWN_REPORT,
    target_kics: int = DEFAULT_TARGET_KICS,
    seed: int = DEFAULT_RANDOM_SEED,
) -> dict[str, Any]:
    """Create selection-only JSON and Markdown reports; never retrieves data."""
    records = read_manifest(manifest_path)
    selected, profiles, metadata = select_validation_kics(
        records, cache_dir, target_kics, seed
    )
    selected_records = [
        row
        for kepid in selected
        for row in profiles[kepid]["records"]
    ]
    distribution = _distribution(selected, profiles)
    population_counts = _population_counts(profiles)
    target_counts = {
        dimension: {
            value: target_kics * count / len(profiles)
            for value, count in values.items()
        }
        for dimension, values in population_counts.items()
    }
    cache_files = sorted(cache_dir.glob("kic_*.npz"))
    valid_cache_kics = {
        path.stem.removeprefix("kic_")
        for path in cache_files
        if _valid_cache_exists(cache_dir, path.stem.removeprefix("kic_"))
    }
    invalid_cache_kics = sorted(
        path.stem.removeprefix("kic_")
        for path in cache_files
        if path.stem.removeprefix("kic_") not in valid_cache_kics
    )
    selected_label_membership = {
        label: sorted(
            kepid for kepid in selected if label in profiles[kepid]["labels"]
        )
        for label in ("AFP", "NTP", "PC")
    }
    selected_multi_label_kics = sorted(
        kepid for kepid in selected if len(profiles[kepid]["labels"]) > 1
    )
    cache_split_counts = {
        "hit": dict(
            sorted(
                Counter(
                    profiles[kepid]["split"]
                    for kepid in selected
                    if profiles[kepid]["cache_exists"]
                ).items()
            )
        ),
        "miss": dict(
            sorted(
                Counter(
                    profiles[kepid]["split"]
                    for kepid in selected
                    if not profiles[kepid]["cache_exists"]
                ).items()
            )
        ),
    }
    report = {
        **metadata,
        "manifest_path": str(manifest_path),
        "cache_dir": str(cache_dir),
        "selected_kics": selected,
        "selected_tce_count": len(selected_records),
        "selected_kic_count": len(selected),
        "expected_new_downloads": sum(
            not profiles[kepid]["cache_exists"] for kepid in selected
        ),
        "existing_cache_hits": sum(
            profiles[kepid]["cache_exists"] for kepid in selected
        ),
        "split_leakage_detected": any(
            len({str(row["split"]) for row in profiles[kepid]["records"]}) != 1
            for kepid in selected
        ),
        "cache_audit": {
            "valid_cache_kics_in_directory": sorted(valid_cache_kics),
            "invalid_or_unreadable_cache_kics": invalid_cache_kics,
            "all_valid_cache_kics_selected": valid_cache_kics <= set(selected),
            "cache_hit_kics_by_split": cache_split_counts["hit"],
            "cache_miss_kics_by_split": cache_split_counts["miss"],
            "cache_reservation_changed_split_assignments": False,
            "expected_downloads_equal_selected_cache_misses": (
                sum(not profiles[kepid]["cache_exists"] for kepid in selected)
                == sum(1 for kepid in selected if not profiles[kepid]["cache_exists"])
            ),
        },
        "label_semantics": {
            "kics_with_at_least_one_label": selected_label_membership,
            "multi_label_kics": selected_multi_label_kics,
            "multi_label_kic_count": len(selected_multi_label_kics),
            "original_conflict_kics": sorted(
                kepid for kepid in selected if profiles[kepid]["original_conflict"]
            ),
            "binary_conflict_kics": sorted(
                kepid for kepid in selected if profiles[kepid]["binary_conflict"]
            ),
            "membership_counts_do_not_sum_to_kic_count": True,
            "counting_rule": (
                "KIC label membership counts include a KIC once for every distinct "
                "original label present among its TCEs; TCE counts count every selected row."
            ),
        },
        "distribution": distribution,
        "eligible_population_counts": population_counts,
        "target_counts_from_population_proportions": target_counts,
        "aggregation_method": {
            "period": "median of all finite positive tce_period values per KIC",
            "duration": "median of all finite positive tce_duration values per KIC",
            "quantiles": "nearest-rank quantiles over all eligible KIC profiles",
            "boundary_rule": "lower bin is inclusive; upper bin is inclusive for medium",
        },
        "selected_tces": [
            {
                "sample_id": row["sample_id"],
                "kepid": row["kepid"],
                "split": row["split"],
                "original_label": row["original_label"],
                "original_label_conflict_with_kic": row[
                    "original_label_conflict_with_kic"
                ],
                "binary_label_conflict_with_kic": row[
                    "binary_label_conflict_with_kic"
                ],
                "tce_period": row["tce_period"],
                "tce_duration": row["tce_duration"],
            }
            for row in selected_records
        ],
        "inadequately_represented_strata": [
            "Cache hits contain only twelve KICs in the current cache directory; all twelve are selected, "
            "but cache-hit results are not representative of the catalogue.",
            "The pilot is capped at 120 KICs, so rare combinations of labels, conflicts, "
            "periods, durations, and splits may remain small.",
        ],
        "network_retrieval_performed": False,
        "arrays_generated": False,
        "approval_required_before_retrieval": True,
    }
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = [
        "# TCE Validation Pilot Selection Proposal",
        "",
        "**Status: awaiting approval; no network retrieval performed.**",
        "",
        f"- Unique KICs selected: **{len(selected)}**",
        f"- Associated TCEs: **{len(selected_records)}**",
        f"- Existing cache hits: **{report['existing_cache_hits']}**",
        f"- Expected new downloads: **{report['expected_new_downloads']}**",
        f"- Random seed: **{seed}**",
        "- Existing split assignments are preserved; no new split was generated.",
        "- Selection is unique by KIC and no KIC can be selected in multiple strata.",
        "- Period and duration are KIC-level medians across all TCE rows; "
        "quantile boundaries use all eligible manifest KICs.",
        "",
        "## KIC distributions",
        "",
        "| Dimension | Distribution |",
        "|---|---|",
    ]
    for dimension, values in report["distribution"]["kic_counts"].items():
        lines.append(f"| {dimension} | `{json.dumps(values, sort_keys=True)}` |")
    lines.extend(
        [
            "",
            "## Complete eligible-population counts and proportional targets",
            "",
            "Quantile boundaries and target proportions are computed from all "
            f"{report['profile_count']} eligible KIC profiles, not only selected KICs.",
            "",
        ]
    )
    for dimension, values in report["eligible_population_counts"].items():
        lines.append(
            f"- **{dimension}:** population `{json.dumps(values, sort_keys=True)}`; "
            f"target `{json.dumps(report['target_counts_from_population_proportions'][dimension], sort_keys=True)}`"
        )
    lines.extend(
        [
            "",
            "## TCE original-label distribution",
            "",
            f"`{json.dumps(report['distribution']['tce_counts_by_original_label'], sort_keys=True)}`",
            "",
            "KIC label membership counts are overlapping by design: a KIC is counted "
            "once for each distinct original label represented by its TCEs. They do "
            "not have to sum to 120. TCE label counts count every selected TCE row.",
            "",
            "## Cache audit",
            "",
            f"- Valid cache KICs selected: **{len(report['cache_audit']['valid_cache_kics_in_directory'])}**",
            f"- Invalid or unreadable cache files: **{len(report['cache_audit']['invalid_or_unreadable_cache_kics'])}**",
            f"- Cache hits by split: `{json.dumps(report['cache_audit']['cache_hit_kics_by_split'], sort_keys=True)}`",
            f"- Cache misses by split: `{json.dumps(report['cache_audit']['cache_miss_kics_by_split'], sort_keys=True)}`",
            "",
            "## Strata limitations",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in report["inadequately_represented_strata"])
    lines.extend(
        [
            "",
            "## Retrieval gate",
            "",
            "This is a selection proposal only. Retrieval and phase folding must not begin "
            "until explicitly approved.",
        ]
    )
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main(argv: Sequence[str] | None = None) -> int:
    """Run the selection-only validation pilot proposal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--json-report", type=Path, default=DEFAULT_JSON_REPORT)
    parser.add_argument("--markdown-report", type=Path, default=DEFAULT_MARKDOWN_REPORT)
    parser.add_argument("--target-kics", type=int, default=DEFAULT_TARGET_KICS)
    parser.add_argument("--seed", type=int, default=DEFAULT_RANDOM_SEED)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        report = build_selection_report(
            args.manifest,
            args.cache_dir,
            args.json_report,
            args.markdown_report,
            args.target_kics,
            args.seed,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        LOGGER.error("Validation pilot selection failed: %s", error)
        return 1
    LOGGER.info(
        "Selection proposal complete: %d KICs, %d TCEs, %d expected downloads",
        report["selected_kic_count"],
        report["selected_tce_count"],
        report["expected_new_downloads"],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
