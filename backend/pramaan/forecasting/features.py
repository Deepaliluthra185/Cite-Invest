"""Point-in-time feature extraction for statistical forecasting."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore

STAT_FEATURE_NAMES: tuple[str, ...] = (
    "rev_yoy",
    "rev_qoq",
    "ebitda_margin",
    "pat_margin",
    "cfo_pat_ratio",
    "debt_to_equity",
    "ret_20d",
    "ret_60d",
    "vol_20d",
    "excess_ret_20d",
    "promoter_pledge_pct",
    "pledge_delta_qoq",
    "red_flag_event_count",
)


class LLMFeatureSignal(BaseModel):
    """Structured pre-as_of signal produced by agents, optionally blended if Brier improves."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    as_of: datetime
    sentiment_score: float  # [-1.0, +1.0]
    governance_risk_score: float  # [0.0, 1.0]
    catalyst_strength: float  # [0.0, 1.0]
    evidence_span_ids: list[str]


class AssetFeatureSnapshot(BaseModel):
    """Point-in-time feature vector and data-sufficiency metadata for one asset."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    as_of: datetime
    latest_period: str | None
    latest_filing_at: datetime | None
    quarters_available: int
    price_days_available: int
    days_since_last_filing: int | None
    features: dict[str, float]
    llm_features: dict[str, float]
    evidence_span_ids: list[str]
    thin_evidence_reasons: list[str]

    def to_stat_vector(self) -> np.ndarray:
        return np.array([self.features[name] for name in STAT_FEATURE_NAMES], dtype=float)

    def to_blended_vector(self) -> np.ndarray:
        stat = self.to_stat_vector()
        llm = np.array(
            [
                self.llm_features.get("llm_sentiment", 0.0),
                self.llm_features.get("llm_gov_risk", 0.0),
                self.llm_features.get("llm_catalyst", 0.0),
            ],
            dtype=float,
        )
        return np.concatenate([stat, llm])


def extract_deterministic_llm_proxy(
    store: PointInTimeDataStore,
    asset_id: str,
    *,
    as_of: datetime,
) -> LLMFeatureSignal:
    """Derive strictly causal pre-as_of text/event features when LLM agent signals are cached/mocked."""
    events = store.get_events(as_of=as_of, asset_id=asset_id)
    fund = store.get_fundamentals(asset_id, as_of=as_of)
    shp = store.get_shareholding(asset_id, as_of=as_of)

    span_ids: list[str] = []
    gov_risk = 0.0
    for ev in events:
        if ev.asset_id == asset_id:
            span_ids.append(ev.span_id)
            if ev.severity == "critical":
                gov_risk += 0.5
            elif ev.severity == "high":
                gov_risk += 0.3
            else:
                gov_risk += 0.1
    if shp and shp[-1].promoter_pledged_pct > 15.0:
        gov_risk += 0.2
        span_ids.append(shp[-1].span_id)

    sentiment = 0.0
    catalyst = 0.0
    if len(fund) >= 5:
        latest = fund[-1]
        yoy_prev = fund[-5]
        span_ids.append(latest.span_id)
        if yoy_prev.revenue_cr > 0:
            rev_yoy = (latest.revenue_cr - yoy_prev.revenue_cr) / yoy_prev.revenue_cr
            sentiment = float(np.clip(rev_yoy * 2.5 - gov_risk * 0.8, -1.0, 1.0))
            catalyst = float(np.clip(max(0.0, rev_yoy * 3.0), 0.0, 1.0))

    return LLMFeatureSignal(
        asset_id=asset_id,
        as_of=as_of,
        sentiment_score=round(sentiment, 4),
        governance_risk_score=round(float(np.clip(gov_risk, 0.0, 1.0)), 4),
        catalyst_strength=round(catalyst, 4),
        evidence_span_ids=list(dict.fromkeys(span_ids)),
    )


def build_asset_features(
    store: PointInTimeDataStore,
    asset_id: str,
    *,
    as_of: datetime | str,
    llm_signal: LLMFeatureSignal | None = None,
    max_filing_age_days: int = 140,
) -> AssetFeatureSnapshot:
    """Compute strictly point-in-time features for asset_id using only records <= as_of."""
    as_of_dt = parse_ist_datetime(as_of)
    fund = store.get_fundamentals(asset_id, as_of=as_of_dt)
    prices = store.get_prices(asset_id, as_of=as_of_dt)
    shp = store.get_shareholding(asset_id, as_of=as_of_dt)
    events = [e for e in store.get_events(as_of=as_of_dt, asset_id=asset_id) if e.asset_id == asset_id]

    reasons: list[str] = []
    evidence_spans: list[str] = []

    if len(fund) < 5:
        reasons.append(f"insufficient_quarters:{len(fund)}<5")
    if len(prices) < 65:
        reasons.append(f"insufficient_price_history:{len(prices)}<65")

    latest_period: str | None = None
    latest_filing_at: datetime | None = None
    days_since_filing: int | None = None

    rev_yoy = 0.0
    rev_qoq = 0.0
    ebitda_margin = 0.0
    pat_margin = 0.0
    cfo_pat_ratio = 1.0
    debt_to_equity = 0.0

    if fund:
        latest = fund[-1]
        latest_period = latest.period
        latest_filing_at = latest.published_at
        days_since_filing = (as_of_dt.date() - latest.published_at.date()).days
        if days_since_filing > max_filing_age_days:
            reasons.append(f"stale_filing:{days_since_filing}d>{max_filing_age_days}d")

        evidence_spans.append(latest.span_id)
        if latest.revenue_cr > 0:
            ebitda_margin = latest.ebitda_cr / latest.revenue_cr
            pat_margin = latest.pat_cr / latest.revenue_cr
        if abs(latest.pat_cr) > 1e-6:
            cfo_pat_ratio = latest.cfo_cr / latest.pat_cr
        if latest.equity_cr > 1e-6:
            debt_to_equity = latest.total_debt_cr / latest.equity_cr

        if len(fund) >= 2 and fund[-2].revenue_cr > 0:
            prev_q = fund[-2]
            rev_qoq = (latest.revenue_cr - prev_q.revenue_cr) / prev_q.revenue_cr
            evidence_spans.append(prev_q.span_id)
        if len(fund) >= 5 and fund[-5].revenue_cr > 0:
            yoy_q = fund[-5]
            rev_yoy = (latest.revenue_cr - yoy_q.revenue_cr) / yoy_q.revenue_cr
            evidence_spans.append(yoy_q.span_id)

    ret_20d = 0.0
    ret_60d = 0.0
    vol_20d = 0.0
    excess_ret_20d = 0.0
    if len(prices) >= 21:
        closes = np.array([p.close for p in prices], dtype=float)
        bench = np.array([p.benchmark_close for p in prices], dtype=float)
        ret_20d = float((closes[-1] / closes[-21]) - 1.0)
        bench_20d = float((bench[-1] / bench[-21]) - 1.0)
        excess_ret_20d = ret_20d - bench_20d
        daily_rets = np.diff(closes[-21:]) / closes[-21:-1]
        vol_20d = float(np.std(daily_rets, ddof=1) * np.sqrt(252.0))
    if len(prices) >= 61:
        closes = np.array([p.close for p in prices], dtype=float)
        ret_60d = float((closes[-1] / closes[-61]) - 1.0)

    pledge_pct = 0.0
    pledge_delta = 0.0
    if shp:
        pledge_pct = shp[-1].promoter_pledged_pct
        evidence_spans.append(shp[-1].span_id)
        if len(shp) >= 2:
            pledge_delta = shp[-1].promoter_pledged_pct - shp[-2].promoter_pledged_pct

    red_flag_count = float(len([e for e in events if e.severity in {"high", "critical"}]))
    for ev in events:
        evidence_spans.append(ev.span_id)

    if llm_signal is None:
        llm_signal = extract_deterministic_llm_proxy(store, asset_id, as_of=as_of_dt)
    evidence_spans.extend(llm_signal.evidence_span_ids)

    features = {
        "rev_yoy": round(float(rev_yoy), 6),
        "rev_qoq": round(float(rev_qoq), 6),
        "ebitda_margin": round(float(ebitda_margin), 6),
        "pat_margin": round(float(pat_margin), 6),
        "cfo_pat_ratio": round(float(np.clip(cfo_pat_ratio, -5.0, 5.0)), 6),
        "debt_to_equity": round(float(np.clip(debt_to_equity, 0.0, 20.0)), 6),
        "ret_20d": round(float(ret_20d), 6),
        "ret_60d": round(float(ret_60d), 6),
        "vol_20d": round(float(vol_20d), 6),
        "excess_ret_20d": round(float(excess_ret_20d), 6),
        "promoter_pledge_pct": round(float(pledge_pct), 6),
        "pledge_delta_qoq": round(float(pledge_delta), 6),
        "red_flag_event_count": red_flag_count,
    }
    llm_features = {
        "llm_sentiment": llm_signal.sentiment_score,
        "llm_gov_risk": llm_signal.governance_risk_score,
        "llm_catalyst": llm_signal.catalyst_strength,
    }
    return AssetFeatureSnapshot(
        asset_id=asset_id,
        as_of=as_of_dt,
        latest_period=latest_period,
        latest_filing_at=latest_filing_at,
        quarters_available=len(fund),
        price_days_available=len(prices),
        days_since_last_filing=days_since_filing,
        features=features,
        llm_features=llm_features,
        evidence_span_ids=list(dict.fromkeys(evidence_spans)),
        thin_evidence_reasons=reasons,
    )


TargetName = Literal["REV_YOY_GT_10", "PAT_YOY_GT_12", "FWD_20D_EXCESS_POS"]
