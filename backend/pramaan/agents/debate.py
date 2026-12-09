"""Multi-agent debate (Bull, Bear, Skeptic -> Judge) strictly gated by the ClaimVerifier."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.facts.store import FactStore
from pramaan.forecasting.features import TargetName
from pramaan.forecasting.model import CalibratedStatForecaster, ForecastOutput
from pramaan.security.leak_guard import OutsideKnowledgeGuard
from pramaan.security.sanitizer import has_advisory_language
from pramaan.verifier.verifier import (
    ClaimInput,
    ClaimVerifier,
    VerificationResult,
    VerificationStatus,
)
from pramaan.agents.specialists import (
    SpecialistFinding,
    run_events_agent,
    run_fundamentals_agent,
    run_governance_agent,
    run_valuation_agent,
)


class DebateTurn(BaseModel):
    """Single logged turn in the Bull / Bear / Skeptic / Judge debate."""

    model_config = ConfigDict(frozen=True)

    role: Literal["Bull", "Bear", "Skeptic", "Judge"]
    statement: str
    claim: ClaimInput | None
    verification: VerificationResult | None
    admitted_by_judge: bool
    cited_span_ids: list[str]


class DebateTranscript(BaseModel):
    """Complete auditable multi-agent debate transcript and Judge verdict."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    as_of: datetime
    forecast: ForecastOutput
    turns: list[DebateTurn]
    admitted_claims: list[DebateTurn]
    rejected_claims: list[DebateTurn]
    what_would_change_my_mind: list[str]
    judge_summary: str
    cited_span_ids: list[str]


def run_multi_agent_debate(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    forecaster: CalibratedStatForecaster,
    asset_id: str,
    *,
    as_of: datetime | str,
    target: TargetName = "REV_YOY_GT_10",
    candidate_external_claims: list[ClaimInput] | None = None,
) -> DebateTranscript:
    """Execute Bull -> Bear -> Skeptic -> Judge debate; Judge admits ONLY Supported claims."""
    as_of_dt = parse_ist_datetime(as_of)
    verifier = ClaimVerifier(data_store, fact_store)
    guard = OutsideKnowledgeGuard(data_store)

    all_findings: list[SpecialistFinding] = [
        *run_fundamentals_agent(data_store, fact_store, verifier, asset_id, as_of=as_of_dt),
        *run_governance_agent(data_store, fact_store, verifier, asset_id, as_of=as_of_dt),
        *run_events_agent(data_store, verifier, asset_id, as_of=as_of_dt),
        *run_valuation_agent(data_store, fact_store, verifier, asset_id, as_of=as_of_dt),
    ]

    forecast = forecaster.predict_asset(
        data_store, asset_id, as_of=as_of_dt, target=target, target_period="NEXT_Q"
    )

    bull_claims: list[ClaimInput] = [
        f.claim for f in all_findings if f.stance == "bullish"
    ]
    bear_claims: list[ClaimInput] = [
        f.claim for f in all_findings if f.stance == "bearish"
    ]
    neutral_claims: list[ClaimInput] = [
        f.claim for f in all_findings if f.stance == "neutral"
    ]

    if not bull_claims and neutral_claims:
        bull_claims.append(neutral_claims[0])

    # Allow unverified external claims to be challenged by Skeptic and rejected by Judge.
    skeptic_claims: list[ClaimInput] = list(candidate_external_claims or [])
    if len(neutral_claims) > 1:
        skeptic_claims.extend(neutral_claims[1:])

    turns: list[DebateTurn] = []
    admitted: list[DebateTurn] = []
    rejected: list[DebateTurn] = []

    def _judge_evaluate(role: Literal["Bull", "Bear", "Skeptic"], claim: ClaimInput) -> None:
        ver = verifier.verify(claim, as_of=as_of_dt)
        is_supported = ver.status is VerificationStatus.SUPPORTED
        if has_advisory_language(claim.text):
            is_supported = False
        turn = DebateTurn(
            role=role,
            statement=f"{claim.text} ({ver.status_mark} {ver.status.value})",
            claim=claim,
            verification=ver,
            admitted_by_judge=is_supported,
            cited_span_ids=ver.supporting_span_ids,
        )
        turns.append(turn)
        if is_supported:
            admitted.append(turn)
        else:
            rejected.append(turn)

    for c in bull_claims:
        _judge_evaluate("Bull", c)
    for c in bear_claims:
        _judge_evaluate("Bear", c)
    for c in skeptic_claims:
        _judge_evaluate("Skeptic", c)

    # Build falsification / "What would change my mind" triggers grounded in verified data.
    mind_changers: list[str] = []
    if forecast.abstained:
        mind_changers.append(
            f"Accumulate sufficient pre-cutoff quarterly filings to clear abstention "
            f"({forecast.abstain_reason})."
        )
    else:
        mind_changers.append(
            f"Next quarterly filing shifting YoY revenue growth across the 10% threshold "
            f"(current forecast P={forecast.probability:.2f} vs base rate {forecast.base_rate:.2f})."
        )
    if any(f.agent_name == "GovernanceAgent" for f in all_findings):
        mind_changers.append(
            "Subsequent Tier-1 exchange disclosure reversing promoter pledge levels "
            "or resolving CFO/PAT divergence."
        )
    else:
        mind_changers.append(
            "Any new Tier-1 filing disclosing promoter share pledging >=15%, "
            "auditor resignation, or CFO/PAT <0.65x."
        )

    admitted_spans = list(
        dict.fromkeys(
            [sid for t in admitted for sid in t.cited_span_ids]
            + forecast.evidence_span_ids[:3]
        )
    )

    if forecast.abstained:
        fc_line = f"Forecast ABSTAINED ({forecast.abstain_reason})"
    else:
        fc_line = (
            f"Calibrated P({target}) = {forecast.probability:.2f} "
            f"(base rate {forecast.base_rate:.2f}, model={forecast.model_used})"
        )

    span_refs = " ".join(f"[{sid}]" for sid in admitted_spans[:4])
    judge_summary = (
        f"Judge admitted {len(admitted)} verified claim(s) and rejected {len(rejected)} "
        f"unverified/contradicted claim(s) for {asset_id} as of {as_of_dt.date().isoformat()}. "
        f"{fc_line}. {span_refs}"
    ).strip()

    # Validate Judge verdict through outside-knowledge & anonymisation guard (no real entities, valid spans).
    if admitted_spans:
        guard.validate_output(judge_summary, as_of=as_of_dt, cited_span_ids=admitted_spans)
    assert not has_advisory_language(judge_summary), "Judge summary leaked advisory terms."

    turns.append(
        DebateTurn(
            role="Judge",
            statement=judge_summary,
            claim=None,
            verification=None,
            admitted_by_judge=True,
            cited_span_ids=admitted_spans,
        )
    )

    return DebateTranscript(
        asset_id=asset_id,
        as_of=as_of_dt,
        forecast=forecast,
        turns=turns,
        admitted_claims=admitted,
        rejected_claims=rejected,
        what_would_change_my_mind=mind_changers,
        judge_summary=judge_summary,
        cited_span_ids=admitted_spans,
    )
