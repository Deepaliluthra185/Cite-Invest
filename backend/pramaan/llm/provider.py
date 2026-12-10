"""Swappable LLM provider interface with deterministic SHA-256 disk caching."""

from __future__ import annotations

import hashlib
import json
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pramaan.security.leak_guard import ANONYMISED_SYSTEM_RULE


@dataclass(frozen=True)
class LLMRequest:
    """Normalized request payload hashed for deterministic replay."""

    model: str
    system_prompt: str
    user_prompt: str
    response_schema_name: str | None = None
    temperature: float = 0.0
    seed: int = 42
    allow_tools: bool = False


@dataclass(frozen=True)
class LLMResponse:
    """Cached or freshly generated LLM response."""

    text: str
    model: str
    provider: str
    cache_hit: bool
    request_hash: str


class LLMProvider(ABC):
    """Abstract base class for swappable LLM backends."""

    name: str

    @abstractmethod
    def generate(self, request: LLMRequest) -> str:
        """Execute a completion request and return text."""


class DeterministicMockProvider(LLMProvider):
    """Deterministic offline provider for CI, tests, and zero-network reproducibility."""

    name = "mock"

    def __init__(self, canned_responses: dict[str, str] | None = None) -> None:
        self._canned = canned_responses or {}

    def generate(self, request: LLMRequest) -> str:
        for key, value in self._canned.items():
            if key in request.user_prompt:
                return value
        if request.response_schema_name == "QuarantinedExtraction":
            return json.dumps(
                {
                    "claims": [],
                    "numeric_mentions": [],
                    "detected_injection_attempts": [],
                    "sanitized_summary": "No structured claims extracted in mock mode.",
                }
            )
        return json.dumps(
            {
                "status": "ok",
                "mode": "deterministic_mock",
                "note": "No real-world entities referenced.",
            }
        )


class GeminiProvider(LLMProvider):
    """Google Gemini API provider using the google-genai SDK."""

    name = "gemini"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required for GeminiProvider.")
        from google import genai
        from google.genai import types

        self._client = genai.Client(api_key=api_key)
        self._types = types

    def generate(self, request: LLMRequest) -> str:
        config = self._types.GenerateContentConfig(
            system_instruction=request.system_prompt,
            temperature=request.temperature,
            seed=request.seed,
        )
        response = self._client.models.generate_content(
            model=request.model,
            contents=request.user_prompt,
            config=config,
        )
        return response.text or ""


class GnaniProvider(LLMProvider):
    """Gnani.ai Vachana (Evon v3.5) OpenAI-compatible provider."""

    name = "gnani"
    ENDPOINT = "https://api.vachana.ai/v1/chat/completions"

    def __init__(self, api_key: str, *, timeout: float = 20.0) -> None:
        if not api_key:
            raise ValueError("GNANI_API_KEY is required for GnaniProvider.")
        self._api_key = api_key
        self._timeout = timeout

    def generate(self, request: LLMRequest) -> str:
        model_name = request.model or "evon-v3.5"
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature,
            "seed": request.seed,
            "reasoning_effort": "none",
        }
        req = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-API-Key-ID": self._api_key,
                "User-Agent": "CiteInvest-Pramaan/0.1",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self._timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        choices = body.get("choices") or []
        if not choices:
            return ""
        msg = choices[0].get("message") or {}
        return str(msg.get("content") or "")


def build_prompt_hash(system_prompt: str, user_prompt: str) -> str:
    """Return SHA-256 digest of a system + user prompt pair."""
    payload = f"{system_prompt}\n---\n{user_prompt}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class CachedLLMClient:
    """Content-addressed disk cache + anonymisation rule injector around any LLMProvider."""

    def __init__(
        self,
        provider: LLMProvider,
        cache_dir: Path | str,
        *,
        enforce_anonymised_rule: bool = True,
    ) -> None:
        self.provider = provider
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.enforce_anonymised_rule = enforce_anonymised_rule

    def _request_hash(self, req: LLMRequest) -> str:
        canonical: dict[str, Any] = {
            "provider": self.provider.name,
            "model": req.model,
            "system_prompt": req.system_prompt,
            "user_prompt": req.user_prompt,
            "response_schema_name": req.response_schema_name,
            "temperature": req.temperature,
            "seed": req.seed,
            "allow_tools": req.allow_tools,
        }
        encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=True).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Return cached response if present; otherwise call provider and persist atomically."""
        effective_sys = request.system_prompt
        if self.enforce_anonymised_rule and ANONYMISED_SYSTEM_RULE not in effective_sys:
            effective_sys = f"{ANONYMISED_SYSTEM_RULE}\n\n{effective_sys}".strip()

        normalized = LLMRequest(
            model=request.model,
            system_prompt=effective_sys,
            user_prompt=request.user_prompt,
            response_schema_name=request.response_schema_name,
            temperature=request.temperature,
            seed=request.seed,
            allow_tools=request.allow_tools,
        )
        req_hash = self._request_hash(normalized)
        cache_file = self.cache_dir / f"{req_hash}.json"

        if cache_file.exists():
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            return LLMResponse(
                text=cached["text"],
                model=cached["model"],
                provider=cached["provider"],
                cache_hit=True,
                request_hash=req_hash,
            )

        text = self.provider.generate(normalized)
        record = {
            "request_hash": req_hash,
            "provider": self.provider.name,
            "model": normalized.model,
            "seed": normalized.seed,
            "text": text,
        }
        cache_file.write_text(json.dumps(record, indent=2, ensure_ascii=True), encoding="utf-8")
        return LLMResponse(
            text=text,
            model=normalized.model,
            provider=self.provider.name,
            cache_hit=False,
            request_hash=req_hash,
        )
