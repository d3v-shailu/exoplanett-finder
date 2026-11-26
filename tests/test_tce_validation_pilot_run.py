"""Offline reliability tests for the resumable validation-pilot runner."""

import hashlib
import importlib.util
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
from astropy.io import fits

from src.data.lightcurve_loader import (
    RetrievalResult,
    load_cached_lightcurve,
    retrieve_lightcurve,
    save_cached_lightcurve,
    validate_fits_download,
)
from src.features.atomic_io import (
    canonical_lock_path,
    canonical_path,
    exclusive_publish,
    project_root,
)
from src.features.tce_validation_pilot_run import (
    _astropy_status_for_error,
    _build_report,
    _output_path,
    _retrieve_once_bounded,
    _retrieve_worker_payload,
    _retrieve_with_retries,
    _validated_output,
    _write_array_atomically,
    _write_text_atomically,
)
from src.features.tce_validation_pilot_step6c import (
    _is_recovery_command,
    _parse_windows_process_output,
    active_recovery_processes,
    assert_no_active_recovery_process,
    canary_passes,
    validate_baseline,
    validate_canary_array,
    verify_canary_integrity,
)


def array_payload(sample_id: str = "sample") -> dict[str, np.ndarray]:
    """Create the minimum valid pilot-array payload."""
    return {
        "sample_id": np.asarray(sample_id),
        "global_phase": np.zeros(2001),
        "global_flux": np.ones(2001),
        "global_counts": np.ones(2001, dtype=int),
        "local_phase": np.zeros(201),
        "local_flux": np.ones(201),
        "local_counts": np.ones(201, dtype=int),
    }


def _record(
    path: Path, root: Path, validation_status: str = "valid"
) -> dict[str, object]:
    """Create a small baseline record for an offline fixture."""
    return {
        "relative_path": path.relative_to(root).as_posix(),
        "size_bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "validation_status": validation_status,
    }


def _canary_payload() -> dict[str, np.ndarray]:
    """Create a metadata-complete valid canary payload."""
    payload = array_payload("canary")
    payload.update(
        {
            "kepid": np.asarray("1724961"),
            "split": np.asarray("train"),
            "original_label": np.asarray("NTP"),
            "binary_label": np.asarray(0),
        }
    )
    return payload


def _fixture(root: Path) -> tuple[Path, Path, Path, dict[str, object]]:
    """Create immutable baseline files in a temporary fixture."""
    arrays = root / "arrays"
    caches = root / "caches"
    arrays.mkdir()
    caches.mkdir()
    original = arrays / "original.npz"
    _write_array_atomically(original, array_payload("original"))
    cache = caches / "kic_1.npz"
    cache.write_bytes(b"cache")
    backup = root / "kic_2.npz.invalid"
    backup.write_bytes(b"backup")
    baseline = {
        "arrays": [_record(original, root)],
        "caches": [_record(cache, root)],
        "invalid_backups": [_record(backup, root, "invalid")],
    }
    return root, arrays, caches, baseline


def _load_canary_module():
    """Load the canary script as an isolated module for offline tests."""
    path = Path(__file__).resolve().parents[1] / "scripts" / "tce_validation_pilot_step6c_canary.py"
    spec = importlib.util.spec_from_file_location("step6c_canary_under_test", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load the Step 6C canary script")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeQueue:
    """Minimal multiprocessing queue double for offline retrieval tests."""

    def __init__(self, payload: object = None) -> None:
        self.payload = payload

    def close(self) -> None:
        pass

    def join_thread(self) -> None:
        pass

    def empty(self) -> bool:
        return False

    def get(self) -> object:
        return self.payload


class _FakeProcess:
    """Minimal multiprocessing process double for offline retrieval tests."""

    def __init__(self, args: tuple[object, ...]) -> None:
        self.args = args
        self.terminated = False

    def start(self) -> None:
        Path(self.args[2]).mkdir(parents=True, exist_ok=True)

    def join(self, _: float | None = None) -> None:
        pass

    def is_alive(self) -> bool:
        return False

    def terminate(self) -> None:
        self.terminated = True


class _FakeContext:
    """Minimal multiprocessing context double for offline retrieval tests."""

    def __init__(self, payload: object = None) -> None:
        self.payload = payload

    def Queue(self) -> _FakeQueue:
        return _FakeQueue(self.payload)

    def Process(self, *, args: tuple[object, ...], **_: object) -> _FakeProcess:
        return _FakeProcess(args)


class _FakeConnection:
    """Minimal multiprocessing connection double for offline retrieval tests."""

    def __init__(self, payload: object = None) -> None:
        self.payload = payload
        self.closed = False

    def send(self, payload: object) -> None:
        self.payload = payload

    def poll(self, timeout: float | None = None) -> bool:
        return self.payload is not None

    def recv(self) -> object:
        return self.payload

    def close(self) -> None:
        self.closed = True


class _FakePipeContext:
    """Context double that exercises the reliable Pipe result channel."""

    def __init__(self, payload: object = None) -> None:
        self.parent = _FakeConnection(payload)
        self.child = _FakeConnection(None)

    def Pipe(self, duplex: bool = False) -> tuple[_FakeConnection, _FakeConnection]:
        return self.parent, self.child

    def Process(self, *, args: tuple[object, ...], **_: object) -> _FakeProcess:
        return _FakeProcess(args)


class TceValidationPilotReliabilityTests(unittest.TestCase):
    """Verify atomic writes, validation, and protection of existing outputs."""

    def test_cache_write_is_atomic_and_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "kic_1.npz"
            save_cached_lightcurve(
                RetrievalResult("1", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"),
                path,
            )
            result = load_cached_lightcurve(path)
            self.assertEqual(result.kepid, "1")
            self.assertEqual(list(Path(directory).glob(".*")), [])

    def test_corrupt_array_is_rejected_and_interrupted_write_leaves_no_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.npz"
            with mock.patch(
                "src.features.tce_validation_pilot_run.np.savez_compressed",
                side_effect=lambda target, **_: Path(target).write_bytes(b"bad"),
            ):
                with self.assertRaises(ValueError):
                    _write_array_atomically(path, array_payload())
            self.assertFalse(path.exists())
            self.assertFalse(list(Path(directory).glob(".*")))

    def test_valid_existing_output_is_protected_and_detected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.npz"
            _write_array_atomically(path, array_payload("sample"))
            before = path.read_bytes()
            self.assertTrue(_validated_output(path, "sample"))
            with self.assertRaises(FileExistsError):
                _write_array_atomically(path, array_payload("sample"))
            self.assertEqual(before, path.read_bytes())

    def test_invalid_existing_output_requires_authorization(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.npz"
            path.write_bytes(b"corrupt")
            self.assertFalse(_validated_output(path, "sample"))
            with self.assertRaises(ValueError):
                _write_array_atomically(path, array_payload("sample"))
            self.assertEqual(path.read_bytes(), b"corrupt")

    def test_report_write_is_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.json"
            _write_text_atomically(path, '{"status": "partial"}\n')
            self.assertEqual(path.read_text(encoding="utf-8"), '{"status": "partial"}\n')
            self.assertFalse(list(Path(directory).glob(".*")))

    def test_existing_outputs_are_reportable_without_metrics(self) -> None:
        selection = {"selected_kics": ["1"], "selected_tce_count": 1}
        outcome = {
            "sample_id": "sample",
            "kepid": "1",
            "split": "train",
            "original_label": "AFP",
            "status": "VALID_EXISTING",
        }
        report = _build_report(selection, [], [outcome], Path("outputs"))
        self.assertEqual(report["successful_tce_count"], 1)
        self.assertEqual(report["failed_tce_count"], 0)

    def test_valid_and_truncated_fits_are_distinguished(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            valid = root / "valid.fits"
            fits.HDUList(
                [fits.PrimaryHDU(), fits.ImageHDU(data=np.ones((2, 2)))]
            ).writeto(valid)
            self.assertEqual(validate_fits_download(root), [valid])
            truncated = root / "truncated.fits"
            truncated.write_bytes(valid.read_bytes()[:128])
            with self.assertRaisesRegex(ValueError, "Invalid FITS download"):
                validate_fits_download(root)

    def test_retrieval_uses_isolated_download_dir_and_no_stale_cache(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache_dir = root / "cache"
            download_dir = root / "attempt"
            captured: dict[str, str] = {}

            def download_all(*, download_dir: str, **_: object) -> object:
                captured["download_dir"] = download_dir
                fits_dir = Path(download_dir) / "mastDownload"
                fits_dir.mkdir(parents=True)
                fits.HDUList(
                    [fits.PrimaryHDU(), fits.ImageHDU(data=np.ones((2, 2)))]
                ).writeto(fits_dir / "product.fits")
                stitched = SimpleNamespace(
                    time=SimpleNamespace(value=np.asarray([1.0, 2.0])),
                    flux=SimpleNamespace(value=np.asarray([1.0, 1.0])),
                )

                class Collection:
                    def __len__(self) -> int:
                        return 1

                    def __iter__(self) -> object:
                        return iter([SimpleNamespace(quarter=1)])

                    def stitch(self) -> object:
                        return stitched

                return Collection()

            fake_search = SimpleNamespace(download_all=download_all)
            with mock.patch(
                "lightkurve.search_lightcurve", return_value=fake_search
            ):
                result = retrieve_lightcurve("42", cache_dir, download_dir)
            self.assertEqual(result.kepid, "42")
            self.assertEqual(Path(captured["download_dir"]), download_dir)
            self.assertTrue((cache_dir / "kic_42.npz").is_file())

    def test_corrupt_retry_then_success_and_exhaustion(self) -> None:
        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                side_effect=[ValueError("Invalid FITS download"), valid],
            ) as attempt:
                result, status, attempts = _retrieve_with_retries("42", root, 2, 0, 1)
            self.assertEqual(result, valid)
            self.assertEqual(status, "download_success")
            self.assertEqual(attempts, 2)
            self.assertEqual(attempt.call_count, 2)
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                side_effect=ValueError("Invalid FITS download"),
            ):
                with self.assertRaisesRegex(RuntimeError, "attempt 2"):
                    _retrieve_with_retries("42", root, 2, 0, 1)

    def test_timeout_reaps_child_and_cleans_attempt_directory(self) -> None:
        class FakeQueue:
            def close(self) -> None:
                pass

            def join_thread(self) -> None:
                pass

            def empty(self) -> bool:
                return True

        class FakeProcess:
            def __init__(self, args: tuple[object, ...]) -> None:
                self.args = args
                self.terminated = False
                self.join_count = 0

            def start(self) -> None:
                Path(self.args[2]).mkdir(parents=True, exist_ok=True)
                (Path(self.args[2]) / "partial.fits").write_bytes(b"partial")

            def join(self, _: float | None = None) -> None:
                self.join_count += 1

            def is_alive(self) -> bool:
                return True

            def terminate(self) -> None:
                self.terminated = True

        class FakeContext:
            def __init__(self) -> None:
                self.process: FakeProcess | None = None

            def Queue(self) -> FakeQueue:
                return FakeQueue()

            def Process(self, *, args: tuple[object, ...], **_: object) -> FakeProcess:
                self.process = FakeProcess(args)
                return self.process

        with tempfile.TemporaryDirectory() as directory:
            context = FakeContext()
            provenance: list[dict[str, object]] = []
            with mock.patch(
                "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                return_value=context,
            ):
                with self.assertRaises(TimeoutError):
                    _retrieve_once_bounded(
                        "42", Path(directory), 0.01, provenance=provenance
                    )
            self.assertIsNotNone(context.process)
            assert context.process is not None
            self.assertTrue(context.process.terminated)
            self.assertGreaterEqual(context.process.join_count, 1)
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertEqual(provenance[0]["astropy_validation"], "not_completed")
            self.assertEqual(provenance[0]["status"], "failure")
            self.assertEqual(provenance[0]["cleanup_status"], "success")
            self.assertIsNotNone(provenance[0]["duration_seconds"])
            self.assertEqual(provenance[0]["source_fits"][0]["size_bytes"], 7)

    def test_integrity_allows_one_new_canary_array(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            arrays = root / "arrays"
            caches = root / "caches"
            arrays.mkdir()
            caches.mkdir()
            original = arrays / "original.npz"
            _write_array_atomically(original, array_payload("original"))
            cache = caches / "kic_1.npz"
            cache.write_bytes(b"cache")
            backup = root / "kic_2.npz.invalid"
            backup.write_bytes(b"backup")
            baseline = {
                "arrays": [_record(original, root)],
                "caches": [_record(cache, root)],
                "invalid_backups": [_record(backup, root, "invalid")],
            }
            canary = arrays / "canary.npz"
            _write_array_atomically(canary, _canary_payload())
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=canary,
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertTrue(result["all_checks_pass"])
            self.assertEqual(result["arrays"]["unexpected"], [])

    def test_integrity_allows_one_new_canary_cache(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            arrays = root / "arrays"
            caches = root / "caches"
            arrays.mkdir()
            caches.mkdir()
            original = arrays / "original.npz"
            _write_array_atomically(original, array_payload("original"))
            cache = caches / "kic_1.npz"
            cache.write_bytes(b"cache")
            backup = root / "kic_2.npz.invalid"
            backup.write_bytes(b"backup")
            baseline = {
                "arrays": [_record(original, root)],
                "caches": [_record(cache, root)],
                "invalid_backups": [_record(backup, root, "invalid")],
            }
            new_cache = caches / "kic_1724961.npz"
            new_cache.write_bytes(b"new-cache")
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=arrays / "missing.npz",
                expected_cache_path=new_cache,
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertTrue(result["all_checks_pass"])
            self.assertEqual(result["canary_cache"]["size_bytes"], 9)

    def test_integrity_rejects_unexpected_file_creation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root, arrays, caches, baseline = _fixture(root=Path(directory))
            unexpected = arrays / "unexpected.npz"
            _write_array_atomically(unexpected, array_payload("unexpected"))
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=arrays / "missing.npz",
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertFalse(result["all_checks_pass"])
            self.assertIn("arrays/unexpected.npz", result["arrays"]["unexpected"])
            (caches / "unexpected.tmp").write_bytes(b"unexpected")
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=arrays / "missing.npz",
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertFalse(result["all_checks_pass"])
            self.assertIn("caches/unexpected.tmp", result["caches"]["unexpected"])

    def test_integrity_rejects_existing_file_modification(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root, arrays, caches, baseline = _fixture(root=Path(directory))
            (arrays / "original.npz").write_bytes(b"modified")
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=arrays / "missing.npz",
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertFalse(result["all_checks_pass"])
            self.assertEqual(result["arrays"]["modified"], ["arrays/original.npz"])

    def test_active_recovery_detection_aborts(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "Active recovery process"):
            assert_no_active_recovery_process(
                process_lines=[(999999, "python -m src.features.tce_validation_pilot_run")]
            )

    def test_process_identity_avoids_substring_false_positives(self) -> None:
        self.assertTrue(
            _is_recovery_command(
                r'"C:\Python\python.exe" -m src.features.tce_validation_pilot_run'
            )
        )
        self.assertTrue(
            _is_recovery_command(
                r'py -3.14 scripts\tce_validation_pilot_step6c_canary.py'
            )
        )
        self.assertFalse(_is_recovery_command("python -m unrelated.tce_validation_pilot_run"))
        self.assertFalse(_is_recovery_command("python wrapper_step6c_canary_helper.py"))

    def test_windows_process_output_parser_fails_closed(self) -> None:
        parsed = _parse_windows_process_output(
            '{"ProcessId": 10, "Name": "python.exe", "CommandLine": "python -m unrelated"}'
        )
        self.assertEqual(
            parsed,
            [{"pid": 10, "name": "python.exe", "command_line": "python -m unrelated"}],
        )
        with self.assertRaises(RuntimeError):
            _parse_windows_process_output("not-json")
        null_parsed = _parse_windows_process_output(
            '{"ProcessId": 11, "Name": "System", "CommandLine": null}'
        )
        self.assertEqual(
            null_parsed, [{"pid": 11, "name": "System", "command_line": None}]
        )

    def test_process_enumeration_failure_is_not_silent(self) -> None:
        with mock.patch(
            "src.features.tce_validation_pilot_step6c.subprocess.run",
            side_effect=OSError("powershell unavailable"),
        ):
            with self.assertRaises(OSError):
                active_recovery_processes()

    def test_baseline_rejects_duplicate_missing_and_unexpected_records(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root, arrays, caches, baseline = _fixture(root=Path(directory))
            duplicate = dict(baseline["arrays"][0])
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                validate_baseline(
                    root,
                    {**baseline, "arrays": [duplicate, duplicate]},
                    expected_array_count=2,
                    expected_cache_count=1,
                )
            missing = dict(baseline["arrays"][0])
            missing["relative_path"] = "arrays/missing.txt"
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                validate_baseline(
                    root,
                    {**baseline, "arrays": [missing]},
                    expected_array_count=1,
                    expected_cache_count=1,
                )
            deleted = arrays / "original.npz"
            deleted.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                validate_baseline(root, baseline, expected_array_count=1, expected_cache_count=1)

    def test_integrity_rejects_deleted_original_and_changed_backup(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root, arrays, caches, baseline = _fixture(root=Path(directory))
            (arrays / "original.npz").unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                verify_canary_integrity(
                    root,
                    baseline,
                    arrays,
                    caches,
                    expected_array_path=arrays / "missing.npz",
                    expected_array_count=1,
                    expected_cache_count=1,
                )
            _write_array_atomically(arrays / "original.npz", array_payload("original"))
            backup = root / "kic_2.npz.invalid"
            backup.write_bytes(b"changed")
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=arrays / "missing.npz",
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertFalse(result["invalid_backup_match"])

    def test_scientific_array_validation_rejects_nan_populated_bin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "canary.npz"
            payload = _canary_payload()
            payload["global_flux"][0] = np.nan
            _write_array_atomically(path, payload)
            expected = {
                "sample_id": "canary",
                "kepid": "1724961",
                "split": "train",
                "original_label": "NTP",
                "binary_label": 0,
            }
            details = validate_canary_array(path, expected)
            self.assertFalse(details["valid"])
            self.assertFalse(details["finite_populated_values"])

    def test_invalid_canary_output_and_post_publish_failure_cannot_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "canary.npz"
            _write_array_atomically(path, array_payload("wrong"))
            expected = {
                "sample_id": "expected",
                "kepid": "1724961",
                "split": "train",
                "original_label": "NTP",
                "binary_label": 0,
            }
            self.assertFalse(validate_canary_array(path, expected)["valid"])
            integrity = {"all_checks_pass": True}
            self.assertFalse(
                canary_passes(
                    retrieval_succeeded=True,
                    canary_array_valid=True,
                    integrity=integrity,
                    post_publish_error=RuntimeError("report failure"),
                )
            )
            self.assertTrue(
                canary_passes(
                    retrieval_succeeded=True,
                    canary_array_valid=True,
                    integrity=integrity,
                )
            )

    def test_nested_cache_artifacts_are_rejected_recursively(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            arrays = root / "arrays"
            caches = root / "caches"
            arrays.mkdir()
            caches.mkdir()
            original = arrays / "original.npz"
            _write_array_atomically(original, array_payload("original"))
            cache = caches / "kic_1.npz"
            cache.write_bytes(b"cache")
            backup = caches / "kic_2.npz.invalid"
            backup.write_bytes(b"backup")
            baseline = {
                "arrays": [_record(original, root)],
                "caches": [_record(cache, root)],
                "invalid_backups": [_record(backup, root, "invalid")],
            }
            nested = caches / "nested"
            nested.mkdir()
            (nested / "download.fits").write_bytes(b"fits")
            (nested / "kic_1.npz.tmp").write_bytes(b"temporary")
            (nested / "kic_3.npz.invalid").write_bytes(b"nested backup")
            result = verify_canary_integrity(
                root,
                baseline,
                arrays,
                caches,
                expected_array_path=arrays / "missing.npz",
                expected_array_count=1,
                expected_cache_count=1,
            )
            self.assertFalse(result["all_checks_pass"])
            self.assertIn("caches/nested/download.fits", result["caches"]["unexpected"])
            self.assertIn("caches/nested/kic_1.npz.tmp", result["caches"]["unexpected"])
            self.assertIn("caches/nested", result["caches"]["unexpected_directories"])
            self.assertEqual(
                result["unexpected_invalid_backups"],
                ["caches/nested/kic_3.npz.invalid"],
            )

    def test_cleanup_failure_is_a_hard_attempt_failure(self) -> None:
        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )

        class FakeQueue:
            def close(self) -> None:
                pass

            def join_thread(self) -> None:
                pass

            def empty(self) -> bool:
                return False

            def get(self) -> object:
                return {"ok": True, "kepid": "42", "source": "mast"}

        class FakeProcess:
            def __init__(self, args: tuple[object, ...]) -> None:
                self.args = args

            def start(self) -> None:
                Path(self.args[2]).mkdir(parents=True, exist_ok=True)

            def join(self, _: float | None = None) -> None:
                pass

            def is_alive(self) -> bool:
                return False

            def terminate(self) -> None:
                pass

        class FakeContext:
            def Queue(self) -> FakeQueue:
                return FakeQueue()

            def Process(self, *, args: tuple[object, ...], **_: object) -> FakeProcess:
                return FakeProcess(args)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cache").mkdir()
            provenance: list[dict[str, object]] = []
            with mock.patch(
                "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                return_value=FakeContext(),
            ), mock.patch(
                "src.features.tce_validation_pilot_run._validated_cache",
                return_value=True,
            ), mock.patch(
                "src.features.tce_validation_pilot_run.load_cached_lightcurve",
                return_value=valid,
            ), mock.patch(
                "src.features.tce_validation_pilot_run._cleanup_attempt_directory",
                side_effect=OSError("directory is locked"),
            ):
                with self.assertRaisesRegex(RuntimeError, "cleanup failed"):
                    _retrieve_once_bounded(
                        "42", root / "cache", 1, provenance=provenance
                    )
            self.assertEqual(provenance[0]["status"], "failure")
            self.assertEqual(provenance[0]["cleanup_status"], "failure")
            self.assertIn("directory is locked", str(provenance[0]["cleanup_error"]))
            self.assertEqual(provenance[0]["astropy_validation"], "passed")

    def test_cleanup_failure_then_retry_preserves_earlier_diagnostics(self) -> None:
        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )
        provenance: list[dict[str, object]] = []

        def attempt(*_: object, **__: object) -> RetrievalResult:
            if not provenance:
                provenance.append(
                    {
                        "attempt": 1,
                        "status": "failure",
                        "cleanup_status": "failure",
                        "cleanup_error": "OSError: directory is locked",
                    }
                )
                raise RuntimeError("Attempt cleanup failed: directory is locked")
            provenance.append(
                {"attempt": 2, "status": "success", "cleanup_status": "success"}
            )
            return valid

        with tempfile.TemporaryDirectory() as directory:
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                side_effect=attempt,
            ):
                result, status, attempts = _retrieve_with_retries(
                    "42", Path(directory), 2, 0, 1, provenance=provenance
                )
        self.assertEqual(result, valid)
        self.assertEqual(status, "download_success")
        self.assertEqual(attempts, 2)
        self.assertEqual(len(provenance), 2)
        self.assertEqual(provenance[0]["cleanup_status"], "failure")
        self.assertEqual(provenance[1]["cleanup_status"], "success")

    def test_pre_attempt_gate_runs_before_every_retry_and_can_abort(self) -> None:
        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )
        calls: list[str] = []
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                side_effect=[ValueError("Invalid FITS download"), valid],
            ):
                _retrieve_with_retries(
                    "42",
                    Path(directory),
                    2,
                    0,
                    1,
                    pre_attempt_gate=lambda: calls.append("gate"),
                )
        self.assertEqual(calls, ["gate", "gate"])
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                return_value=valid,
            ) as attempt:
                with self.assertRaisesRegex(RuntimeError, "active process"):
                    _retrieve_with_retries(
                        "42",
                        Path(directory),
                        2,
                        0,
                        1,
                        pre_attempt_gate=lambda: (_ for _ in ()).throw(
                            RuntimeError("active process")
                        ),
                    )
            self.assertEqual(attempt.call_count, 0)

    def test_quoted_and_direct_path_process_matching(self) -> None:
        self.assertTrue(
            _is_recovery_command(
                r'"C:\Program Files\Python\python.exe" -m src.features.tce_validation_pilot_run'
            )
        )
        self.assertTrue(
            _is_recovery_command(
                r'"C:\Repo\python.exe" "C:\Repo\scripts\tce_validation_pilot_step6c_canary.py"'
            )
        )
        self.assertTrue(
            _is_recovery_command(r"python.exe scripts\tce_validation_pilot_step6c_canary.py")
        )
        self.assertTrue(
            _is_recovery_command(r'"C:\Repo\scripts\tce_validation_pilot_step6c_canary.py"')
        )
        self.assertFalse(
            _is_recovery_command(r'"C:\Repo\python.exe" -m src.features.unrelated')
        )

    def test_powershell_wrapped_recovery_is_detected(self) -> None:
        self.assertTrue(
            _is_recovery_command(
                'powershell -Command "python -m src.features.tce_validation_pilot_run"'
            )
        )
        self.assertTrue(
            _is_recovery_command(
                'pwsh -Command "py scripts\\tce_validation_pilot_step6c_canary.py"'
            )
        )
        self.assertTrue(
            _is_recovery_command(
                'cmd.exe /c "python -m src.features.tce_validation_pilot_run"'
            )
        )

    def test_split_inline_import_is_detected(self) -> None:
        self.assertTrue(
            _is_recovery_command(
                'python -c "from src.features import tce_validation_pilot_run as r; r.main()"'
            )
        )
        self.assertTrue(
            _is_recovery_command(
                'python -c "import src.features.tce_validation_pilot_step6c as s; s.main()"'
            )
        )
        self.assertFalse(
            _is_recovery_command(
                'python -c "from src.features import unrelated as r; r.main()"'
            )
        )

    def test_unparseable_sensitive_command_fails_closed(self) -> None:
        with self.assertRaises(RuntimeError):
            active_recovery_processes(
                process_lines=[
                    {
                        "pid": 21,
                        "name": "python.exe",
                        "command_line": 'python -c "unterminated',
                    }
                ]
            )

    def test_canonical_lock_path_is_cwd_independent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = (root / "outputs" / "metrics" / ".recovery.lock").resolve()
            self.assertEqual(canonical_lock_path(root), expected)
            self.assertEqual(
                canonical_path(Path("outputs/metrics/.recovery.lock"), root),
                expected,
            )
        self.assertEqual(project_root(), Path(__file__).resolve().parents[1])

    def test_queue_empty_race_does_not_fail_successful_worker(self) -> None:
        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )

        class RaceQueue:
            def close(self) -> None:
                pass

            def join_thread(self) -> None:
                pass

            def empty(self) -> bool:
                # Deliberately unreliable: the old code trusted this signal.
                return True

            def get(self, timeout: float | None = None) -> object:
                return {
                    "ok": True,
                    "kepid": "42",
                    "source": "mast",
                    "fits_validation": "passed",
                }

        class RaceProcess:
            def __init__(self, args: tuple[object, ...]) -> None:
                self.args = args

            def start(self) -> None:
                Path(self.args[2]).mkdir(parents=True, exist_ok=True)

            def join(self, _: float | None = None) -> None:
                pass

            def is_alive(self) -> bool:
                return False

            def terminate(self) -> None:
                pass

        class RaceContext:
            def Queue(self) -> RaceQueue:
                return RaceQueue()

            def Process(self, *, args: tuple[object, ...], **_: object) -> RaceProcess:
                return RaceProcess(args)

        for _ in range(50):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "cache").mkdir()
                provenance: list[dict[str, object]] = []
                with mock.patch(
                    "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                    return_value=RaceContext(),
                ), mock.patch(
                    "src.features.tce_validation_pilot_run._validated_cache",
                    return_value=True,
                ), mock.patch(
                    "src.features.tce_validation_pilot_run.load_cached_lightcurve",
                    return_value=valid,
                ):
                    result = _retrieve_once_bounded(
                        "42", root / "cache", 1, provenance=provenance
                    )
                self.assertEqual(result.kepid, valid.kepid)
                self.assertEqual(result.source, valid.source)
                self.assertEqual(result.quarters, valid.quarters)
                np.testing.assert_array_equal(result.time_bkjd, valid.time_bkjd)
                np.testing.assert_array_equal(result.flux, valid.flux)
                self.assertEqual(provenance[0]["worker_state"], "success")

    def test_pipe_result_channel_reports_success_and_missing_result(self) -> None:
        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )
        # The real cache loader always reports source="cache"; the worker's
        # observed source must take precedence after a fresh download.
        cache_loaded = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "cache"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cache").mkdir()
            provenance: list[dict[str, object]] = []
            context = _FakePipeContext(
                {
                    "ok": True,
                    "kepid": "42",
                    "source": "mast",
                    "fits_validation": "passed",
                    "cache_publication": "published",
                }
            )
            with mock.patch(
                "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                return_value=context,
            ), mock.patch(
                "src.features.tce_validation_pilot_run._validated_cache",
                return_value=True,
            ), mock.patch(
                "src.features.tce_validation_pilot_run.load_cached_lightcurve",
                return_value=cache_loaded,
            ):
                result = _retrieve_once_bounded(
                    "42", root / "cache", 1, provenance=provenance
                )
            self.assertEqual(result.kepid, valid.kepid)
            self.assertEqual(result.source, "mast")
            self.assertEqual(result.quarters, valid.quarters)
            np.testing.assert_array_equal(result.time_bkjd, valid.time_bkjd)
            np.testing.assert_array_equal(result.flux, valid.flux)
            self.assertEqual(provenance[0]["worker_state"], "success")
            self.assertEqual(provenance[0]["cache_publication"], "published")
            self.assertEqual(provenance[0]["retrieval_status"], "download_success")
            self.assertTrue(context.child.closed)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cache").mkdir()
            provenance = []
            with mock.patch(
                "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                return_value=_FakePipeContext(None),
            ):
                with self.assertRaisesRegex(RuntimeError, "produced no result"):
                    _retrieve_once_bounded(
                        "42", root / "cache", 1, provenance=provenance
                    )
            self.assertEqual(provenance[0]["worker_state"], "missing")

    def test_retry_cache_reuse_is_not_labeled_download_success(self) -> None:
        cache_result = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "cache"
        )
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                side_effect=[ValueError("Invalid FITS download"), cache_result],
            ):
                result, status, attempts = _retrieve_with_retries(
                    "42", Path(directory), 2, 0, 1
                )
        self.assertEqual(result, cache_result)
        self.assertEqual(status, "cache_reuse")
        self.assertEqual(attempts, 2)

    def test_first_attempt_download_then_failure_second_cache_reuse(self) -> None:
        cache_result = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "cache"
        )
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch(
                "src.features.tce_validation_pilot_run._retrieve_once_bounded",
                side_effect=[ValueError("Invalid FITS download"), cache_result],
            ):
                _, status, attempts = _retrieve_with_retries(
                    "42", Path(directory), 2, 0, 1
                )
        self.assertEqual(status, "cache_reuse")
        self.assertEqual(attempts, 2)

    def test_cache_publication_failure_preserves_fits_success_and_status(self) -> None:
        provenance: list[dict[str, object]] = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cache").mkdir()
            context = _FakePipeContext(
                {
                    "ok": True,
                    "kepid": "42",
                    "source": "mast",
                    "fits_validation": "passed",
                    "cache_publication": "not_published",
                }
            )
            with mock.patch(
                "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                return_value=context,
            ), mock.patch(
                "src.features.tce_validation_pilot_run._validated_cache",
                return_value=False,
            ):
                with self.assertRaisesRegex(ValueError, "without a valid cache"):
                    _retrieve_once_bounded(
                        "42", root / "cache", 1, provenance=provenance
                    )
        self.assertEqual(provenance[0]["cache_validation"], "failed")
        self.assertEqual(provenance[0]["cache_publication"], "not_published")
        self.assertEqual(provenance[0]["fits_validation"], "passed")
        self.assertEqual(provenance[0]["retrieval_status"], "failure")

    def test_worker_payload_distinguishes_fits_and_cache_publication(self) -> None:
        import src.features.tce_validation_pilot_run as runner

        result = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache_dir = root / "cache"
            download_dir = root / "download"
            cache_dir.mkdir()
            download_dir.mkdir()

            def fake_retrieve(
                kepid: str, target_cache_dir: Path, target_download_dir: Path
            ) -> RetrievalResult:
                (target_download_dir / "kic_42.fits").write_bytes(b"fits")
                save_cached_lightcurve(
                    result, target_cache_dir / f"kic_{kepid}.npz"
                )
                return result

            with mock.patch.object(
                runner, "retrieve_lightcurve", side_effect=fake_retrieve
            ):
                payload = _retrieve_worker_payload(
                    "42", cache_dir, download_dir
                )
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["fits_validation"], "passed")
            self.assertEqual(payload["cache_publication"], "published")
            self.assertFalse(payload["cache_preexisting"])

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache_dir = root / "cache"
            download_dir = root / "download"
            cache_dir.mkdir()
            download_dir.mkdir()
            with mock.patch.object(
                runner,
                "retrieve_lightcurve",
                side_effect=RuntimeError("Invalid FITS download"),
            ):
                payload = _retrieve_worker_payload(
                    "42", cache_dir, download_dir
                )
            self.assertFalse(payload["ok"])
            self.assertIn("Invalid FITS download", payload["error"])
            self.assertEqual(payload["cache_publication"], "not_published")

    def test_failed_retrieval_records_attempted_scope(self) -> None:
        canary = _load_canary_module()
        row = {"sample_id": "q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1"}
        scope = canary._derive_scope(
            {"valid": False},
            None,
            row,
            [{"attempt": 1, "status": "failure"}],
        )
        self.assertEqual(scope["attempted_kics"], ["1724961"])
        self.assertEqual(scope["attempted_tces"], [row["sample_id"]])
        self.assertEqual(scope["failed_kics"], ["1724961"])
        self.assertEqual(scope["failed_tces"], [row["sample_id"]])
        self.assertEqual(scope["processed_kics"], ["1724961"])
        self.assertEqual(scope["processed_tces"], [row["sample_id"]])
        self.assertEqual(scope["completed_kics"], [])

    def test_source_hash_changes_when_module_changes(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            module_file = Path(directory) / "runner.py"
            module_file.write_text("VERSION = 1\n", encoding="utf-8")
            with mock.patch.object(
                canary.runner_module, "__file__", str(module_file)
            ):
                first = canary._source_inputs(Path(directory))[
                    "tce_validation_pilot_run"
                ]["sha256"]
                module_file.write_text("VERSION = 2\n", encoding="utf-8")
                second = canary._source_inputs(Path(directory))[
                    "tce_validation_pilot_run"
                ]["sha256"]
        self.assertNotEqual(first, second)


        self.assertEqual(
            active_recovery_processes(
                process_lines=[
                    {"pid": 11, "name": "svchost.exe", "command_line": None}
                ]
            ),
            [],
        )
        with self.assertRaisesRegex(RuntimeError, "omitted a command line"):
            active_recovery_processes(
                process_lines=[
                    {"pid": 12, "name": "python.exe", "command_line": None}
                ]
            )
        with self.assertRaisesRegex(RuntimeError, "omitted a command line"):
            active_recovery_processes(
                process_lines=[{"pid": 13, "name": "", "command_line": None}]
            )

    def test_recovery_lock_is_exclusive(self) -> None:
        from src.features.atomic_io import recovery_lock

        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / ".recovery.lock"
            with recovery_lock(lock_path):
                with self.assertRaisesRegex(RuntimeError, "holds the lock"):
                    with recovery_lock(lock_path):
                        pass
            self.assertTrue(lock_path.exists())

    def test_concurrent_exclusive_publication_allows_only_one_winner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            destination = root / "published.npz"

            def publish(index: int) -> bool:
                temporary = root / f"temporary-{index}.npz"
                temporary.write_bytes(f"payload-{index}".encode("utf-8"))
                try:
                    exclusive_publish(temporary, destination)
                except FileExistsError:
                    return False
                return True

            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(publish, range(8)))
            self.assertEqual(results.count(True), 1)
            winner = results.index(True)
            self.assertEqual(
                destination.read_bytes(), f"payload-{winner}".encode("utf-8")
            )

    def test_concurrent_array_publication_allows_only_one_winner(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.npz"

            def write(_: int) -> str:
                try:
                    _write_array_atomically(path, array_payload("sample"))
                except (FileExistsError, ValueError):
                    return "rejected"
                return "published"

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(write, range(4)))
            self.assertEqual(results.count("published"), 1)
            self.assertTrue(_validated_output(path, "sample"))

    def test_report_write_failure_never_leaves_a_pass_json(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_json = root / "canary.json"
            report_md = root / "canary.md"
            real_write = canary.write_text_atomically

            def fail_json(path: Path, text: str, **kwargs: object) -> None:
                if path == report_json:
                    raise OSError("disk full")
                real_write(path, text, **kwargs)

            report = {
                "decision": "PASS",
                "published": True,
                "target_kic": "1724961",
                "other_kics_processed": False,
                "remaining_71_tces_started": False,
                "audit": {},
            }
            with mock.patch.object(
                canary, "write_text_atomically", side_effect=fail_json
            ):
                with self.assertRaises(OSError):
                    canary._publish_reports(report_json, report_md, report)
            self.assertFalse(report_json.exists())
            self.assertTrue(report_md.exists())
            markdown = report_md.read_text(encoding="utf-8")
            self.assertNotIn("**PASS**", markdown)
            self.assertIn("INVALID", markdown)

    def test_failure_at_each_publication_stage_never_commits_pass(self) -> None:
        canary = _load_canary_module()
        real_write = canary.write_text_atomically
        # 1 provisional Markdown, 2 provisional JSON, 3 authoritative JSON,
        # 4 commit marker, 5 final Markdown, 6 publication status sidecar.
        for fail_at in range(1, 7):
            with self.subTest(stage=fail_at), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                report_json = root / "canary.json"
                report_md = root / "canary.md"
                calls = {"count": 0}

                def injected(path: Path, text: str, **kwargs: object) -> None:
                    calls["count"] += 1
                    if calls["count"] == fail_at:
                        raise OSError(f"injected failure at stage {fail_at}")
                    real_write(path, text, **kwargs)

                report = {
                    "decision": "PASS",
                    "published": True,
                    "target_kic": "1724961",
                    "other_kics_processed": False,
                    "remaining_71_tces_started": False,
                    "audit": {},
                }
                with mock.patch.object(
                    canary, "write_text_atomically", side_effect=injected
                ):
                    try:
                        canary._publish_reports(report_json, report_md, report)
                    except OSError:
                        pass
                committed = False
                persisted = None
                if report_json.exists():
                    persisted = json.loads(report_json.read_text(encoding="utf-8"))
                    committed = canary._publication_is_committed(
                        report_json, persisted
                    )
                if fail_at <= 4:
                    self.assertFalse(committed)
                    if persisted is not None:
                        self.assertNotEqual(persisted.get("decision"), "PASS")
                    if report_md.exists():
                        self.assertNotIn(
                            "**PASS**", report_md.read_text(encoding="utf-8")
                        )
                else:
                    self.assertTrue(committed)
                if report_md.exists():
                    markdown = report_md.read_text(encoding="utf-8")
                    if fail_at <= 5:
                        self.assertNotIn("**PASS**", markdown)
                    else:
                        self.assertIn("**PASS**", markdown)

    def test_verification_failure_never_commits_pass(self) -> None:
        canary = _load_canary_module()
        for target in ("_verify_pending_publication", "_verify_authoritative_json"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                report_json = root / "canary.json"
                report_md = root / "canary.md"
                report = {
                    "decision": "PASS",
                    "published": True,
                    "target_kic": "1724961",
                    "other_kics_processed": False,
                    "remaining_71_tces_started": False,
                    "audit": {},
                }
                with mock.patch.object(
                    canary,
                    target,
                    side_effect=RuntimeError("verification failed"),
                ):
                    with self.assertRaises(RuntimeError):
                        canary._publish_reports(report_json, report_md, report)
                self.assertFalse(canary._commit_path(report_json).exists())
                persisted = json.loads(report_json.read_text(encoding="utf-8"))
                self.assertNotEqual(persisted.get("decision"), "PASS")
                self.assertFalse(
                    canary._publication_is_committed(report_json, persisted)
                )
                self.assertNotIn(
                    "**PASS**", report_md.read_text(encoding="utf-8")
                )

    def test_double_report_write_failure_never_leaves_pass_markdown(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_json = root / "canary.json"
            report_md = root / "canary.md"
            real_write = canary.write_text_atomically
            state = {"authoritative_attempted": False}

            def fail_after_provisional(path: Path, text: str, **kwargs: object) -> None:
                if path == report_json and '"decision": "PASS"' in text:
                    state["authoritative_attempted"] = True
                    raise OSError("disk full during commit")
                if state["authoritative_attempted"] and path in {report_json, report_md}:
                    # Every demotion/invalidation write also fails.
                    raise OSError("disk full during invalidation")
                real_write(path, text, **kwargs)

            report = {
                "decision": "PASS",
                "published": True,
                "target_kic": "1724961",
                "other_kics_processed": False,
                "remaining_71_tces_started": False,
                "audit": {},
            }
            with mock.patch.object(
                canary, "write_text_atomically", side_effect=fail_after_provisional
            ):
                with self.assertRaises(OSError):
                    canary._publish_reports(report_json, report_md, report)
            self.assertTrue(state["authoritative_attempted"])
            self.assertFalse(canary._commit_path(report_json).exists())
            if report_md.exists():
                markdown = report_md.read_text(encoding="utf-8")
                self.assertNotIn("**PASS**", markdown)
                self.assertIn("PENDING", markdown)
            if report_json.exists():
                persisted = json.loads(report_json.read_text(encoding="utf-8"))
                self.assertNotEqual(persisted.get("decision"), "PASS")
                self.assertFalse(persisted.get("report_complete"))

    def test_preexisting_pass_json_cannot_validate_without_commit_marker(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_json = root / "canary.json"
            report_json.write_text(
                json.dumps(
                    {
                        "decision": "PASS",
                        "report_complete": True,
                        "publication": {"state": "committed"},
                    }
                ),
                encoding="utf-8",
            )
            persisted = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertFalse(canary._publication_is_committed(report_json, persisted))

    def test_commit_invalidation_failure_cannot_leave_stale_pass_valid(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_json = root / "canary.json"
            report_md = root / "canary.md"
            canary._publish_reports(
                report_json,
                report_md,
                {
                    "decision": "PASS",
                    "published": True,
                    "target_kic": "1724961",
                    "other_kics_processed": False,
                    "remaining_71_tces_started": False,
                    "audit": {},
                },
            )
            marker_bytes = canary._commit_path(report_json).read_bytes()
            with mock.patch.object(
                canary,
                "_invalidate_existing_publication",
                side_effect=PermissionError("marker is locked"),
            ):
                with self.assertRaises(PermissionError):
                    canary._publish_reports(
                        report_json,
                        report_md,
                        {
                            "decision": "PASS",
                            "published": True,
                            "target_kic": "1724961",
                            "other_kics_processed": False,
                            "remaining_71_tces_started": False,
                            "audit": {},
                        },
                    )
            persisted = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertNotEqual(persisted.get("decision"), "PASS")
            self.assertFalse(
                canary._publication_is_committed(report_json, persisted)
            )
            self.assertNotIn(
                "**PASS**", report_md.read_text(encoding="utf-8")
            )
            # The surviving marker's recorded digest no longer matches the JSON.
            self.assertEqual(
                canary._commit_path(report_json).read_bytes(), marker_bytes
            )

    def test_archive_failure_invalidates_stale_pass_report(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reports = root / "reports"
            reports.mkdir()
            report_json = reports / "canary.json"
            report_md = reports / "canary.md"
            canary._publish_reports(
                report_json,
                report_md,
                {
                    "decision": "PASS",
                    "published": True,
                    "target_kic": "1724961",
                    "other_kics_processed": False,
                    "remaining_71_tces_started": False,
                    "audit": {},
                },
            )
            self.assertTrue(
                canary._publication_is_committed(
                    report_json, json.loads(report_json.read_text(encoding="utf-8"))
                )
            )
            self.assertIn("**PASS**", report_md.read_text(encoding="utf-8"))
            with mock.patch.object(
                canary,
                "_archive_existing_reports",
                side_effect=OSError("archive is read-only"),
            ):
                result = canary.run_canary(
                    root,
                    report_json=Path("reports/canary.json"),
                    report_md=Path("reports/canary.md"),
                )
            self.assertEqual(result["decision"], "FAIL")
            self.assertFalse(canary._commit_path(report_json).exists())
            persisted = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertNotEqual(persisted.get("decision"), "PASS")
            self.assertFalse(canary._publication_is_committed(report_json, persisted))
            self.assertNotIn("**PASS**", report_md.read_text(encoding="utf-8"))

    def test_commit_marker_is_required_and_matches_json(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_json = root / "canary.json"
            report_md = root / "canary.md"
            report = {
                "decision": "PASS",
                "published": True,
                "target_kic": "1724961",
                "other_kics_processed": False,
                "remaining_71_tces_started": False,
                "audit": {},
            }
            canary._publish_reports(report_json, report_md, report)
            persisted = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertTrue(canary._publication_is_committed(report_json, persisted))
            self.assertIn("**PASS**", report_md.read_text(encoding="utf-8"))
            canary._commit_path(report_json).unlink()
            self.assertFalse(canary._publication_is_committed(report_json, persisted))

    def test_successful_report_publication_records_actual_statuses(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report_json = root / "canary.json"
            report_md = root / "canary.md"
            report = {
                "decision": "PASS",
                "published": True,
                "target_kic": "1724961",
                "other_kics_processed": False,
                "remaining_71_tces_started": False,
                "audit": {},
            }
            result = canary._publish_reports(report_json, report_md, report)
            self.assertTrue(result["report_complete"])
            self.assertEqual(result["publication"]["state"], "committed")
            self.assertEqual(
                result["publication"]["artifacts"]["json_authoritative"], "published"
            )
            self.assertEqual(
                result["publication"]["artifacts"]["commit_marker"], "published"
            )
            self.assertEqual(
                result["publication"]["artifacts"]["markdown_final"], "published"
            )
            persisted = json.loads(report_json.read_text(encoding="utf-8"))
            self.assertTrue(persisted["report_complete"])
            self.assertEqual(persisted["publication"]["state"], "committed")
            self.assertEqual(
                persisted["publication"]["artifacts"]["json_authoritative"],
                "published",
            )
            # The sealed JSON necessarily records the commit marker as pending,
            # because the marker is created from the JSON's final hash.
            self.assertEqual(
                persisted["publication"]["artifacts"]["commit_marker"], "pending"
            )
            self.assertTrue(
                canary._publication_is_committed(report_json, persisted)
            )
            sidecar = json.loads(
                report_md.with_name(report_md.name + ".status.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(sidecar["artifacts"]["json_authoritative"], "published")
            self.assertEqual(sidecar["artifacts"]["commit_marker"], "published")
            self.assertEqual(sidecar["artifacts"]["markdown_final"], "published")
            self.assertEqual(sidecar["json_sha256"], canary.sha256_file(report_json))
            self.assertIn("**PASS**", report_md.read_text(encoding="utf-8"))

    def test_array_publication_failure_cannot_pass(self) -> None:
        canary = _load_canary_module()
        row = {
            "kepid": "1724961",
            "sample_id": "q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1",
            "split": "train",
            "original_label": "NTP",
            "binary_label": 0,
            "tce_period": 10.0,
            "tce_time0bk": 1.0,
            "tce_duration": 2.0,
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "baseline.json").write_text("{}", encoding="utf-8")
            planned_row = dict(row)
            planned_row["expected_output_path"] = _output_path(
                Path("arrays"), row
            ).as_posix()
            planned_row["cache_path"] = "data/raw/lightcurves/kic_1724961.npz"
            (root / "plan.json").write_text(
                json.dumps({"all_missing_tces": [planned_row]}), encoding="utf-8"
            )
            (root / "manifest.jsonl").write_text("", encoding="utf-8")
            captured: dict[str, object] = {}

            def publish(report_json: Path, report_md: Path, report: dict) -> dict:
                captured["report"] = report
                return report

            global_view = SimpleNamespace(
                phase=np.linspace(0.0, 1.0, 2001),
                flux=np.ones(2001),
                counts=np.ones(2001, dtype=int),
            )
            local_view = SimpleNamespace(
                phase=np.linspace(-0.5, 0.5, 201),
                flux=np.ones(201),
                counts=np.ones(201, dtype=int),
            )
            integrity = {"all_checks_pass": True, "canary_cache": {"present": False}}
            with mock.patch.object(canary, "read_manifest", return_value=[row]), \
                    mock.patch.object(canary, "validate_baseline", return_value={}), \
                    mock.patch.object(
                        canary, "verify_canary_integrity", return_value=integrity
                    ), mock.patch.object(
                        canary, "active_recovery_processes", return_value=[]
                    ), mock.patch.object(
                        canary,
                        "_retrieve_with_retries",
                        return_value=(
                            RetrievalResult(
                                "1724961",
                                np.asarray([1.0, 2.0]),
                                np.asarray([1.0, 1.0]),
                                (1,),
                                "mast",
                            ),
                            "download_success",
                            1,
                        ),
                    ), mock.patch.object(
                        canary,
                        "preprocess_lightcurve",
                        return_value=SimpleNamespace(
                            time_bkjd=np.asarray([1.0, 2.0]),
                            flux=np.asarray([1.0, 1.0]),
                        ),
                    ), mock.patch.object(
                        canary,
                        "make_phase_views",
                        return_value=(global_view, local_view),
                    ), mock.patch.object(
                        canary,
                        "_write_array_atomically",
                        side_effect=OSError("disk full during array publication"),
                    ), mock.patch.object(
                        canary, "_publish_reports", side_effect=publish
                    ):
                canary._run_canary_locked(
                    root,
                    baseline_path=Path("baseline.json"),
                    plan_path=Path("plan.json"),
                    manifest_path=Path("manifest.jsonl"),
                    cache_dir=Path("data/raw/lightcurves"),
                    array_root=Path("arrays"),
                    report_json=Path("reports/canary.json"),
                    report_md=Path("reports/canary.md"),
                    retries=1,
                    retry_delay_seconds=0,
                    timeout_seconds=1,
                    audit={},
                    lock_result={},
                    gate_results=[],
                )
            report = captured["report"]
            self.assertEqual(report["decision"], "FAIL")
            self.assertFalse(report["published"])
            self.assertEqual(report["array_publication"]["status"], "failed")
            self.assertEqual(report["audit"]["array_publication"]["status"], "failed")
            self.assertEqual(report["execution_state"]["published_kics"], [])
            self.assertEqual(report["execution_state"]["published_tces"], [])
            self.assertEqual(
                report["execution_state"]["completed_kics"], ["1724961"]
            )

    def test_setup_failure_serializes_a_fail_report(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = canary._run_canary(
                root,
                baseline_path=Path("missing-baseline.json"),
                plan_path=Path("missing-plan.json"),
                manifest_path=Path("missing-manifest.jsonl"),
                cache_dir=Path("cache"),
                array_root=Path("arrays"),
                report_json=Path("reports/canary.json"),
                report_md=Path("reports/canary.md"),
                lock_path=Path("reports/.recovery.lock"),
            )
            self.assertEqual(report["decision"], "FAIL")
            self.assertTrue(report["report_complete"])
            self.assertIn("failure", report)
            persisted = json.loads(
                (root / "reports" / "canary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(persisted["decision"], "FAIL")
            self.assertTrue(persisted["report_complete"])

    def test_run_canary_archives_prior_evidence_and_delegates(self) -> None:
        canary = _load_canary_module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reports = root / "reports"
            reports.mkdir()
            report_json = reports / "canary.json"
            report_md = reports / "canary.md"
            report_json.write_text('{"old": true}', encoding="utf-8")
            report_md.write_text("old report", encoding="utf-8")
            with mock.patch.object(
                canary,
                "_run_canary",
                return_value={"decision": "PASS", "report_complete": True},
            ) as run:
                result = canary.run_canary(
                    root,
                    report_json=Path("reports/canary.json"),
                    report_md=Path("reports/canary.md"),
                )
            self.assertEqual(result["decision"], "PASS")
            self.assertTrue(run.called)
            archived = sorted((reports / "archive").iterdir())
            self.assertEqual(len(archived), 2)
            self.assertFalse(report_json.exists())
            self.assertFalse(report_md.exists())

    def test_relative_non_dot_root_path_comparison(self) -> None:
        canary = _load_canary_module()
        relative_root = Path("relative-root-fixture")
        array_root = Path("data/processed/lightcurves_tce/validation_pilot")
        planned_row = {
            "expected_output_path": (
                "data/processed/lightcurves_tce/validation_pilot/train/"
                "q1_q17_dr24_tce__q1_q17_dr24_tce__1724961__1.npz"
            ),
            "cache_path": "data/raw/lightcurves/kic_1724961.npz",
        }
        row = {
            "split": "train",
            "sample_id": "q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1",
        }
        expected_array, expected_cache, manifest_expected = canary._expected_paths(
            relative_root, array_root, planned_row, row
        )
        self.assertEqual(
            expected_array, relative_root / planned_row["expected_output_path"]
        )
        self.assertTrue(canary._paths_equal(expected_array, manifest_expected))
        self.assertEqual(
            expected_cache, relative_root / planned_row["cache_path"]
        )

        absolute_plan = dict(planned_row)
        absolute_plan["expected_output_path"] = str(
            (Path.cwd() / expected_array).resolve()
        )
        absolute_array, _, absolute_manifest = canary._expected_paths(
            relative_root, array_root, absolute_plan, row
        )
        self.assertTrue(absolute_array.is_absolute())
        self.assertTrue(canary._paths_equal(absolute_array, absolute_manifest))

    def test_provenance_states_distinguish_success_failure_skip_and_unknown(self) -> None:
        self.assertEqual(_astropy_status_for_error(None), "not_applicable")
        self.assertEqual(
            _astropy_status_for_error(ValueError("Invalid FITS download")), "failed"
        )
        self.assertEqual(
            _astropy_status_for_error(TimeoutError("timed out")), "not_completed"
        )

        valid = RetrievalResult(
            "42", np.asarray([1.0, 2.0]), np.asarray([1.0, 1.0]), (1,), "mast"
        )

        class FakeQueue:
            def __init__(self, payload: object) -> None:
                self.payload = payload

            def close(self) -> None:
                pass

            def join_thread(self) -> None:
                pass

            def empty(self) -> bool:
                return False

            def get(self) -> object:
                return self.payload

        class FakeProcess:
            def __init__(self, args: tuple[object, ...]) -> None:
                self.args = args

            def start(self) -> None:
                Path(self.args[2]).mkdir(parents=True, exist_ok=True)

            def join(self, _: float | None = None) -> None:
                pass

            def is_alive(self) -> bool:
                return False

            def terminate(self) -> None:
                pass

        class FakeContext:
            def __init__(self, payload: object) -> None:
                self.payload = payload

            def Queue(self) -> FakeQueue:
                return FakeQueue(self.payload)

            def Process(self, *, args: tuple[object, ...], **_: object) -> FakeProcess:
                return FakeProcess(args)

        def run_attempt(payload: object, provenance: list[dict[str, object]]):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "cache").mkdir()
                with mock.patch(
                    "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                    return_value=FakeContext(payload),
                ), mock.patch(
                    "src.features.tce_validation_pilot_run._validated_cache",
                    return_value=True,
                ), mock.patch(
                    "src.features.tce_validation_pilot_run.load_cached_lightcurve",
                    return_value=valid,
                ):
                    return _retrieve_once_bounded(
                        "42", root / "cache", 1, provenance=provenance
                    )

        provenance: list[dict[str, object]] = []
        run_attempt({"ok": True, "kepid": "42", "source": "cache"}, provenance)
        self.assertEqual(provenance[-1]["astropy_validation"], "skipped_cache_reuse")
        self.assertEqual(provenance[-1]["status"], "success")

        provenance = []
        run_attempt({"ok": True, "kepid": "42", "source": "mast"}, provenance)
        self.assertEqual(provenance[-1]["astropy_validation"], "passed")
        self.assertEqual(provenance[-1]["status"], "success")

        provenance = []
        with self.assertRaisesRegex(RuntimeError, "Invalid FITS download"):
            run_attempt(
                {"ok": False, "error": "Invalid FITS download"}, provenance
            )
        self.assertEqual(provenance[-1]["astropy_validation"], "failed")
        self.assertEqual(provenance[-1]["status"], "failure")

    def test_cache_validation_failure_preserves_fits_success(self) -> None:
        provenance: list[dict[str, object]] = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "cache").mkdir()
            with mock.patch(
                "src.features.tce_validation_pilot_run.multiprocessing.get_context",
                return_value=_FakeContext(
                    {
                        "ok": True,
                        "kepid": "42",
                        "source": "mast",
                        "fits_validation": "passed",
                    }
                ),
            ), mock.patch(
                "src.features.tce_validation_pilot_run._validated_cache",
                return_value=False,
            ):
                with self.assertRaisesRegex(ValueError, "without a valid cache"):
                    _retrieve_once_bounded(
                        "42", root / "cache", 1, provenance=provenance
                    )
        self.assertEqual(provenance[0]["fits_validation"], "passed")
        self.assertEqual(provenance[0]["astropy_validation"], "passed")
        self.assertEqual(provenance[0]["cache_validation"], "failed")
        self.assertEqual(provenance[0]["status"], "failure")

    def test_derived_scope_uses_actual_artifacts(self) -> None:
        canary = _load_canary_module()
        row = {"sample_id": "q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1"}
        scope = canary._derive_scope(
            {
                "valid": True,
                "kepid": "1724961",
                "sample_id": row["sample_id"],
            },
            "download_success",
            row,
        )
        self.assertEqual(scope["processed_kics"], ["1724961"])
        self.assertEqual(scope["processed_tces"], [row["sample_id"]])
        self.assertEqual(scope["published_tces"], [row["sample_id"]])
        self.assertFalse(scope["other_kics_processed_flag"])
        self.assertFalse(scope["remaining_71_tces_started_flag"])

        unexpected = canary._derive_scope(
            {"valid": True, "kepid": "999", "sample_id": "unexpected"},
            None,
            row,
        )
        self.assertTrue(unexpected["other_kics_processed_flag"])
        self.assertTrue(unexpected["remaining_71_tces_started_flag"])

    def test_run_canary_end_to_end_cache_hit_with_mocks(self) -> None:
        canary = _load_canary_module()
        import src.features.tce_validation_pilot_step6c as step6c

        row = {
            "kepid": "1724961",
            "sample_id": "q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1",
            "split": "train",
            "original_label": "NTP",
            "binary_label": 0,
            "tce_period": 10.0,
            "tce_time0bk": 1.0,
            "tce_duration": 2.0,
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            arrays = root / "arrays"
            caches = root / "data" / "raw" / "lightcurves"
            (arrays / "train").mkdir(parents=True)
            caches.mkdir(parents=True)
            original = arrays / "train" / "original.npz"
            _write_array_atomically(original, array_payload("original"))
            baseline_cache = caches / "kic_1.npz"
            save_cached_lightcurve(
                RetrievalResult(
                    "1",
                    np.asarray([1.0, 2.0]),
                    np.asarray([1.0, 1.0]),
                    (1,),
                    "mast",
                ),
                baseline_cache,
            )
            target_cache = caches / "kic_1724961.npz"
            save_cached_lightcurve(
                RetrievalResult(
                    "1724961",
                    np.asarray([1.0, 2.0]),
                    np.asarray([1.0, 1.0]),
                    (1,),
                    "mast",
                ),
                target_cache,
            )
            target_cache_bytes = target_cache.read_bytes()
            backup = caches / "kic_2.npz.invalid"
            backup.write_bytes(b"backup")
            baseline = {
                "arrays": [_record(original, root)],
                "caches": [_record(baseline_cache, root)],
                "invalid_backups": [_record(backup, root, "invalid")],
            }
            (root / "baseline.json").write_text(
                json.dumps(baseline), encoding="utf-8"
            )
            planned_row = dict(row)
            planned_row["expected_output_path"] = _output_path(
                Path("arrays"), row
            ).as_posix()
            planned_row["cache_path"] = (
                "data/raw/lightcurves/kic_1724961.npz"
            )
            (root / "plan.json").write_text(
                json.dumps({"all_missing_tces": [planned_row]}), encoding="utf-8"
            )
            (root / "manifest.jsonl").write_text("", encoding="utf-8")

            real_validate = step6c.validate_baseline
            real_verify = step6c.verify_canary_integrity

            def validate(root_path, baseline_data):
                return real_validate(
                    root_path,
                    baseline_data,
                    expected_array_count=1,
                    expected_cache_count=1,
                )

            def verify(root_path, baseline_data, array_root, cache_dir, **kwargs):
                return real_verify(
                    root_path,
                    baseline_data,
                    array_root,
                    cache_dir,
                    expected_array_count=1,
                    expected_cache_count=1,
                    **kwargs,
                )

            global_view = SimpleNamespace(
                phase=np.linspace(0.0, 1.0, 2001),
                flux=np.ones(2001),
                counts=np.ones(2001, dtype=int),
            )
            local_view = SimpleNamespace(
                phase=np.linspace(-0.5, 0.5, 201),
                flux=np.ones(201),
                counts=np.ones(201, dtype=int),
            )
            with mock.patch.object(canary, "read_manifest", return_value=[row]), \
                    mock.patch.object(
                        canary, "active_recovery_processes", return_value=[]
                    ), mock.patch.object(
                        canary,
                        "_retrieve_with_retries",
                        return_value=(
                            RetrievalResult(
                                "1724961",
                                np.asarray([1.0, 2.0]),
                                np.asarray([1.0, 1.0]),
                                (1,),
                                "cache",
                            ),
                            "cache_hit",
                            0,
                        ),
                    ), mock.patch.object(
                        canary,
                        "preprocess_lightcurve",
                        return_value=SimpleNamespace(
                            time_bkjd=np.asarray([1.0, 2.0]),
                            flux=np.asarray([1.0, 1.0]),
                        ),
                    ), mock.patch.object(
                        canary,
                        "make_phase_views",
                        return_value=(global_view, local_view),
                    ), mock.patch.object(
                        canary, "validate_baseline", side_effect=validate
                    ), mock.patch.object(
                        canary, "verify_canary_integrity", side_effect=verify
                    ):
                result = canary.run_canary(
                    root,
                    baseline_path=Path("baseline.json"),
                    plan_path=Path("plan.json"),
                    manifest_path=Path("manifest.jsonl"),
                    cache_dir=Path("data/raw/lightcurves"),
                    array_root=Path("arrays"),
                    report_json=Path("reports/canary.json"),
                    report_md=Path("reports/canary.md"),
                    lock_path=Path("reports/.recovery.lock"),
                    retries=1,
                    retry_delay_seconds=0,
                    timeout_seconds=1,
                )

            self.assertEqual(result["decision"], "PASS")
            self.assertTrue(result["report_complete"])
            self.assertTrue(result["published"])
            self.assertTrue(result["cache_valid"])
            self.assertEqual(
                result["audit"]["scope"]["processed_kics"], ["1724961"]
            )
            self.assertEqual(
                result["audit"]["scope"]["processed_tces"], [row["sample_id"]]
            )
            self.assertTrue(
                (root / planned_row["expected_output_path"]).is_file()
            )
            self.assertEqual(target_cache.read_bytes(), target_cache_bytes)
            persisted = json.loads(
                (root / "reports" / "canary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(persisted["decision"], "PASS")
            self.assertTrue(persisted["report_complete"])
            self.assertTrue(persisted["post_integrity"]["all_checks_pass"])


if __name__ == "__main__":
    unittest.main()
