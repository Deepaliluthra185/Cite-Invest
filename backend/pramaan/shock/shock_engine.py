"""Deterministic market shock path: incremental ingest, exposure filter, uncertainty widening, de-risk."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.schema import AssetProfile, TrustTier
from pramaan.forecasting.model import ForecastOutput
from pramaan.portfolio.engine import (
    AssetSignalInput,
    PortfolioAllocation,
    RiskLimits,
    allocate_portfolio,
)
from pramaan.security.leak_guard import assert_text_is_anonymised
from pramaan.security.sanitizer import sanitize_untrusted_text

ShockClass = Literal[
    "supply_shock",
    "credit_governance",
    "regulatory_action",
    "macro_rate",
    "earnings_shock",
]

# Deterministic sector contagion / exposure dependency graph.
SECTOR_EXPOSURE_MAP: dict[str, tuple[str, ...]] = {
    "Energy & Refining": ("Energy & Refining", "Engineering & Infra", "Automobiles", "Specialty Coatings"),
    "Private Banking": ("Private Banking", "Public Banking"),
    "Public Banking": ("Public Banking", "Private Banking"),
    "IT Services": ("IT Services",),
    "Consumer Staples": ("Consumer Staples",),
    "Engineering & Infra": ("Engineering & Infra", "Automobiles"),
    "Telecom": ("Telecom",),
    "Specialty Coatings": ("Specialty Coatings",),
    "Automobiles": ("Automobiles", "Engineering & Infra"),
}


class ShockIngestEvent(BaseModel):
    """Incremental shock alert arriving in the live Market Shock round."""

    model_config = ConfigDict(frozen=True)

    event_id: str
    asset_id: str | None = None
    sector: str | None = None
    headline: str
    published_at: datetime
    trust_tier: TrustTier = TrustTier.REPUTED_MEDIA
    magnitude_pct: float | None = None


class ClassifiedShock(BaseModel):
    """Deterministic classification and severity parameters for a shock event."""

    model_config = ConfigDict(frozen=True)

    event_id: str
    shock_class: ShockClass
    severity_score: float
    exposed_sectors: list[str]
    uncertainty_bump: float
    breaches_derisk_threshold: bool
    position_haircut: float
    sanitized_headline: str
    injection_detected: bool


class ExposedAssetShockDelta(BaseModel):
    """Pre-shock vs. post-shock state for one exposed asset."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    sector: str
    pre_uncertainty_hw: float | None
    post_uncertainty_hw: float | None
    pre_weight: float
    post_weight: float
    derisk_action: str


class ShockReactionResult(BaseModel):
    """Complete shock path response with targeted re-run scope and end-to-end latency."""

    model_config = ConfigDict(frozen=True)

    classified_shock: ClassifiedShock
    exposed_asset_ids: list[str]
    untouched_asset_ids: list[str]
    asset_deltas: list[ExposedAssetShockDelta]
    pre_allocation: PortfolioAllocation
    post_allocation: PortfolioAllocation
    cash_weight_delta: float
    deterministic_no_llm_fallback: bool
    latency_ms: float


def classify_shock_event(event: ShockIngestEvent) -> ClassifiedShock:
    """Classify shock event deterministically with zero LLM dependency."""
    san = sanitize_untrusted_text(event.headline)
    assert_text_is_anonymised(san.sanitized_text, context=f"shock:{event.event_id}")
    lower = san.sanitized_text.lower()

    if any(k in lower for k in ("crude", "feedstock", "supply", "transit", "commodity", "freight")):
        s_class: ShockClass = "supply_shock"
        base_sev = 0.65
    elif any(k in lower for k in ("auditor", "pledge", "default", "fraud", "insolvency", "resign")):
        s_class = "credit_governance"
        base_sev = 0.80
    elif any(k in lower for k in ("sebi", "rbi", "penalty", "ban", "regulatory", "tariff")):
        s_class = "regulatory_action"
        base_sev = 0.70
    elif any(k in lower for k in ("rate hike", "repo", "yield", "inflation", "fx", "rupee")):
        s_class = "macro_rate"
        base_sev = 0.55
    else:
        s_class = "earnings_shock"
        base_sev = 0.50

    mag_boost = 0.0
    if event.magnitude_pct is not None:
        mag_boost = min(0.30, abs(event.magnitude_pct) / 100.0)
    tier_boost = 0.10 if int(event.trust_tier) <= 2 else 0.0
    severity = round(min(1.0, base_sev + mag_boost + tier_boost), 4)

    if event.sector:
        exposed_sectors = list(SECTOR_EXPOSURE_MAP.get(event.sector, (event.sector,)))
    elif s_class == "macro_rate":
        exposed_sectors = ["Private Banking", "Public Banking", "Automobiles", "Engineering & Infra"]
    else:
        exposed_sectors = []

    uncertainty_bump = round(0.08 + 0.22 * severity, 4)
    breaches = severity >= 0.55
    if severity >= 0.80:
        haircut = 0.0  # Full auto de-risk to cash
    elif severity >= 0.55:
        haircut = 0.35  # Auto de-risk 65% reduction
    else:
        haircut = 0.75

    return ClassifiedShock(
        event_id=event.event_id,
        shock_class=s_class,
        severity_score=severity,
        exposed_sectors=exposed_sectors,
        uncertainty_bump=uncertainty_bump,
        breaches_derisk_threshold=breaches,
        position_haircut=haircut,
        sanitized_headline=san.sanitized_text,
        injection_detected=san.injection_detected,
    )


def find_exposed_assets(
    event: ShockIngestEvent,
    classified: ClassifiedShock,
    assets: list[AssetProfile],
) -> tuple[list[str], list[str]]:
    """Partition assets into exposed (targeted re-run) vs. untouched."""
    exposed: list[str] = []
    untouched: list[str] = []
    sec_set = set(classified.exposed_sectors)
    for a in sorted(assets, key=lambda x: x.asset_id):
        if (event.asset_id is not None and a.asset_id == event.asset_id) or (a.sector in sec_set):
            exposed.append(a.asset_id)
        else:
            untouched.append(a.asset_id)
    return exposed, untouched


def process_market_shock(
    event: ShockIngestEvent,
    *,
    assets: list[AssetProfile],
    pre_signals: list[AssetSignalInput],
    as_of: datetime | str,
    limits: RiskLimits | None = None,
    current_drawdown: float = 0.0,
) -> ShockReactionResult:
    """Ingest shock, re-run ONLY exposed names, widen uncertainty, and auto de-risk."""
    t0 = time.perf_counter()
    as_of_dt = parse_ist_datetime(as_of)
    cfg = limits or RiskLimits()

    pre_alloc = allocate_portfolio(
        pre_signals, as_of=as_of_dt, limits=cfg, current_drawdown=current_drawdown
    )
    pre_weights = {p.asset_id: p.weight for p in pre_alloc.positions}

    classified = classify_shock_event(event)
    exposed_ids, untouched_ids = find_exposed_assets(event, classified, assets)
    exposed_set = set(exposed_ids)

    post_signals: list[AssetSignalInput] = []
    for sig in pre_signals:
        if sig.asset_id not in exposed_set:
            # Untouched assets pass straight through without recomputation.
            post_signals.append(sig)
            continue

        # Re-run ONLY exposed asset: widen uncertainty and apply auto de-risking on threshold breach.
        fc = sig.forecast
        old_hw = fc.uncertainty_halfwidth or 0.10
        new_hw = round(min(0.45, old_hw + classified.uncertainty_bump), 4)
        derisk_haircut = classified.position_haircut
        if new_hw >= 0.35 and not fc.abstained:
            derisk_haircut = 0.0  # Uncertainty breach -> full exit to cash

        widened_fc = ForecastOutput(
            forecast_id=f"{fc.forecast_id}_SHOCK",
            asset_id=fc.asset_id,
            target=fc.target,
            as_of=as_of_dt,
            target_period=fc.target_period,
            abstained=fc.abstained,
            abstain_reason=fc.abstain_reason,
            probability=fc.probability,
            raw_probability=fc.raw_probability,
            base_rate=fc.base_rate,
            uncertainty_halfwidth=new_hw,
            model_used=fc.model_used,
            calibration_method=fc.calibration_method,
            blend_kept=fc.blend_kept,
            backtest_brier_stats=fc.backtest_brier_stats,
            backtest_brier_baseline=fc.backtest_brier_baseline,
            backtest_brier_blended=fc.backtest_brier_blended,
            n_train_examples=fc.n_train_examples,
            evidence_span_ids=fc.evidence_span_ids,
        )
        post_signals.append(
            AssetSignalInput(
                asset_id=sig.asset_id,
                sector=sig.sector,
                forecast=widened_fc,
                realized_ann_vol=round(sig.realized_ann_vol * (1.0 + 0.4 * classified.severity_score), 6),
                red_flags=sig.red_flags,
                shock_haircut=min(sig.shock_haircut, derisk_haircut),
            )
        )

    post_alloc = allocate_portfolio(
        post_signals, as_of=as_of_dt, limits=cfg, current_drawdown=current_drawdown
    )
    post_weights = {p.asset_id: p.weight for p in post_alloc.positions}

    pre_sig_map = {s.asset_id: s for s in pre_signals}
    post_sig_map = {s.asset_id: s for s in post_signals}
    deltas: list[ExposedAssetShockDelta] = []
    for aid in exposed_ids:
        pre_s = pre_sig_map[aid]
        post_s = post_sig_map[aid]
        w_pre = pre_weights.get(aid, 0.0)
        w_post = post_weights.get(aid, 0.0)
        if w_post == 0.0 and w_pre > 0.0:
            action = "auto_exited_to_cash"
        elif w_post < w_pre:
            action = "auto_derisked_reduced"
        elif w_pre == 0.0:
            action = "already_in_cash"
        else:
            action = "uncertainty_widened_unchanged"
        deltas.append(
            ExposedAssetShockDelta(
                asset_id=aid,
                sector=pre_s.sector,
                pre_uncertainty_hw=pre_s.forecast.uncertainty_halfwidth,
                post_uncertainty_hw=post_s.forecast.uncertainty_halfwidth,
                pre_weight=w_pre,
                post_weight=w_post,
                derisk_action=action,
            )
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return ShockReactionResult(
        classified_shock=classified,
        exposed_asset_ids=exposed_ids,
        untouched_asset_ids=untouched_ids,
        asset_deltas=deltas,
        pre_allocation=pre_alloc,
        post_allocation=post_alloc,
        cash_weight_delta=round(post_alloc.cash_weight - pre_alloc.cash_weight, 6),
        deterministic_no_llm_fallback=True,
        latency_ms=elapsed_ms,
    )
