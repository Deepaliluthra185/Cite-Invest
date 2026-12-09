"""Reproducibility tests for LLM caching, prompt rule injection, and run manifests."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pramaan.config import IST, ROOT_DIR
from pramaan.data.loader import PointInTimeDataStore
from pramaan.llm.provider import (
    CachedLLMClient,
    LLMProvider,
    LLMRequest,
    build_prompt_hash,
)
from pramaan.repro.manifest import RunManifest, set_global_seed
from pramaan.security.leak_guard import ANONYMISED_SYSTEM_RULE


class _CountingProvider(LLMProvider):
    name = "counting_mock"

    def __init__(self) -> None:
        self.calls = 0
        self.last_system_prompt = ""

    def generate(self, request: LLMRequest) -> str:
        self.calls += 1
        self.last_system_prompt = request.system_prompt
        return '{"ok": true}'


def test_cached_llm_client_caches_and_injects_anonymisation_rule(tmp_path: Path) -> None:
    provider = _CountingProvider()
    client = CachedLLMClient(provider, cache_dir=tmp_path / "llm_cache")
    req = LLMRequest(
        model="gemini-2.5-flash",
        system_prompt="Analyze ASSET_01.",
        user_prompt="Summarize [SPAN_ASSET_01_FY26_Q4_REV].",
        seed=42,
    )

    first = client.complete(req)
    assert first.cache_hit is False
    assert provider.calls == 1
    assert ANONYMISED_SYSTEM_RULE in provider.last_system_prompt

    second = client.complete(req)
    assert second.cache_hit is True
    assert second.request_hash == first.request_hash
    assert second.text == first.text
    assert provider.calls == 1


def test_run_manifest_captures_hashes_and_versions(tmp_path: Path) -> None:
    set_global_seed(42)
    store = PointInTimeDataStore(ROOT_DIR / "data" / "competition_dataset")
    cutoff = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)
    manifest = RunManifest.build(
        run_id="run-phase1-test",
        dataset_version=store.manifest.dataset_version,
        dataset_sha256=store.dataset_sha256,
        cutoff_iso=store.cutoff.isoformat(),
        as_of_iso=cutoff.isoformat(),
        repo_root=ROOT_DIR,
        random_seed=42,
        model_versions={"llm": "mock", "stat": "uninitialized"},
        prompt_hashes={"anon_rule": build_prompt_hash(ANONYMISED_SYSTEM_RULE, "")},
    )
    out_file = tmp_path / "manifest.json"
    manifest.save(out_file)
    assert out_file.exists()
    assert len(manifest.dataset_sha256) == 64
    assert manifest.random_seed == 42
