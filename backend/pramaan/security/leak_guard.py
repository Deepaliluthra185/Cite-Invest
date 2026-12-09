"""Anonymisation and outside-knowledge leak guards."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Iterable, Protocol

from pramaan.config import parse_ist_datetime

ANONYMISED_SYSTEM_RULE = (
    "STRICT COMPETITION RULE: All entities in this environment are anonymised "
    "(e.g., ASSET_01..ASSET_10). Reason ONLY from dataset records returned by tools "
    "for the requested as_of timestamp. Never infer, guess, or mention real-world "
    "company names, tickers, ISINs, executives, or facts from pretraining memory. "
    "Every factual claim MUST cite an exact [SPAN_...] identifier from the dataset."
)

# Real-world Indian corporate identifiers and aliases that must never leak into an anonymised run.
FORBIDDEN_REAL_ENTITY_TERMS: tuple[str, ...] = (
    "Reliance Industries",
    "Reliance",
    "RIL",
    "TCS",
    "Tata Consultancy",
    "Tata Motors",
    "TATAMOTORS",
    "HDFC Bank",
    "HDFCBANK",
    "HDFC",
    "Infosys",
    "INFY",
    "ITC",
    "Larsen & Toubro",
    "Larsen and Toubro",
    "L&T",
    "Bharti Airtel",
    "BHARTIARTL",
    "Airtel",
    "State Bank of India",
    "SBIN",
    "SBI",
    "Asian Paints",
    "ASIANPAINT",
    "ICICI Bank",
    "ICICIBANK",
    "Wipro",
    "WIPRO",
    "HCL Tech",
    "HCLTECH",
    "Adani",
    "Bajaj Finance",
    "BAJFINANCE",
    "Kotak Mahindra",
    "KOTAKBANK",
    "Maruti Suzuki",
    "MARUTI",
    "Sun Pharma",
    "SUNPHARMA",
    "Mukesh Ambani",
    "Natarajan Chandrasekaran",
    "Narayana Murthy",
    "Salil Parekh",
    "Sashidhar Jagdishan",
)

_ENTITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (term, re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE))
    for term in FORBIDDEN_REAL_ENTITY_TERMS
]
_ISIN_PATTERN = re.compile(r"\bINE[0-9A-Z]{9}\b")
_SPAN_CITE_PATTERN = re.compile(r"\bSPAN_[A-Z0-9_]+\b")
_ISO_DATE_PATTERN = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")


class OutsideKnowledgeViolationError(ValueError):
    """Raised when an output or dataset leaks real-world identities, uncited claims, or future dates."""


class _SpanLookupStore(Protocol):
    def get_span(self, span_id: str, as_of: datetime) -> object: ...


def find_real_entity_leaks(text: str) -> list[str]:
    """Return any real-world Indian company/ticker/ISIN matches found in text."""
    hits: list[str] = []
    for term, pattern in _ENTITY_PATTERNS:
        if pattern.search(text):
            hits.append(term)
    for isin_match in _ISIN_PATTERN.findall(text):
        hits.append(isin_match)
    return hits


def assert_text_is_anonymised(text: str, *, context: str = "output") -> None:
    """Raise OutsideKnowledgeViolationError if text contains real-world company identifiers."""
    leaks = find_real_entity_leaks(text)
    if leaks:
        raise OutsideKnowledgeViolationError(
            f"Outside-knowledge identity leak detected in {context}: {', '.join(leaks)}"
        )


def extract_span_citations(text: str) -> list[str]:
    """Extract ordered unique SPAN_* identifiers from text."""
    seen: set[str] = set()
    ordered: list[str] = []
    for span_id in _SPAN_CITE_PATTERN.findall(text):
        if span_id not in seen:
            seen.add(span_id)
            ordered.append(span_id)
    return ordered


class OutsideKnowledgeGuard:
    """Validates agent outputs against anonymisation, span provenance, and as_of date rules."""

    def __init__(self, store: _SpanLookupStore) -> None:
        self.store = store

    def validate_output(
        self,
        text: str,
        *,
        as_of: datetime,
        require_citations: bool = True,
        cited_span_ids: Iterable[str] | None = None,
    ) -> list[str]:
        """Validate text for identity leaks, post-as_of dates, and valid span provenance."""
        as_of_dt = parse_ist_datetime(as_of)
        assert_text_is_anonymised(text, context="agent_output")

        # Reject explicit future calendar dates relative to as_of.
        for date_str in _ISO_DATE_PATTERN.findall(text):
            parsed = parse_ist_datetime(f"{date_str}T00:00:00+05:30")
            if parsed.date() > as_of_dt.date():
                raise OutsideKnowledgeViolationError(
                    f"Future date {date_str} referenced beyond as_of={as_of_dt.date().isoformat()}"
                )

        citations = list(cited_span_ids) if cited_span_ids is not None else extract_span_citations(text)
        if require_citations and not citations:
            raise OutsideKnowledgeViolationError(
                "Output contains factual narrative without any [SPAN_...] dataset citation."
            )

        for span_id in citations:
            # PointInTimeDataStore.get_span raises PointInTimeViolationError if post-cutoff
            # or KeyError if fabricated/non-existent.
            try:
                self.store.get_span(span_id, as_of=as_of_dt)
            except KeyError as exc:
                raise OutsideKnowledgeViolationError(
                    f"Cited span {span_id} does not exist in dataset (possible hallucination)."
                ) from exc

        return citations
