"""Tests for on-demand light-curve fetching (dashboard Explore page)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.data.lightcurve_loader import RetrievalResult, save_cached_lightcurve
from src.features.lc_fetch import fetch_star_views, merge_index_rows


def _write_cache(cache_dir: Path, kepid: str = "999") -> None:
    time = np.linspace(0.0, 20.0, 2001)
    flux = np.ones_like(time)
    phase = ((time - 10.0 + 2.5) % 5.0) - 2.5
    flux[np.abs(phase) < 0.04] = 0.98
    save_cached_lightcurve(
        RetrievalResult(kepid, time, flux, (1,), "synthetic"),
        cache_dir / f"kic_{kepid}.npz",
    )


def _write_manifest(path: Path, kepid: str = "999") -> None:
    rows = [
        {
            "kepid": kepid,
            "sample_id": f"src:{kepid}:{n}",
            "split": "test",
            "binary_label": 1,
            "is_valid_tce": True,
            "tce_period": 5.0,
            "tce_time0bk": 10.0,
            "tce_duration": 2.0,
            "tce_depth": 2000.0,
            "tce_plnt_num": str(n),
        }
        for n in (1, 2)
    ]
    path.write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8"
    )


class TestFetchStarViews:
    def test_builds_views_and_updates_index(self, tmp_path: Path) -> None:
        _write_cache(tmp_path / "cache")
        _write_manifest(tmp_path / "manifest.jsonl")
        summary = fetch_star_views(
            "999",
            manifest_path=tmp_path / "manifest.jsonl",
            cache_dir=tmp_path / "cache",
            output_dir=tmp_path / "views",
            index_path=tmp_path / "index.jsonl",
        )
        assert summary["downloaded"] is False  # served from cache
        assert summary["views_built"] == 2
        assert summary["failures"] == []
        rows = [json.loads(line) for line in (tmp_path / "index.jsonl").open(encoding="utf-8")]
        assert {row["sample_id"] for row in rows} == {"src:999:1", "src:999:2"}
        assert (tmp_path / "views" / "test" / "src__999__1.npz").is_file()

    def test_resumable_second_call_builds_nothing(self, tmp_path: Path) -> None:
        _write_cache(tmp_path / "cache")
        _write_manifest(tmp_path / "manifest.jsonl")
        kwargs = dict(
            manifest_path=tmp_path / "manifest.jsonl",
            cache_dir=tmp_path / "cache",
            output_dir=tmp_path / "views",
            index_path=tmp_path / "index.jsonl",
        )
        fetch_star_views("999", **kwargs)
        again = fetch_star_views("999", **kwargs)
        assert again["views_built"] == 0
        rows = [json.loads(line) for line in (tmp_path / "index.jsonl").open(encoding="utf-8")]
        assert len(rows) == 2

    def test_unknown_kepid_raises(self, tmp_path: Path) -> None:
        _write_manifest(tmp_path / "manifest.jsonl", kepid="123")
        with pytest.raises(ValueError, match="No valid TCE"):
            fetch_star_views(
                "999",
                manifest_path=tmp_path / "manifest.jsonl",
                cache_dir=tmp_path / "cache",
                output_dir=tmp_path / "views",
                index_path=tmp_path / "index.jsonl",
            )

    def test_merge_index_dedupes(self, tmp_path: Path) -> None:
        index = tmp_path / "index.jsonl"
        row_a = {"sample_id": "a", "label": 1}
        row_b = {"sample_id": "b", "label": 0}
        assert merge_index_rows([row_a], index) == 1
        assert merge_index_rows([row_a, row_b], index) == 2  # a deduped, b added
        rows = [json.loads(line) for line in index.open(encoding="utf-8")]
        assert len(rows) == 2


class TestFetchEndpoint:
    @pytest.fixture()
    def client(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
        from src.serving import api as api_module
        from src.serving import dashboard

        index = tmp_path / "index.jsonl"
        index.write_text("", encoding="utf-8")
        monkeypatch.setattr(dashboard, "LC_INDEX", index)
        monkeypatch.setattr(dashboard, "_cache", {})
        monkeypatch.setattr(dashboard, "FIGURES_DIR", tmp_path / "figures")
        monkeypatch.setattr(api_module, "FIGURES_DIR", tmp_path / "figures")

        def fake_fetch(kepid, **kwargs):
            npz = tmp_path / "view.npz"
            rng = np.random.default_rng(0)
            np.savez(
                npz,
                global_flux=rng.random(2001).astype(np.float32),
                global_counts=np.ones(2001, dtype=np.int32),
                local_flux=rng.random(201).astype(np.float32),
                local_counts=np.ones(201, dtype=np.int32),
            )
            merge_index_rows(
                [{
                    "sample_id": f"src:{kepid}:1",
                    "kepid": str(kepid),
                    "split": "test",
                    "label": 1,
                    "array_path": str(npz),
                    "tce_period": 5.0,
                    "tce_duration": 2.0,
                    "tce_depth": 2000.0,
                }],
                index,
            )
            return {"kepid": kepid, "downloaded": True, "tce_count": 1, "views_built": 1, "failures": [], "samples": []}

        monkeypatch.setattr(dashboard, "fetch_star_views", fake_fetch)
        with TestClient(api_module.create_app()) as test_client:
            yield test_client

    def test_fetch_returns_plot_payload(self, client: TestClient) -> None:
        body = client.post("/explore/lightcurve/999/fetch").json()
        assert body["fetched"] is True
        assert body["downloaded_from_mast"] is True
        assert body["views"]["global"]["n_bins"] == 2001
        # now visible via the plain GET too
        body = client.get("/explore/lightcurve/999").json()
        assert body["kepid"] == "999"

    def test_fetch_unknown_kepid_maps_to_404(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        from src.serving import dashboard

        def fail(kepid, **kwargs):
            raise ValueError(f"No valid TCE for kepid {kepid} in the manifest")

        monkeypatch.setattr(dashboard, "fetch_star_views", fail)
        response = client.post("/explore/lightcurve/42/fetch")
        assert response.status_code == 404
        assert "No valid TCE" in response.json()["detail"]
