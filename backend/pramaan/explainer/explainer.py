"""Multilingual explainer (EN/HI/PA/TA) that never translates or alters citations or numbers."""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from pramaan.agents.debate import DebateTranscript
from pramaan.agents.specialists import RedFlagItem
from pramaan.llm.provider import CachedLLMClient, LLMRequest
from pramaan.security.leak_guard import assert_text_is_anonymised, extract_span_citations

LanguageCode = Literal["en", "hi", "pa", "ta"]

_LANG_FULL_NAMES: dict[LanguageCode, str] = {
    "en": "English",
    "hi": "Hindi",
    "pa": "Punjabi",
    "ta": "Tamil",
}

_LABELS: dict[LanguageCode, dict[str, str]] = {
    "en": {
        "heading": "Evidence Summary",
        "forecast": "Probabilistic Forecast",
        "abstained": "Model Abstained",
        "base_rate": "Historical Base Rate",
        "admitted": "Verified Findings",
        "rejected": "Rejected / Unverified Claims",
        "red_flags": "Governance Red Flags",
        "mind_change": "What Would Change This Assessment",
        "disclaimer": "Educational research only. Not investment advice or a buy/sell recommendation.",
    },
    "hi": {
        "heading": "प्रमाण सारांश (Evidence Summary)",
        "forecast": "संभाव्यता पूर्वानुमान",
        "abstained": "मॉडल ने पूर्वानुमान रोका (Abstained)",
        "base_rate": "ऐतिहासिक आधार दर",
        "admitted": "सत्यापित निष्कर्ष",
        "rejected": "अस्वीकृत / असत्यापित दावे",
        "red_flags": "गवर्नेंस रेड फ्लैग",
        "mind_change": "इस आकलन को क्या बदल सकता है",
        "disclaimer": "केवल शैक्षणिक शोध। यह निवेश सलाह या खरीद/बिक्री की सिफारिश नहीं है।",
    },
    "pa": {
        "heading": "ਸਬੂਤ ਸਾਰ (Evidence Summary)",
        "forecast": "ਸੰਭਾਵਨਾ ਪੂਰਵ-ਅਨੁਮਾਨ",
        "abstained": "ਮਾਡਲ ਨੇ ਅਨੁਮਾਨ ਰੋਕਿਆ (Abstained)",
        "base_rate": "ਇਤਿਹਾਸਕ ਆਧਾਰ ਦਰ",
        "admitted": "ਪ੍ਰਮਾਣਿਤ ਨਤੀਜੇ",
        "rejected": "ਰੱਦ / ਗੈਰ-ਪ੍ਰਮਾਣਿਤ ਦਾਅਵੇ",
        "red_flags": "ਗਵਰਨੈਂਸ ਰੈੱਡ ਫਲੈਗ",
        "mind_change": "ਇਸ ਮੁਲਾਂਕਣ ਨੂੰ ਕੀ ਬਦਲ ਸਕਦਾ ਹੈ",
        "disclaimer": "ਸਿਰਫ਼ ਸਿੱਖਿਆ ਖੋਜ ਲਈ। ਇਹ ਨਿਵੇਸ਼ ਸਲਾਹ ਜਾਂ ਖਰੀਦ/ਵੇਚ ਦੀ ਸਿਫ਼ਾਰਸ਼ ਨਹੀਂ ਹੈ।",
    },
    "ta": {
        "heading": "ஆதாரச் சுருக்கம் (Evidence Summary)",
        "forecast": "நிகழ்தகவு கணிப்பு",
        "abstained": "மாதிரி கணிப்பைத் தவிர்த்தது (Abstained)",
        "base_rate": "வரலாற்று அடிப்படை விகிதம்",
        "admitted": "சரிபார்க்கப்பட்ட முடிவுகள்",
        "rejected": "நிராகரிக்கப்பட்ட / சரிபார்க்கப்படாத கூற்றுகள்",
        "red_flags": "நிறுவன ஆளுமை எச்சரிக்கைகள்",
        "mind_change": "இந்த மதிப்பீட்டை என்ன மாற்றக்கூடும்",
        "disclaimer": "கல்வி ஆராய்ச்சி மட்டும். இது முதலீட்டு ஆலோசனை அல்லது வாங்கு/விற்பனை பரிந்துரை அல்ல.",
    },
}

_NUM_TOKEN_RE = re.compile(r"-?\d+(?:\.\d+)?%?")
_ASSET_TOKEN_RE = re.compile(r"\bASSET_\d{2,4}\b")
_MARK_TOKEN_RE = re.compile(r"[■✕□]")


class ExplainedReport(BaseModel):
    """Localized explanation preserving immutable citations, numbers, and status marks."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    language: LanguageCode
    heading: str
    forecast_line: str
    admitted_lines: list[str]
    rejected_lines: list[str]
    red_flag_lines: list[str]
    mind_changer_lines: list[str]
    disclaimer: str
    preserved_span_ids: list[str]
    preserved_numbers: list[str]


def _extract_immutable_tokens(texts: list[str]) -> tuple[list[str], list[str]]:
    blob = " ".join(texts)
    spans = extract_span_citations(blob)
    nums = _NUM_TOKEN_RE.findall(blob)
    return spans, nums


def _preserves_immutable_tokens(source: str, translated: str) -> bool:
    """Return True iff every SPAN_*, number, ASSET_*, and status mark survives verbatim."""
    if not translated.strip():
        return False
    if extract_span_citations(source) != extract_span_citations(translated):
        return False
    if _NUM_TOKEN_RE.findall(source) != _NUM_TOKEN_RE.findall(translated):
        return False
    if _ASSET_TOKEN_RE.findall(source) != _ASSET_TOKEN_RE.findall(translated):
        return False
    if _MARK_TOKEN_RE.findall(source) != _MARK_TOKEN_RE.findall(translated):
        return False
    try:
        assert_text_is_anonymised(translated, context="translated_explanation")
    except Exception:
        return False
    return True


def _translate_lines_with_llm(
    lines: list[str],
    *,
    language: LanguageCode,
    llm_client: CachedLLMClient,
    model: str,
) -> list[str]:
    """Translate explanatory lines via cached LLM; fall back per-line if any token mutates."""
    if not lines or language == "en" or llm_client.provider.name == "mock":
        return lines

    target_lang = _LANG_FULL_NAMES[language]
    sys_prompt = (
        f"Translate each item in the input JSON string array into natural {target_lang}. "
        "CRITICAL RULES: Keep every [SPAN_...], ASSET_XX, status mark (■, ✕, □), "
        "currency/ratio number, and percentage EXACTLY character-for-character identical. "
        "Never add investment advice or buy/sell words. Return ONLY a JSON array of strings."
    )
    req = LLMRequest(
        model=model,
        system_prompt=sys_prompt,
        user_prompt=json.dumps(lines, ensure_ascii=False),
        response_schema_name="TranslatedLines",
        temperature=0.0,
        seed=42,
        allow_tools=False,
    )
    try:
        resp = llm_client.complete(req)
        payload = resp.text.strip()
        if payload.startswith("```"):
            payload = re.sub(
                r"^```(?:json)?\s*|\s*```$", "", payload, flags=re.IGNORECASE
            ).strip()
        parsed = json.loads(payload)
        if not isinstance(parsed, list) or len(parsed) != len(lines):
            return lines
        out: list[str] = []
        for orig, trans in zip(lines, parsed, strict=True):
            t_str = str(trans)
            out.append(t_str if _preserves_immutable_tokens(orig, t_str) else orig)
        return out
    except Exception:
        return lines


def explain_transcript(
    transcript: DebateTranscript,
    red_flags: list[RedFlagItem],
    *,
    language: LanguageCode = "en",
    llm_client: CachedLLMClient | None = None,
    llm_model: str = "evon-v3.5",
) -> ExplainedReport:
    """Render structured explanation in EN/HI/PA/TA with zero mutation of numbers or citations."""
    lbl = _LABELS[language]
    fc = transcript.forecast

    if fc.abstained or fc.probability is None:
        fc_line = (
            f"{lbl['abstained']}: {fc.abstain_reason} | "
            f"{lbl['base_rate']}: {fc.base_rate:.4f}"
        )
    else:
        fc_line = (
            f"{lbl['forecast']}: P({fc.target}) = {fc.probability:.4f} | "
            f"{lbl['base_rate']}: {fc.base_rate:.4f} ({fc.model_used}, {fc.calibration_method})"
        )

    admitted_lines = [t.statement for t in transcript.admitted_claims]
    rejected_lines = [t.statement for t in transcript.rejected_claims]
    rf_lines = [f"[{rf.severity.upper()}] {rf.detail}" for rf in red_flags]
    mind_lines = list(transcript.what_would_change_my_mind)

    if llm_client is not None and language != "en" and llm_client.provider.name != "mock":
        admitted_lines = _translate_lines_with_llm(
            admitted_lines, language=language, llm_client=llm_client, model=llm_model
        )
        mind_lines = _translate_lines_with_llm(
            mind_lines, language=language, llm_client=llm_client, model=llm_model
        )

    all_lines = [fc_line, *admitted_lines, *rejected_lines, *rf_lines, *mind_lines]
    spans, nums = _extract_immutable_tokens(all_lines)

    return ExplainedReport(
        asset_id=transcript.asset_id,
        language=language,
        heading=f"{lbl['heading']} — {transcript.asset_id}",
        forecast_line=fc_line,
        admitted_lines=admitted_lines,
        rejected_lines=rejected_lines,
        red_flag_lines=rf_lines,
        mind_changer_lines=mind_lines,
        disclaimer=lbl["disclaimer"],
        preserved_span_ids=spans,
        preserved_numbers=nums,
    )
