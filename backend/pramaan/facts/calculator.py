"""Deterministic code-only financial calculations with full fact provenance."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.data.schema import TrustTier
from pramaan.facts.store import FactRecord, FactStore


class CalculationResult(BaseModel):
    """Exact code-computed metric with traceable input facts and spans."""

    model_config = ConfigDict(frozen=True)

    metric: str
    company_id: str
    period: str
    value: float
    unit: str
    formula: str
    input_fact_ids: list[str]
    input_span_ids: list[str]
    min_trust_tier: TrustTier


def _prev_yoy_period(period: str) -> str:
    """Convert e.g. FY26_Q4 -> FY25_Q4."""
    fy_part, q_part = period.split("_", maxsplit=1)
    fy_num = int(fy_part.replace("FY", ""))
    return f"FY{fy_num - 1:02d}_{q_part}"


def _prev_qoq_period(period: str) -> str:
    """Convert e.g. FY26_Q1 -> FY25_Q4."""
    fy_part, q_part = period.split("_", maxsplit=1)
    fy_num = int(fy_part.replace("FY", ""))
    q_num = int(q_part.replace("Q", ""))
    if q_num == 1:
        return f"FY{fy_num - 1:02d}_Q4"
    return f"FY{fy_num:02d}_Q{q_num - 1}"


def _build_result(
    metric: str,
    company_id: str,
    period: str,
    value: float,
    unit: str,
    formula: str,
    facts: list[FactRecord],
) -> CalculationResult:
    worst_tier = TrustTier(max(int(f.trust_tier) for f in facts))
    return CalculationResult(
        metric=metric,
        company_id=company_id,
        period=period,
        value=round(value, 4),
        unit=unit,
        formula=formula,
        input_fact_ids=[f.fact_id for f in facts],
        input_span_ids=list(dict.fromkeys(f.span_id for f in facts)),
        min_trust_tier=worst_tier,
    )


def compute_yoy_growth_pct(
    fact_store: FactStore,
    company_id: str,
    metric: str,
    period: str,
    *,
    as_of: datetime | str,
) -> CalculationResult:
    """Compute YoY growth (%) = ((curr - prev_yr) / abs(prev_yr)) * 100."""
    prev_period = _prev_yoy_period(period)
    curr = fact_store.resolve_fact(company_id, metric, period, as_of=as_of)
    prev = fact_store.resolve_fact(company_id, metric, prev_period, as_of=as_of)
    if curr is None or prev is None:
        raise ValueError(f"Missing facts for YoY {metric} on {company_id} {period} vs {prev_period}")
    if abs(prev.value) < 1e-9:
        raise ZeroDivisionError(f"Zero base value for {metric} in {prev_period}")
    pct = ((curr.value - prev.value) / abs(prev.value)) * 100.0
    return _build_result(
        metric=f"{metric}_yoy_pct",
        company_id=company_id,
        period=period,
        value=pct,
        unit="PCT",
        formula=f"({curr.value} - {prev.value}) / abs({prev.value}) * 100",
        facts=[curr, prev],
    )


def compute_qoq_growth_pct(
    fact_store: FactStore,
    company_id: str,
    metric: str,
    period: str,
    *,
    as_of: datetime | str,
) -> CalculationResult:
    """Compute QoQ growth (%) = ((curr - prev_q) / abs(prev_q)) * 100."""
    prev_period = _prev_qoq_period(period)
    curr = fact_store.resolve_fact(company_id, metric, period, as_of=as_of)
    prev = fact_store.resolve_fact(company_id, metric, prev_period, as_of=as_of)
    if curr is None or prev is None:
        raise ValueError(f"Missing facts for QoQ {metric} on {company_id} {period} vs {prev_period}")
    if abs(prev.value) < 1e-9:
        raise ZeroDivisionError(f"Zero base value for {metric} in {prev_period}")
    pct = ((curr.value - prev.value) / abs(prev.value)) * 100.0
    return _build_result(
        metric=f"{metric}_qoq_pct",
        company_id=company_id,
        period=period,
        value=pct,
        unit="PCT",
        formula=f"({curr.value} - {prev.value}) / abs({prev.value}) * 100",
        facts=[curr, prev],
    )


def compute_margin_pct(
    fact_store: FactStore,
    company_id: str,
    numerator_metric: str,
    period: str,
    *,
    as_of: datetime | str,
) -> CalculationResult:
    """Compute margin (%) = (numerator / revenue_cr) * 100."""
    num = fact_store.resolve_fact(company_id, numerator_metric, period, as_of=as_of)
    rev = fact_store.resolve_fact(company_id, "revenue_cr", period, as_of=as_of)
    if num is None or rev is None:
        raise ValueError(f"Missing {numerator_metric} or revenue_cr for {company_id} {period}")
    if abs(rev.value) < 1e-9:
        raise ZeroDivisionError(f"Zero revenue in {period}")
    margin = (num.value / rev.value) * 100.0
    return _build_result(
        metric=f"{numerator_metric}_margin_pct",
        company_id=company_id,
        period=period,
        value=margin,
        unit="PCT",
        formula=f"({num.value} / {rev.value}) * 100",
        facts=[num, rev],
    )


def compute_ratio(
    fact_store: FactStore,
    company_id: str,
    numerator_metric: str,
    denominator_metric: str,
    ratio_name: str,
    period: str,
    *,
    as_of: datetime | str,
) -> CalculationResult:
    """Compute dimensionless ratio (e.g., cfo_pat_ratio, debt_to_equity)."""
    num = fact_store.resolve_fact(company_id, numerator_metric, period, as_of=as_of)
    den = fact_store.resolve_fact(company_id, denominator_metric, period, as_of=as_of)
    if num is None or den is None:
        raise ValueError(f"Missing {numerator_metric} or {denominator_metric} for {company_id} {period}")
    if abs(den.value) < 1e-9:
        raise ZeroDivisionError(f"Zero {denominator_metric} in {period}")
    val = num.value / den.value
    return _build_result(
        metric=ratio_name,
        company_id=company_id,
        period=period,
        value=val,
        unit="RATIO",
        formula=f"{num.value} / {den.value}",
        facts=[num, den],
    )


def compute_pe_ratio(
    fact_store: FactStore,
    data_store: PointInTimeDataStore,
    company_id: str,
    *,
    as_of: datetime | str,
) -> CalculationResult:
    """Compute trailing 12M P/E ratio using latest close <= as_of and last 4 quarters EPS <= as_of."""
    as_of_dt = parse_ist_datetime(as_of)
    eps_series = fact_store.get_metric_series(company_id, "eps_inr", as_of=as_of_dt)
    if len(eps_series) < 4:
        raise ValueError(f"Need at least 4 quarters of EPS for TTM P/E on {company_id}")
    last_four = eps_series[-4:]
    ttm_eps = sum(f.value for f in last_four)
    if ttm_eps <= 1e-6:
        raise ZeroDivisionError(f"Non-positive TTM EPS ({ttm_eps:.2f}) for {company_id}")

    prices = data_store.get_prices(company_id, as_of=as_of_dt)
    if not prices:
        raise ValueError(f"No price bars available for {company_id} at {as_of_dt.isoformat()}")
    latest_px = prices[-1]
    pe = latest_px.close / ttm_eps
    return _build_result(
        metric="pe_ttm",
        company_id=company_id,
        period=last_four[-1].period,
        value=pe,
        unit="MULTIPLE",
        formula=f"{latest_px.close} / ({' + '.join(str(f.value) for f in last_four)})",
        facts=last_four,
    )
