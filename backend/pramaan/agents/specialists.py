"""Tool-only specialist agents and governance red-flag scanner (no free-form numbers)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.data.schema import TrustTier
from pramaan.facts.calculator import (
    compute_margin_pct,
    compute_pe_ratio,
    compute_ratio,
    compute_yoy_growth_pct,
)
from pramaan.facts.store import FactStore
from pramaan.verifier.verifier import ClaimInput, ClaimVerifier, VerificationResult

SeverityLevel = Literal["low", "medium", "high", "critical"]


class RedFlagItem(BaseModel):
    """Source-linked governance, cash-flow, or accounting red flag."""

    model_config = ConfigDict(frozen=True)

    flag_id: str
    asset_id: str
    category: Literal[
        "promoter_pledging",
        "auditor_resignation",
        "related_party_transaction",
        "cfo_pat_divergence",
        "accounting_or_regulatory_change",
    ]
    severity: SeverityLevel
    title: str
    detail: str
    metric_value: float | None
    source_doc_id: str
    span_id: str
    trust_tier: TrustTier
    published_at: datetime


class SpecialistFinding(BaseModel):
    """Tool-backed, verifier-checked analytical finding from a specialist agent."""

    model_config = ConfigDict(frozen=True)

    agent_name: Literal["FundamentalsAgent", "GovernanceAgent", "EventsNewsAgent", "ValuationAgent"]
    asset_id: str
    stance: Literal["bullish", "bearish", "neutral"]
    claim: ClaimInput
    verification: VerificationResult


def scan_red_flags(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    asset_id: str,
    *,
    as_of: datetime | str,
) -> list[RedFlagItem]:
    """Scan all 5 red-flag categories strictly from records <= as_of."""
    as_of_dt = parse_ist_datetime(as_of)
    flags: list[RedFlagItem] = []

    # 1. Promoter pledging & QoQ spike
    shp_series = data_store.get_shareholding(asset_id, as_of=as_of_dt)
    if shp_series:
        latest_shp = shp_series[-1]
        delta_pp = (
            latest_shp.promoter_pledged_pct - shp_series[-2].promoter_pledged_pct
            if len(shp_series) >= 2
            else 0.0
        )
        if latest_shp.promoter_pledged_pct >= 15.0 or delta_pp >= 5.0:
            sev: SeverityLevel = (
                "critical"
                if latest_shp.promoter_pledged_pct >= 30.0
                else ("high" if latest_shp.promoter_pledged_pct >= 20.0 else "medium")
            )
            flags.append(
                RedFlagItem(
                    flag_id=f"RF_PLEDGE_{asset_id}_{latest_shp.quarter}",
                    asset_id=asset_id,
                    category="promoter_pledging",
                    severity=sev,
                    title="Elevated promoter share pledging",
                    detail=(
                        f"Promoter pledged shares stood at {latest_shp.promoter_pledged_pct:.2f}% "
                        f"in {latest_shp.quarter} (QoQ change {delta_pp:+.2f} pp) [{latest_shp.span_id}]."
                    ),
                    metric_value=latest_shp.promoter_pledged_pct,
                    source_doc_id=latest_shp.source_doc_id,
                    span_id=latest_shp.span_id,
                    trust_tier=latest_shp.trust_tier,
                    published_at=latest_shp.published_at,
                )
            )

    # 2, 3, 5. Auditor resignations, related-party transactions, regulatory/accounting changes
    events = [
        e for e in data_store.get_events(as_of=as_of_dt, asset_id=asset_id) if e.asset_id == asset_id
    ]
    for ev in events:
        if ev.event_type == "auditor_resignation":
            flags.append(
                RedFlagItem(
                    flag_id=f"RF_{ev.event_id}",
                    asset_id=asset_id,
                    category="auditor_resignation",
                    severity=ev.severity,
                    title="Statutory auditor resignation",
                    detail=f"{ev.headline} [{ev.span_id}]",
                    metric_value=None,
                    source_doc_id=ev.source_doc_id,
                    span_id=ev.span_id,
                    trust_tier=ev.trust_tier,
                    published_at=ev.published_at,
                )
            )
        elif ev.event_type == "related_party_flag":
            flags.append(
                RedFlagItem(
                    flag_id=f"RF_{ev.event_id}",
                    asset_id=asset_id,
                    category="related_party_transaction",
                    severity=ev.severity,
                    title="Material related-party exposure",
                    detail=f"{ev.headline} [{ev.span_id}]",
                    metric_value=None,
                    source_doc_id=ev.source_doc_id,
                    span_id=ev.span_id,
                    trust_tier=ev.trust_tier,
                    published_at=ev.published_at,
                )
            )
        elif ev.event_type in ("regulatory_action", "guidance_revision"):
            flags.append(
                RedFlagItem(
                    flag_id=f"RF_{ev.event_id}",
                    asset_id=asset_id,
                    category="accounting_or_regulatory_change",
                    severity=ev.severity,
                    title="Accounting or regulatory notice",
                    detail=f"{ev.headline} [{ev.span_id}]",
                    metric_value=None,
                    source_doc_id=ev.source_doc_id,
                    span_id=ev.span_id,
                    trust_tier=ev.trust_tier,
                    published_at=ev.published_at,
                )
            )

    # 4. CFO vs PAT divergence (< 0.65 ratio)
    fund = data_store.get_fundamentals(asset_id, as_of=as_of_dt)
    if fund:
        latest_q = fund[-1]
        try:
            cfo_pat = compute_ratio(
                fact_store,
                asset_id,
                "cfo_cr",
                "pat_cr",
                "cfo_pat_ratio",
                latest_q.period,
                as_of=as_of_dt,
            )
            if cfo_pat.value < 0.65:
                cfo_fact = fact_store.resolve_fact(asset_id, "cfo_cr", latest_q.period, as_of=as_of_dt)
                flags.append(
                    RedFlagItem(
                        flag_id=f"RF_CFOPAT_{asset_id}_{latest_q.period}",
                        asset_id=asset_id,
                        category="cfo_pat_divergence",
                        severity="high" if cfo_pat.value < 0.50 else "medium",
                        title="Operating cash flow lags reported PAT",
                        detail=(
                            f"CFO/PAT ratio in {latest_q.period} is {cfo_pat.value:.2f}x "
                            f"(below 0.65x threshold) [{cfo_pat.input_span_ids[0]}]."
                        ),
                        metric_value=cfo_pat.value,
                        source_doc_id=cfo_fact.source_doc_id if cfo_fact else latest_q.source_doc_id,
                        span_id=cfo_pat.input_span_ids[0],
                        trust_tier=cfo_pat.min_trust_tier,
                        published_at=latest_q.published_at,
                    )
                )
        except (ValueError, ZeroDivisionError):
            pass

    return flags


def run_fundamentals_agent(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    verifier: ClaimVerifier,
    asset_id: str,
    *,
    as_of: datetime | str,
) -> list[SpecialistFinding]:
    """Emit tool-computed revenue, margin, and cash-conversion findings."""
    as_of_dt = parse_ist_datetime(as_of)
    fund = data_store.get_fundamentals(asset_id, as_of=as_of_dt)
    if not fund:
        return []
    latest = fund[-1]
    findings: list[SpecialistFinding] = []

    try:
        yoy = compute_yoy_growth_pct(fact_store, asset_id, "revenue_cr", latest.period, as_of=as_of_dt)
        pol: Literal["positive", "negative", "neutral"] = "positive" if yoy.value >= 0 else "negative"
        verb = "grew" if yoy.value >= 0 else "declined"
        claim = ClaimInput(
            claim_id=f"FND_YOY_{asset_id}_{latest.period}",
            asset_id=asset_id,
            text=(
                f"{asset_id} {latest.period} revenue {verb} {yoy.value:.2f}% YoY "
                f"to INR {latest.revenue_cr:.2f} Cr [{yoy.input_span_ids[0]}]."
            ),
            cited_span_ids=yoy.input_span_ids,
            metric="revenue_cr",
            period=latest.period,
            calculation_kind="yoy_growth_pct",
            claimed_value=yoy.value,
            polarity=pol,
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        findings.append(
            SpecialistFinding(
                agent_name="FundamentalsAgent",
                asset_id=asset_id,
                stance="bullish" if yoy.value >= 10.0 else ("bearish" if yoy.value < 0.0 else "neutral"),
                claim=claim,
                verification=ver,
            )
        )
    except (ValueError, ZeroDivisionError):
        pass

    try:
        margin = compute_margin_pct(fact_store, asset_id, "ebitda_cr", latest.period, as_of=as_of_dt)
        claim = ClaimInput(
            claim_id=f"FND_MRG_{asset_id}_{latest.period}",
            asset_id=asset_id,
            text=(
                f"{asset_id} {latest.period} EBITDA margin was {margin.value:.2f}% "
                f"[{margin.input_span_ids[0]}]."
            ),
            cited_span_ids=margin.input_span_ids,
            metric="ebitda_cr",
            period=latest.period,
            calculation_kind="margin_pct",
            claimed_value=margin.value,
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        findings.append(
            SpecialistFinding(
                agent_name="FundamentalsAgent",
                asset_id=asset_id,
                stance="bullish" if margin.value >= 20.0 else "neutral",
                claim=claim,
                verification=ver,
            )
        )
    except (ValueError, ZeroDivisionError):
        pass

    try:
        cfo_pat = compute_ratio(
            fact_store, asset_id, "cfo_cr", "pat_cr", "cfo_pat_ratio", latest.period, as_of=as_of_dt
        )
        claim = ClaimInput(
            claim_id=f"FND_CFO_{asset_id}_{latest.period}",
            asset_id=asset_id,
            text=(
                f"{asset_id} {latest.period} CFO/PAT cash conversion ratio was {cfo_pat.value:.2f} "
                f"[{cfo_pat.input_span_ids[0]}]."
            ),
            cited_span_ids=cfo_pat.input_span_ids,
            metric="cfo_cr",
            period=latest.period,
            calculation_kind="cfo_pat_ratio",
            claimed_value=cfo_pat.value,
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        cfo_stance: Literal["bullish", "bearish", "neutral"] = (
            "bullish" if cfo_pat.value >= 0.9 else ("bearish" if cfo_pat.value < 0.65 else "neutral")
        )
        findings.append(
            SpecialistFinding(
                agent_name="FundamentalsAgent",
                asset_id=asset_id,
                stance=cfo_stance,
                claim=claim,
                verification=ver,
            )
        )
    except (ValueError, ZeroDivisionError):
        pass

    return findings


def run_governance_agent(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    verifier: ClaimVerifier,
    asset_id: str,
    *,
    as_of: datetime | str,
) -> list[SpecialistFinding]:
    """Convert red-flag scan items into verified GovernanceAgent findings."""
    as_of_dt = parse_ist_datetime(as_of)
    flags = scan_red_flags(data_store, fact_store, asset_id, as_of=as_of_dt)
    findings: list[SpecialistFinding] = []
    for idx, rf in enumerate(flags, start=1):
        claim = ClaimInput(
            claim_id=f"GOV_{idx}_{asset_id}",
            asset_id=asset_id,
            text=rf.detail,
            cited_span_ids=[rf.span_id],
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        findings.append(
            SpecialistFinding(
                agent_name="GovernanceAgent",
                asset_id=asset_id,
                stance="bearish",
                claim=claim,
                verification=ver,
            )
        )
    return findings


def run_events_agent(
    data_store: PointInTimeDataStore,
    verifier: ClaimVerifier,
    asset_id: str,
    *,
    as_of: datetime | str,
) -> list[SpecialistFinding]:
    """Summarize Tier 1-3 asset/sector events visible at as_of."""
    as_of_dt = parse_ist_datetime(as_of)
    asset = data_store.get_asset(asset_id, as_of=as_of_dt)
    events = data_store.get_events(as_of=as_of_dt)
    relevant = [
        e for e in events if e.asset_id == asset_id or (e.asset_id is None and e.sector == asset.sector)
    ]
    findings: list[SpecialistFinding] = []
    for ev in relevant:
        claim = ClaimInput(
            claim_id=f"EVT_{ev.event_id}",
            asset_id=asset_id,
            text=f"{ev.headline} [{ev.span_id}]",
            cited_span_ids=[ev.span_id],
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        findings.append(
            SpecialistFinding(
                agent_name="EventsNewsAgent",
                asset_id=asset_id,
                stance="bearish" if ev.severity in ("high", "critical") else "neutral",
                claim=claim,
                verification=ver,
            )
        )
    return findings


def run_valuation_agent(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    verifier: ClaimVerifier,
    asset_id: str,
    *,
    as_of: datetime | str,
) -> list[SpecialistFinding]:
    """Compute TTM P/E and Debt/Equity valuation checks strictly in code."""
    as_of_dt = parse_ist_datetime(as_of)
    fund = data_store.get_fundamentals(asset_id, as_of=as_of_dt)
    if not fund:
        return []
    latest = fund[-1]
    findings: list[SpecialistFinding] = []

    try:
        pe = compute_pe_ratio(fact_store, data_store, asset_id, as_of=as_of_dt)
        claim = ClaimInput(
            claim_id=f"VAL_PE_{asset_id}_{latest.period}",
            asset_id=asset_id,
            text=(
                f"{asset_id} trailing 12M P/E ratio at {as_of_dt.date().isoformat()} "
                f"was {pe.value:.2f} [{pe.input_span_ids[-1]}]."
            ),
            cited_span_ids=pe.input_span_ids,
            metric="eps_inr",
            period=latest.period,
            calculation_kind="pe_ttm",
            claimed_value=pe.value,
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        stance = "bearish" if pe.value > 40.0 else ("bullish" if pe.value < 18.0 else "neutral")
        findings.append(
            SpecialistFinding(
                agent_name="ValuationAgent",
                asset_id=asset_id,
                stance=stance,
                claim=claim,
                verification=ver,
            )
        )
    except (ValueError, ZeroDivisionError):
        pass

    try:
        de = compute_ratio(
            fact_store,
            asset_id,
            "total_debt_cr",
            "equity_cr",
            "debt_to_equity",
            latest.period,
            as_of=as_of_dt,
        )
        claim = ClaimInput(
            claim_id=f"VAL_DE_{asset_id}_{latest.period}",
            asset_id=asset_id,
            text=(
                f"{asset_id} {latest.period} debt-to-equity ratio was {de.value:.2f} "
                f"[{de.input_span_ids[0]}]."
            ),
            cited_span_ids=de.input_span_ids,
            metric="total_debt_cr",
            period=latest.period,
            calculation_kind="debt_to_equity",
            claimed_value=de.value,
        )
        ver = verifier.verify(claim, as_of=as_of_dt)
        findings.append(
            SpecialistFinding(
                agent_name="ValuationAgent",
                asset_id=asset_id,
                stance="bearish" if de.value > 1.5 else "neutral",
                claim=claim,
                verification=ver,
            )
        )
    except (ValueError, ZeroDivisionError):
        pass

    return findings
