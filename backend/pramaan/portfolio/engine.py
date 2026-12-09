"""Deterministic rule-based portfolio allocator with fractional Kelly and risk controls."""

from __future__ import annotations

from datetime import datetime

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from pramaan.agents.specialists import RedFlagItem
from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.forecasting.model import ForecastOutput
from pramaan.portfolio.costs import TransactionCostModel


class RiskLimits(BaseModel):
    """Hard risk governance parameters (no LLM may override these limits)."""

    model_config = ConfigDict(frozen=True)

    kelly_fraction: float = Field(default=0.25, gt=0.0, le=0.25)
    min_edge_probability: float = Field(default=0.53, ge=0.50, le=0.90)
    max_position_weight: float = Field(default=0.15, gt=0.0, le=0.50)
    max_sector_weight: float = Field(default=0.30, gt=0.0, le=1.0)
    max_gross_exposure: float = Field(default=0.85, gt=0.0, le=1.0)
    target_asset_ann_vol: float = Field(default=0.22, gt=0.0, le=1.0)
    target_portfolio_ann_vol: float = Field(default=0.12, gt=0.0, le=0.50)
    soft_drawdown_trigger: float = Field(default=-0.06, lt=0.0)
    hard_circuit_breaker_drawdown: float = Field(default=-0.10, lt=0.0)


class AssetSignalInput(BaseModel):
    """Verified forecast + risk input for one asset at rebalance time."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    sector: str
    forecast: ForecastOutput
    realized_ann_vol: float = Field(gt=0.0)
    red_flags: list[RedFlagItem] = Field(default_factory=list)
    shock_haircut: float = Field(default=1.0, ge=0.0, le=1.0)


class PortfolioPosition(BaseModel):
    """Single portfolio position (or cash-parked exclusion) with full provenance."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    sector: str
    weight: float
    forecast_id: str
    calibrated_probability: float | None
    uncertainty_halfwidth: float | None
    raw_kelly_weight: float
    vol_adjusted_weight: float
    capped_weight: float
    red_flag_count: int
    exclusion_or_cap_reason: str | None
    evidence_span_ids: list[str]


class PortfolioAllocation(BaseModel):
    """Rule-based portfolio state (cash by default unless evidence-backed edge passes all limits)."""

    model_config = ConfigDict(frozen=True)

    as_of: datetime
    positions: list[PortfolioPosition]
    cash_weight: float
    gross_exposure: float
    estimated_portfolio_ann_vol: float
    current_drawdown: float
    circuit_breaker_triggered: bool
    soft_throttle_active: bool
    sector_exposures: dict[str, float]
    limits: RiskLimits


def compute_realized_ann_vol(
    store: PointInTimeDataStore,
    asset_id: str,
    *,
    as_of: datetime | str,
    lookback_days: int = 20,
    floor_vol: float = 0.12,
) -> float:
    """Compute annualized realized volatility strictly from prices <= as_of."""
    bars = store.get_prices(asset_id, as_of=as_of)
    if len(bars) < max(5, lookback_days + 1):
        return max(floor_vol, 0.25)
    closes = np.array([b.close for b in bars[-(lookback_days + 1):]], dtype=float)
    rets = np.diff(closes) / closes[:-1]
    ann = float(np.std(rets, ddof=1) * np.sqrt(252.0))
    return max(floor_vol, round(ann, 6))


def allocate_portfolio(
    signals: list[AssetSignalInput],
    *,
    as_of: datetime | str,
    limits: RiskLimits | None = None,
    current_drawdown: float = 0.0,
) -> PortfolioAllocation:
    """Build a strictly rule-based fractional-Kelly portfolio (cash by default)."""
    as_of_dt = parse_ist_datetime(as_of)
    cfg = limits or RiskLimits()

    hard_break = current_drawdown <= cfg.hard_circuit_breaker_drawdown
    soft_throttle = (not hard_break) and (current_drawdown <= cfg.soft_drawdown_trigger)

    # First pass: compute fractional Kelly & per-asset vol scaling, enforcing abstention/red-flag gates.
    provisional: list[dict[str, object]] = []
    for sig in sorted(signals, key=lambda s: s.asset_id):
        fc = sig.forecast
        has_critical_rf = any(rf.severity == "critical" for rf in sig.red_flags)
        high_rf_count = sum(1 for rf in sig.red_flags if rf.severity in ("high", "critical"))

        reason: str | None = None
        raw_kelly = 0.0
        vol_adj = 0.0

        if hard_break:
            reason = f"hard_circuit_breaker_drawdown:{current_drawdown:.4f}"
        elif fc.abstained or fc.probability is None:
            reason = f"forecast_abstained:{fc.abstain_reason}"
        elif not fc.evidence_span_ids:
            reason = "missing_evidence_span_ids"
        elif has_critical_rf:
            reason = "excluded_critical_governance_red_flag"
        elif sig.shock_haircut <= 0.0:
            reason = "shock_auto_derisk_zero_allocation"
        else:
            hw = fc.uncertainty_halfwidth or 0.0
            # Conservative uncertainty-adjusted probability (shrunk halfwidth penalty).
            p_eff = max(0.0, fc.probability - 0.5 * hw)
            if p_eff <= cfg.min_edge_probability:
                reason = f"insufficient_edge_after_uncertainty:{p_eff:.4f}<={cfg.min_edge_probability:.4f}"
            else:
                # Symmetric binary Kelly edge f* = 2p - 1, scaled by fractional Kelly <= 0.25.
                full_kelly = 2.0 * p_eff - 1.0
                raw_kelly = min(0.25, cfg.kelly_fraction * full_kelly)
                vol_scaler = min(1.0, cfg.target_asset_ann_vol / max(0.05, sig.realized_ann_vol))
                rf_penalty = 0.5 if high_rf_count > 0 else 1.0
                vol_adj = raw_kelly * vol_scaler * rf_penalty * sig.shock_haircut
                if high_rf_count > 0:
                    reason = f"halved_due_to_{high_rf_count}_high_red_flag"

        provisional.append(
            {
                "sig": sig,
                "raw_kelly": round(raw_kelly, 6),
                "vol_adj": round(vol_adj, 6),
                "weight": min(cfg.max_position_weight, vol_adj),
                "reason": reason,
            }
        )

    # Enforce per-sector exposure caps proportionally.
    sector_totals: dict[str, float] = {}
    for row in provisional:
        sec = row["sig"].sector  # type: ignore[attr-defined]
        sector_totals[sec] = sector_totals.get(sec, 0.0) + float(row["weight"])  # type: ignore[arg-type]

    for row in provisional:
        sec = row["sig"].sector  # type: ignore[attr-defined]
        sec_sum = sector_totals[sec]
        if sec_sum > cfg.max_sector_weight and sec_sum > 0:
            scale = cfg.max_sector_weight / sec_sum
            row["weight"] = float(row["weight"]) * scale  # type: ignore[arg-type]
            if row["reason"] is None:
                row["reason"] = f"sector_cap_scaled:{sec}"

    # Enforce portfolio volatility targeting (conservative diagonal/correlated approximation: rho=0.35).
    weights_arr = np.array([float(r["weight"]) for r in provisional], dtype=float)  # type: ignore[arg-type]
    vols_arr = np.array(
        [r["sig"].realized_ann_vol for r in provisional], dtype=float  # type: ignore[attr-defined]
    )
    if np.sum(weights_arr) > 0:
        wv = weights_arr * vols_arr
        rho = 0.35
        port_var = float((1.0 - rho) * np.sum(wv**2) + rho * (np.sum(wv) ** 2))
        est_vol = float(np.sqrt(max(0.0, port_var)))
        if est_vol > cfg.target_portfolio_ann_vol:
            vol_scale = cfg.target_portfolio_ann_vol / est_vol
            weights_arr = weights_arr * vol_scale
            for i, row in enumerate(provisional):
                row["weight"] = float(weights_arr[i])
                if row["reason"] is None:
                    row["reason"] = "portfolio_vol_target_scaled"

    # Enforce soft drawdown throttle & gross exposure cap.
    effective_gross_cap = cfg.max_gross_exposure * (0.5 if soft_throttle else 1.0)
    gross = float(np.sum(weights_arr))
    if gross > effective_gross_cap and gross > 0:
        g_scale = effective_gross_cap / gross
        weights_arr = weights_arr * g_scale
        for i, row in enumerate(provisional):
            row["weight"] = float(weights_arr[i])

    # Finalize positions and compute post-cap stats.
    positions: list[PortfolioPosition] = []
    final_sector_exp: dict[str, float] = {}
    for i, row in enumerate(provisional):
        sig: AssetSignalInput = row["sig"]  # type: ignore[assignment]
        w = round(float(weights_arr[i]), 6)
        if w > 0:
            final_sector_exp[sig.sector] = round(final_sector_exp.get(sig.sector, 0.0) + w, 6)
        positions.append(
            PortfolioPosition(
                asset_id=sig.asset_id,
                sector=sig.sector,
                weight=w,
                forecast_id=sig.forecast.forecast_id,
                calibrated_probability=sig.forecast.probability,
                uncertainty_halfwidth=sig.forecast.uncertainty_halfwidth,
                raw_kelly_weight=float(row["raw_kelly"]),  # type: ignore[arg-type]
                vol_adjusted_weight=float(row["vol_adj"]),  # type: ignore[arg-type]
                capped_weight=w,
                red_flag_count=len(sig.red_flags),
                exclusion_or_cap_reason=row["reason"],  # type: ignore[arg-type]
                evidence_span_ids=list(sig.forecast.evidence_span_ids[:5]) if w > 0 else [],
            )
        )

    final_gross = round(sum(p.weight for p in positions), 6)
    cash_w = round(max(0.0, 1.0 - final_gross), 6)
    wv_final = np.array([p.weight for p in positions], dtype=float) * vols_arr
    est_port_vol = (
        round(float(np.sqrt((1.0 - 0.35) * np.sum(wv_final**2) + 0.35 * (np.sum(wv_final) ** 2))), 6)
        if final_gross > 0
        else 0.0
    )

    return PortfolioAllocation(
        as_of=as_of_dt,
        positions=positions,
        cash_weight=cash_w,
        gross_exposure=final_gross,
        estimated_portfolio_ann_vol=est_port_vol,
        current_drawdown=round(current_drawdown, 6),
        circuit_breaker_triggered=hard_break,
        soft_throttle_active=soft_throttle,
        sector_exposures=final_sector_exp,
        limits=cfg,
    )


def compute_rebalance_cost_fraction(
    prev_weights: dict[str, float],
    next_allocation: PortfolioAllocation,
    cost_model: TransactionCostModel | None = None,
) -> tuple[float, float]:
    """Return (one_way_turnover, cost_fraction_of_nav) between previous and target weights."""
    cm = cost_model or TransactionCostModel()
    next_map = {p.asset_id: p.weight for p in next_allocation.positions}
    all_ids = set(prev_weights) | set(next_map)
    l1_diff = sum(abs(next_map.get(aid, 0.0) - prev_weights.get(aid, 0.0)) for aid in all_ids)
    one_way_turnover = 0.5 * l1_diff
    return round(one_way_turnover, 6), round(cm.compute_cost_fraction(one_way_turnover), 6)
