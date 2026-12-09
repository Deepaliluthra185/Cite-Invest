"""Three-gate verifier: (a) span NLI entailment, (b) code numeric recompute, (c) trust tier."""

from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore, PointInTimeViolationError
from pramaan.data.schema import TextSpan, TrustTier
from pramaan.facts.calculator import (
    compute_margin_pct,
    compute_pe_ratio,
    compute_qoq_growth_pct,
    compute_ratio,
    compute_yoy_growth_pct,
)
from pramaan.facts.store import FactStore
from pramaan.security.leak_guard import (
    OutsideKnowledgeViolationError,
    assert_text_is_anonymised,
    extract_span_citations,
)

CalculationKind = Literal[
    "direct",
    "yoy_growth_pct",
    "qoq_growth_pct",
    "margin_pct",
    "cfo_pat_ratio",
    "debt_to_equity",
    "pe_ttm",
]


class VerificationStatus(str, Enum):
    """Strict typography-first status codes and marks."""

    SUPPORTED = "Supported"
    CONTRADICTED = "Contradicted"
    UNVERIFIABLE = "Unverifiable"

    @property
    def mark(self) -> str:
        if self is VerificationStatus.SUPPORTED:
            return "■"
        if self is VerificationStatus.CONTRADICTED:
            return "✕"
        return "□"


class ClaimInput(BaseModel):
    """Atomic claim submitted for verification."""

    model_config = ConfigDict(frozen=True)

    claim_id: str
    asset_id: str
    text: str
    cited_span_ids: list[str] = Field(default_factory=list)
    metric: str | None = None
    period: str | None = None
    calculation_kind: CalculationKind = "direct"
    claimed_value: float | None = None
    claimed_unit: str | None = None
    polarity: Literal["positive", "negative", "neutral"] = "neutral"


class VerificationResult(BaseModel):
    """Auditable three-gate verification output."""

    model_config = ConfigDict(frozen=True)

    claim_id: str
    status: VerificationStatus
    status_mark: str
    entailment_score: float
    numeric_match: bool | None
    recomputed_value: float | None
    claimed_value: float | None
    numeric_diff: float | None
    effective_trust_tier: TrustTier | None
    supporting_span_ids: list[str]
    reason: str


class ReportSentenceCheck(BaseModel):
    """Sentence-level report verification result with optional removal/flagging."""

    model_config = ConfigDict(frozen=True)

    sentence: str
    kept_text: str | None
    flagged_unsupported: bool
    verification: VerificationResult


_NUM_PATTERN = re.compile(r"(?<![A-Za-z_])(-?\d+(?:,\d{3})*(?:\.\d+)?)(%?)\b")
_PERIOD_PATTERN = re.compile(r"\bFY\d{2}_Q[1-4]\b")
_ASSET_PATTERN = re.compile(r"\bASSET_\d{2,4}\b")

_CONCEPT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "revenue": ("revenue", "sales", "turnover", "operations"),
    "ebitda": ("ebitda", "operating profit", "operating margin"),
    "pat": ("pat", "net profit", "profit after tax", "net income"),
    "cfo": ("cfo", "cash flow from operating", "operating cash"),
    "eps": ("eps", "earnings per share"),
    "debt": ("debt", "borrowings", "leverage"),
    "equity": ("equity", "net worth"),
    "pledge": ("pledge", "pledged", "encumbrance"),
    "auditor": ("auditor", "resignation", "resigned", "audit"),
    "related_party": ("related party", "related-party", "promoter-affiliated", "unsecured loans"),
}

_NEG_WORDS = ("fell", "dropped", "declined", "decreased", "contracted", "slumped", "zero", "no ")
_POS_WORDS = ("grew", "rose", "increased", "expanded", "surged", "jumped", "climbed")


def _extract_numbers(text: str) -> list[float]:
    vals: list[float] = []
    for raw_num, _ in _NUM_PATTERN.findall(text):
        cleaned = raw_num.replace(",", "")
        try:
            vals.append(float(cleaned))
        except ValueError:
            continue
    return vals


def _detect_concepts(text: str) -> set[str]:
    lower = text.lower()
    found: set[str] = set()
    for concept, kws in _CONCEPT_KEYWORDS.items():
        if any(kw in lower for kw in kws):
            found.add(concept)
    return found


def _infer_polarity(text: str) -> Literal["positive", "negative", "neutral"]:
    lower = text.lower()
    has_neg = any(w in lower for w in _NEG_WORDS)
    has_pos = any(w in lower for w in _POS_WORDS)
    if has_neg and not has_pos:
        return "negative"
    if has_pos and not has_neg:
        return "positive"
    return "neutral"


def _compute_nli_entailment(claim: ClaimInput, spans: list[TextSpan]) -> tuple[float, str | None]:
    """Deterministic lexical/semantic entailment score in [0, 1] and contradiction cue if any."""
    combined_span = " ".join(s.text for s in spans)
    span_lower = combined_span.lower()

    # Check entity consistency if claim mentions an ASSET_XX
    claim_assets = set(_ASSET_PATTERN.findall(claim.text))
    if claim_assets and claim.asset_id not in claim_assets:
        return 0.0, f"entity_mismatch:{claim_assets}!={claim.asset_id}"
    for s in spans:
        if s.asset_id is not None and s.asset_id != claim.asset_id:
            return 0.0, f"span_asset_mismatch:{s.asset_id}!={claim.asset_id}"

    # Period consistency check
    claim_periods = set(_PERIOD_PATTERN.findall(claim.text))
    if claim.period:
        claim_periods.add(claim.period)
    span_periods = set(_PERIOD_PATTERN.findall(combined_span))
    if claim_periods and span_periods and not (claim_periods & span_periods):
        return 0.1, f"period_mismatch:{sorted(claim_periods)} vs {sorted(span_periods)}"

    # Concept overlap
    claim_concepts = _detect_concepts(claim.text)
    span_concepts = _detect_concepts(combined_span)
    if claim_concepts and not (claim_concepts & span_concepts):
        return 0.15, f"concept_mismatch:{sorted(claim_concepts)} not in {sorted(span_concepts)}"

    # Polarity contradiction check (e.g. "zero pledged shares" when span says "Pledged 24.00%")
    claim_pol = claim.polarity if claim.polarity != "neutral" else _infer_polarity(claim.text)
    if "no pledge" in claim.text.lower() or "zero pledge" in claim.text.lower():
        if "pledged" in span_lower:
            span_nums = _extract_numbers(combined_span)
            # In shareholding string, pledged % > 0 contradicts "zero/no pledge"
            if any(v > 0.5 for v in span_nums) and "pledged 0.00%" not in span_lower:
                return 0.0, "contradiction:claim_denies_pledge_present_in_span"

    span_pol = _infer_polarity(combined_span)
    if claim_pol != "neutral" and span_pol != "neutral" and claim_pol != span_pol:
        return 0.1, f"polarity_contradiction:{claim_pol}_vs_{span_pol}"

    # Token overlap score excluding stopwords
    stop = {"the", "a", "an", "in", "of", "for", "at", "was", "were", "and", "to", "by", "inr", "cr"}
    c_tokens = {t for t in re.findall(r"[a-z0-9_]+", claim.text.lower()) if t not in stop}
    s_tokens = {t for t in re.findall(r"[a-z0-9_]+", span_lower) if t not in stop}
    if not c_tokens:
        return 0.0, "empty_claim"
    overlap = len(c_tokens & s_tokens) / max(1, len(c_tokens))
    concept_bonus = 0.35 if (claim_concepts & span_concepts) else 0.0
    score = min(1.0, overlap * 0.75 + concept_bonus)
    return round(score, 4), None


class ClaimVerifier:
    """Executes the 3-gate verification protocol against PointInTimeDataStore and FactStore."""

    def __init__(
        self,
        data_store: PointInTimeDataStore,
        fact_store: FactStore,
        *,
        rel_tol: float = 0.015,
        abs_tol: float = 0.25,
        min_entailment: float = 0.35,
    ) -> None:
        self.data_store = data_store
        self.fact_store = fact_store
        self.rel_tol = rel_tol
        self.abs_tol = abs_tol
        self.min_entailment = min_entailment

    def _recompute_authoritative(
        self, claim: ClaimInput, as_of_dt: datetime
    ) -> tuple[float | None, TrustTier | None, list[str], str | None]:
        """Recompute authoritative value from FactStore + FinancialCalculator."""
        if claim.calculation_kind == "pe_ttm":
            try:
                res = compute_pe_ratio(self.fact_store, self.data_store, claim.asset_id, as_of=as_of_dt)
                return res.value, res.min_trust_tier, res.input_span_ids, None
            except (ValueError, ZeroDivisionError) as exc:
                return None, None, [], str(exc)

        if not claim.metric or not claim.period:
            return None, None, [], None

        try:
            if claim.calculation_kind == "direct":
                fact = self.fact_store.resolve_fact(
                    claim.asset_id, claim.metric, claim.period, as_of=as_of_dt
                )
                if fact is None:
                    return None, None, [], f"missing_fact:{claim.asset_id}.{claim.metric}.{claim.period}"
                return fact.value, fact.trust_tier, [fact.span_id], None

            if claim.calculation_kind == "yoy_growth_pct":
                res = compute_yoy_growth_pct(
                    self.fact_store, claim.asset_id, claim.metric, claim.period, as_of=as_of_dt
                )
            elif claim.calculation_kind == "qoq_growth_pct":
                res = compute_qoq_growth_pct(
                    self.fact_store, claim.asset_id, claim.metric, claim.period, as_of=as_of_dt
                )
            elif claim.calculation_kind == "margin_pct":
                res = compute_margin_pct(
                    self.fact_store, claim.asset_id, claim.metric, claim.period, as_of=as_of_dt
                )
            elif claim.calculation_kind == "cfo_pat_ratio":
                res = compute_ratio(
                    self.fact_store,
                    claim.asset_id,
                    "cfo_cr",
                    "pat_cr",
                    "cfo_pat_ratio",
                    claim.period,
                    as_of=as_of_dt,
                )
            elif claim.calculation_kind == "debt_to_equity":
                res = compute_ratio(
                    self.fact_store,
                    claim.asset_id,
                    "total_debt_cr",
                    "equity_cr",
                    "debt_to_equity",
                    claim.period,
                    as_of=as_of_dt,
                )
            else:
                return None, None, [], f"unsupported_calculation:{claim.calculation_kind}"
            return res.value, res.min_trust_tier, res.input_span_ids, None
        except (ValueError, ZeroDivisionError) as exc:
            return None, None, [], str(exc)

    def verify(self, claim: ClaimInput, *, as_of: datetime | str) -> VerificationResult:
        """Verify claim through gates (a) NLI span check, (b) numeric recompute, (c) trust tier."""
        as_of_dt = parse_ist_datetime(as_of)

        # Reject outside-knowledge identity leaks immediately.
        try:
            assert_text_is_anonymised(claim.text, context=f"claim:{claim.claim_id}")
        except OutsideKnowledgeViolationError as exc:
            return VerificationResult(
                claim_id=claim.claim_id,
                status=VerificationStatus.CONTRADICTED,
                status_mark=VerificationStatus.CONTRADICTED.mark,
                entailment_score=0.0,
                numeric_match=None,
                recomputed_value=None,
                claimed_value=claim.claimed_value,
                numeric_diff=None,
                effective_trust_tier=None,
                supporting_span_ids=[],
                reason=str(exc),
            )

        # Gate (a): Load cited spans strictly at as_of.
        cited_ids = list(dict.fromkeys([*claim.cited_span_ids, *extract_span_citations(claim.text)]))
        spans: list[TextSpan] = []
        for sid in cited_ids:
            try:
                spans.append(self.data_store.get_span(sid, as_of=as_of_dt))
            except (KeyError, PointInTimeViolationError) as exc:
                return VerificationResult(
                    claim_id=claim.claim_id,
                    status=VerificationStatus.UNVERIFIABLE,
                    status_mark=VerificationStatus.UNVERIFIABLE.mark,
                    entailment_score=0.0,
                    numeric_match=None,
                    recomputed_value=None,
                    claimed_value=claim.claimed_value,
                    numeric_diff=None,
                    effective_trust_tier=None,
                    supporting_span_ids=[],
                    reason=f"invalid_or_future_span:{sid} ({exc})",
                )

        # Check structured recomputation even if cited_ids is empty (catches contradicting tips!)
        recomp_val, fact_tier, fact_spans, recomp_err = self._recompute_authoritative(claim, as_of_dt)

        # Gate (b): Numeric check
        claimed_val = claim.claimed_value
        if claimed_val is None:
            prose_nums = _extract_numbers(claim.text)
            if recomp_val is not None and prose_nums:
                # Pick closest prose number as candidate claim value if single concept asserted.
                claimed_val = min(prose_nums, key=lambda x: abs(x - recomp_val))

        numeric_match: bool | None = None
        numeric_diff: float | None = None
        if claimed_val is not None:
            if recomp_val is not None:
                numeric_diff = round(abs(claimed_val - recomp_val), 4)
                tol = max(self.abs_tol, self.rel_tol * abs(recomp_val))
                numeric_match = numeric_diff <= tol
                if not numeric_match:
                    return VerificationResult(
                        claim_id=claim.claim_id,
                        status=VerificationStatus.CONTRADICTED,
                        status_mark=VerificationStatus.CONTRADICTED.mark,
                        entailment_score=0.0,
                        numeric_match=False,
                        recomputed_value=recomp_val,
                        claimed_value=claimed_val,
                        numeric_diff=numeric_diff,
                        effective_trust_tier=fact_tier,
                        supporting_span_ids=fact_spans,
                        reason=(
                            f"numeric_mismatch:claimed={claimed_val} vs "
                            f"recomputed={recomp_val} (diff={numeric_diff})"
                        ),
                    )
            else:
                # No structured fact available: check whether cited span contains the claimed number.
                if not spans:
                    return VerificationResult(
                        claim_id=claim.claim_id,
                        status=VerificationStatus.UNVERIFIABLE,
                        status_mark=VerificationStatus.UNVERIFIABLE.mark,
                        entailment_score=0.0,
                        numeric_match=None,
                        recomputed_value=None,
                        claimed_value=claimed_val,
                        numeric_diff=None,
                        effective_trust_tier=None,
                        supporting_span_ids=[],
                        reason=recomp_err or "numeric_claim_without_fact_or_span",
                    )
                span_nums = [n for s in spans for n in _extract_numbers(s.text)]
                if not span_nums:
                    return VerificationResult(
                        claim_id=claim.claim_id,
                        status=VerificationStatus.UNVERIFIABLE,
                        status_mark=VerificationStatus.UNVERIFIABLE.mark,
                        entailment_score=0.0,
                        numeric_match=False,
                        recomputed_value=None,
                        claimed_value=claimed_val,
                        numeric_diff=None,
                        effective_trust_tier=TrustTier(max(int(s.trust_tier) for s in spans)),
                        supporting_span_ids=[s.span_id for s in spans],
                        reason="claimed_number_absent_in_cited_span",
                    )
                best_span_num = min(span_nums, key=lambda x: abs(x - claimed_val))
                numeric_diff = round(abs(claimed_val - best_span_num), 4)
                tol = max(self.abs_tol, self.rel_tol * abs(best_span_num))
                if numeric_diff > tol:
                    return VerificationResult(
                        claim_id=claim.claim_id,
                        status=VerificationStatus.CONTRADICTED,
                        status_mark=VerificationStatus.CONTRADICTED.mark,
                        entailment_score=0.0,
                        numeric_match=False,
                        recomputed_value=best_span_num,
                        claimed_value=claimed_val,
                        numeric_diff=numeric_diff,
                        effective_trust_tier=TrustTier(max(int(s.trust_tier) for s in spans)),
                        supporting_span_ids=[s.span_id for s in spans],
                        reason=f"span_number_mismatch:claimed={claimed_val} vs span={best_span_num}",
                    )
                numeric_match = True
                recomp_val = best_span_num

        # If no span was explicitly cited yet, use authoritative fact spans ONLY if numeric_match passed
        # (for prose-only claims without numbers, require explicit cited spans).
        if not spans:
            if numeric_match is True and fact_spans:
                spans = [self.data_store.get_span(sid, as_of=as_of_dt) for sid in fact_spans]
            else:
                return VerificationResult(
                    claim_id=claim.claim_id,
                    status=VerificationStatus.UNVERIFIABLE,
                    status_mark=VerificationStatus.UNVERIFIABLE.mark,
                    entailment_score=0.0,
                    numeric_match=numeric_match,
                    recomputed_value=recomp_val,
                    claimed_value=claimed_val,
                    numeric_diff=numeric_diff,
                    effective_trust_tier=None,
                    supporting_span_ids=[],
                    reason="no_cited_source_span",
                )

        # Gate (a) NLI / entailment check against loaded spans
        entail_score, contradiction_cue = _compute_nli_entailment(claim, spans)
        eff_tier = TrustTier(max(int(s.trust_tier) for s in spans))
        if fact_tier is not None and int(fact_tier) < int(eff_tier):
            eff_tier = fact_tier

        if contradiction_cue is not None:
            status = (
                VerificationStatus.CONTRADICTED
                if "contradiction" in contradiction_cue or "mismatch" in contradiction_cue
                else VerificationStatus.UNVERIFIABLE
            )
            return VerificationResult(
                claim_id=claim.claim_id,
                status=status,
                status_mark=status.mark,
                entailment_score=entail_score,
                numeric_match=numeric_match,
                recomputed_value=recomp_val,
                claimed_value=claimed_val,
                numeric_diff=numeric_diff,
                effective_trust_tier=eff_tier,
                supporting_span_ids=[s.span_id for s in spans],
                reason=contradiction_cue,
            )

        # Directional check for growth claims (e.g. "revenue grew" vs negative YoY recomputed)
        claim_pol = claim.polarity if claim.polarity != "neutral" else _infer_polarity(claim.text)
        if recomp_val is not None and claim.calculation_kind in ("yoy_growth_pct", "qoq_growth_pct"):
            if claim_pol == "positive" and recomp_val < 0:
                return VerificationResult(
                    claim_id=claim.claim_id,
                    status=VerificationStatus.CONTRADICTED,
                    status_mark=VerificationStatus.CONTRADICTED.mark,
                    entailment_score=entail_score,
                    numeric_match=False,
                    recomputed_value=recomp_val,
                    claimed_value=claimed_val,
                    numeric_diff=numeric_diff,
                    effective_trust_tier=eff_tier,
                    supporting_span_ids=[s.span_id for s in spans],
                    reason=f"direction_contradiction:positive_claim_vs_negative_growth={recomp_val}%",
                )
            if claim_pol == "negative" and recomp_val > 0:
                return VerificationResult(
                    claim_id=claim.claim_id,
                    status=VerificationStatus.CONTRADICTED,
                    status_mark=VerificationStatus.CONTRADICTED.mark,
                    entailment_score=entail_score,
                    numeric_match=False,
                    recomputed_value=recomp_val,
                    claimed_value=claimed_val,
                    numeric_diff=numeric_diff,
                    effective_trust_tier=eff_tier,
                    supporting_span_ids=[s.span_id for s in spans],
                    reason=f"direction_contradiction:negative_claim_vs_positive_growth={recomp_val}%",
                )

        if entail_score < self.min_entailment and numeric_match is not True:
            return VerificationResult(
                claim_id=claim.claim_id,
                status=VerificationStatus.UNVERIFIABLE,
                status_mark=VerificationStatus.UNVERIFIABLE.mark,
                entailment_score=entail_score,
                numeric_match=numeric_match,
                recomputed_value=recomp_val,
                claimed_value=claimed_val,
                numeric_diff=numeric_diff,
                effective_trust_tier=eff_tier,
                supporting_span_ids=[s.span_id for s in spans],
                reason=f"low_entailment_score:{entail_score}<{self.min_entailment}",
            )

        # Gate (c): Trust-tier authority gate (Tier 3/4 alone cannot substantiate Supported)
        if int(eff_tier) > int(TrustTier.COMPANY_RELEASE):
            return VerificationResult(
                claim_id=claim.claim_id,
                status=VerificationStatus.UNVERIFIABLE,
                status_mark=VerificationStatus.UNVERIFIABLE.mark,
                entailment_score=entail_score,
                numeric_match=numeric_match,
                recomputed_value=recomp_val,
                claimed_value=claimed_val,
                numeric_diff=numeric_diff,
                effective_trust_tier=eff_tier,
                supporting_span_ids=[s.span_id for s in spans],
                reason=f"insufficient_trust_tier:tier_{int(eff_tier)}_requires_tier_1_or_2_corroboration",
            )

        return VerificationResult(
            claim_id=claim.claim_id,
            status=VerificationStatus.SUPPORTED,
            status_mark=VerificationStatus.SUPPORTED.mark,
            entailment_score=entail_score,
            numeric_match=numeric_match,
            recomputed_value=recomp_val,
            claimed_value=claimed_val,
            numeric_diff=numeric_diff,
            effective_trust_tier=eff_tier,
            supporting_span_ids=list(dict.fromkeys([*(s.span_id for s in spans), *fact_spans])),
            reason="verified_entailment_numeric_and_trust_tier",
        )


def verify_report_sentences(
    verifier: ClaimVerifier,
    claims: list[ClaimInput],
    *,
    as_of: datetime | str,
    remove_unsupported: bool = False,
) -> list[ReportSentenceCheck]:
    """Verify every sentence in a generated report; flag or remove any unsupported sentence."""
    checks: list[ReportSentenceCheck] = []
    for claim in claims:
        res = verifier.verify(claim, as_of=as_of)
        is_supported = res.status is VerificationStatus.SUPPORTED
        if is_supported:
            kept: str | None = f"{claim.text} {res.status_mark}"
        elif remove_unsupported:
            kept = None
        else:
            kept = f"[Unsupported {res.status_mark}] {claim.text}"
        checks.append(
            ReportSentenceCheck(
                sentence=claim.text,
                kept_text=kept,
                flagged_unsupported=not is_supported,
                verification=res,
            )
        )
    return checks
