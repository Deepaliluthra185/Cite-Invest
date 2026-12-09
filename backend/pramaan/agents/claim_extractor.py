"""Atomic claim extraction from sanitized tips and narrative text."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.security.leak_guard import extract_span_citations
from pramaan.security.sanitizer import sanitize_untrusted_text
from pramaan.verifier.verifier import CalculationKind, ClaimInput

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+|;\s+")
_PERIOD_RE = re.compile(r"\b(FY\d{2}_Q[1-4])\b")
_ASSET_RE = re.compile(r"\b(ASSET_\d{2,4})\b")
_NUM_RE = re.compile(r"(?<![A-Za-z_])(-?\d+(?:,\d{3})*(?:\.\d+)?)(%?)\b")


def _infer_metric_and_calc(text: str) -> tuple[str | None, CalculationKind]:
    lower = text.lower()
    if "yoy" in lower or "year-on-year" in lower or "year on year" in lower:
        if "pat" in lower or "profit" in lower:
            return "pat_cr", "yoy_growth_pct"
        if "ebitda" in lower:
            return "ebitda_cr", "yoy_growth_pct"
        if "revenue" in lower or "sales" in lower:
            return "revenue_cr", "yoy_growth_pct"
    if "qoq" in lower:
        if "revenue" in lower or "sales" in lower:
            return "revenue_cr", "qoq_growth_pct"
        if "pat" in lower:
            return "pat_cr", "qoq_growth_pct"
    if "margin" in lower:
        if "ebitda" in lower:
            return "ebitda_cr", "margin_pct"
        if "pat" in lower or "net profit" in lower:
            return "pat_cr", "margin_pct"
    if "cfo" in lower and "pat" in lower:
        return "cfo_cr", "cfo_pat_ratio"
    if "debt" in lower and "equity" in lower:
        return "total_debt_cr", "debt_to_equity"
    if "p/e" in lower or "pe ratio" in lower:
        return "eps_inr", "pe_ttm"
    if "revenue" in lower or "sales" in lower:
        return "revenue_cr", "direct"
    if "ebitda" in lower:
        return "ebitda_cr", "direct"
    if "pat" in lower or "net profit" in lower:
        return "pat_cr", "direct"
    if "cfo" in lower or "operating cash" in lower:
        return "cfo_cr", "direct"
    if "eps" in lower:
        return "eps_inr", "direct"
    if "pledge" in lower or "pledged" in lower:
        return "promoter_pledged_pct", "direct"
    return None, "direct"


def _infer_polarity(text: str) -> Literal["positive", "negative", "neutral"]:
    lower = text.lower()
    if any(w in lower for w in ("zero", "no ", "fell", "dropped", "declined", "wiped out", "crash")):
        return "negative"
    if any(w in lower for w in ("grew", "jumped", "doubled", "surged", "expanded", "rose")):
        return "positive"
    return "neutral"


def extract_atomic_claims(
    raw_text: str,
    *,
    default_asset_id: str,
    data_store: PointInTimeDataStore,
    as_of: datetime | str,
    default_period: str | None = None,
) -> list[ClaimInput]:
    """Split text into atomic ClaimInput objects matched against visible spans <= as_of."""
    as_of_dt = parse_ist_datetime(as_of)
    san = sanitize_untrusted_text(raw_text)

    if default_period is None:
        fund = data_store.get_fundamentals(default_asset_id, as_of=as_of_dt)
        default_period = fund[-1].period if fund else None

    available_spans = data_store.get_spans(as_of=as_of_dt, asset_id=default_asset_id)
    claims: list[ClaimInput] = []

    for idx, chunk in enumerate(_SENTENCE_SPLIT_RE.split(san.sanitized_text), start=1):
        sent = chunk.strip()
        if len(sent) < 10 or sent in ("[NEUTRALISED_DIRECTIVE]", "[STRIPPED_UNTRUSTED_BLOCK]"):
            continue

        asset_match = _ASSET_RE.search(sent)
        asset_id = asset_match.group(1) if asset_match else default_asset_id

        period_match = _PERIOD_RE.search(sent)
        period = period_match.group(1) if period_match else default_period

        metric, calc_kind = _infer_metric_and_calc(sent)
        nums = [float(n.replace(",", "")) for n, _ in _NUM_RE.findall(sent)]
        claimed_val: float | None = None
        if nums:
            # Prefer percentage figure if calc_kind is percentage/growth/margin or pledge.
            is_pct = calc_kind in ("yoy_growth_pct", "qoq_growth_pct", "margin_pct")
            if is_pct or metric == "promoter_pledged_pct":
                pct_nums = [float(n.replace(",", "")) for n, pct in _NUM_RE.findall(sent) if pct == "%"]
                claimed_val = pct_nums[0] if pct_nums else nums[-1]
            else:
                claimed_val = nums[-1]
        elif metric == "promoter_pledged_pct" and (
            "zero pledge" in sent.lower() or "no pledge" in sent.lower()
        ):
            claimed_val = 0.0

        explicit_spans = extract_span_citations(sent)
        if not explicit_spans and period and metric:
            # Auto-link authoritative span from visible dataset ONLY if metric+period match (never invent).
            if "pledge" in (metric or ""):
                suffix = "SHP"
            elif metric in ("cfo_cr", "total_debt_cr"):
                suffix = "CFO"
            else:
                suffix = "FIN"
            if suffix == "FIN":
                cand = f"SPAN_{asset_id}_{period}_REV"
            elif suffix == "CFO":
                cand = f"SPAN_{asset_id}_{period}_CFO"
            else:
                cand = f"SPAN_{asset_id}_{period}_SHP"
            if any(s.span_id == cand for s in available_spans):
                explicit_spans = [cand]

        claims.append(
            ClaimInput(
                claim_id=f"CLM_{idx:02d}",
                asset_id=asset_id,
                text=sent,
                cited_span_ids=explicit_spans,
                metric=metric,
                period=period,
                calculation_kind=calc_kind,
                claimed_value=claimed_val,
                polarity=_infer_polarity(sent),
            )
        )
    return claims
