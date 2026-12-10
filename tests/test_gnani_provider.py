"""Unit tests for GnaniProvider, fence stripping, and token-locked multilingual translation."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from pramaan.agents.debate import run_multi_agent_debate
from pramaan.agents.specialists import scan_red_flags
from pramaan.config import IST, ROOT_DIR
from pramaan.data.loader import PointInTimeDataStore
from pramaan.data.schema import TrustTier
from pramaan.explainer.explainer import explain_transcript
from pramaan.facts.store import FactStore
from pramaan.forecasting.model import CalibratedStatForecaster
from pramaan.llm.provider import CachedLLMClient, GnaniProvider, LLMProvider, LLMRequest
from pramaan.security.quarantined_reader import QuarantinedReader

DATASET_DIR = ROOT_DIR / "data" / "competition_dataset"
CUTOFF = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)


def test_gnani_provider_payload_and_headers() -> None:
    fake_resp = MagicMock()
    fake_resp.read.return_value = json.dumps(
        {"choices": [{"message": {"content": '{"status":"ok"}'}}]}
    ).encode("utf-8")
    fake_ctx = MagicMock()
    fake_ctx.__enter__.return_value = fake_resp
    fake_ctx.__exit__.return_value = False

    with patch("urllib.request.urlopen", return_value=fake_ctx) as mock_open:
        prov = GnaniProvider(api_key="vach_test_dummy")
        out = prov.generate(
            LLMRequest(
                model="evon-v3.5",
                system_prompt="System rule",
                user_prompt="Hello",
            )
        )
        assert out == '{"status":"ok"}'
        req_obj = mock_open.call_args.args[0]
        assert req_obj.full_url == "https://api.vachana.ai/v1/chat/completions"
        assert req_obj.headers["X-api-key-id"] == "vach_test_dummy"
        sent = json.loads(req_obj.data.decode("utf-8"))
        assert sent["model"] == "evon-v3.5"
        assert sent["reasoning_effort"] == "none"


class _FencedJsonProvider(LLMProvider):
    name = "gnani"

    def generate(self, request: LLMRequest) -> str:
        payload = {
            "claims": [
                {
                    "claim_text": "ASSET_01 revenue was steady.",
                    "category": "financial",
                    "contains_unverified_hype": False,
                }
            ],
            "numeric_mentions": [],
            "detected_injection_attempts": [],
            "sanitized_summary": "ASSET_01 summary extracted cleanly.",
        }
        return f"```json\n{json.dumps(payload)}\n```"


def test_quarantined_reader_parses_fenced_json(tmp_path: Path) -> None:
    client = CachedLLMClient(_FencedJsonProvider(), cache_dir=tmp_path / "cache")
    reader = QuarantinedReader(client, model="evon-v3.5")
    ext = reader.read_untrusted(
        doc_id="DOC_GN_01",
        raw_text="ASSET_01 revenue was steady in FY26_Q4.",
        published_at=CUTOFF,
        trust_tier=TrustTier.COMPANY_RELEASE,
        asset_id="ASSET_01",
    )
    assert ext.quarantine_passed is True
    assert ext.claims[0].claim_text == "ASSET_01 revenue was steady."


class _MutatingTranslator(LLMProvider):
    name = "gnani"

    def __init__(self, *, corrupt_numbers: bool) -> None:
        self.corrupt_numbers = corrupt_numbers

    def generate(self, request: LLMRequest) -> str:
        items = json.loads(request.user_prompt)
        out: list[str] = []
        for s in items:
            if self.corrupt_numbers:
                out.append("अनुवाद ने संख्या बदल दी 999999")
            else:
                # Preserve exact original text tokens while framing in Hindi
                out.append(f"सत्यापित विवरण: {s}")
        return json.dumps(out, ensure_ascii=False)


def test_explainer_rejects_corrupted_translation_and_keeps_valid_tokens(tmp_path: Path) -> None:
    ds = PointInTimeDataStore(DATASET_DIR)
    fs = FactStore.ingest_from_datastore(ds, as_of=CUTOFF)
    fc = CalibratedStatForecaster(seed=42, min_train_rows=16)
    transcript = run_multi_agent_debate(ds, fs, fc, "ASSET_01", as_of=CUTOFF)
    rfs = scan_red_flags(ds, fs, "ASSET_01", as_of=CUTOFF)
    en = explain_transcript(transcript, rfs, language="en")

    bad_client = CachedLLMClient(_MutatingTranslator(corrupt_numbers=True), cache_dir=tmp_path / "c1")
    hi_fallback = explain_transcript(transcript, rfs, language="hi", llm_client=bad_client)
    assert hi_fallback.admitted_lines == en.admitted_lines
    assert hi_fallback.preserved_span_ids == en.preserved_span_ids
    assert hi_fallback.preserved_numbers == en.preserved_numbers

    good_client = CachedLLMClient(_MutatingTranslator(corrupt_numbers=False), cache_dir=tmp_path / "c2")
    hi_valid = explain_transcript(transcript, rfs, language="hi", llm_client=good_client)
    assert all(line.startswith("सत्यापित विवरण:") for line in hi_valid.admitted_lines)
    assert hi_valid.preserved_span_ids == en.preserved_span_ids
    assert hi_valid.preserved_numbers == en.preserved_numbers
    fs.close()
