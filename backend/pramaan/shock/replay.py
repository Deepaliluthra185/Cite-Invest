"""Historical market shock replay tool reporting end-to-end latency and de-risking impact."""

from __future__ import annotations

import time
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from pramaan.agents.specialists import scan_red_flags
from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.data.schema import TrustTier
from pramaan.facts.store import FactStore
from pramaan.forecasting.features import TargetName
from pramaan.forecasting.model import CalibratedStatForecaster
from pramaan.portfolio.engine import AssetSignalInput, RiskLimits, compute_realized_ann_vol
from pramaan.shock.shock_engine import (
    ShockIngestEvent,
    ShockReactionResult,
    process_market_shock,
)


class ShockReplayReport(BaseModel):
    """End-to-end shock replay telemetry including pre-state build and shock reaction latency."""

    model_config = ConfigDict(frozen=True)

    scenario_name: str
    as_of: datetime
    total_assets: int
    exposed_count: int
    untouched_count: int
    pre_gross_exposure: float
    post_gross_exposure: float
    cash_raised_pct: float
    shock_reaction_latency_ms: float
    total_replay_latency_ms: float
    reaction: ShockReactionResult


def replay_historical_shock(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    forecaster: CalibratedStatForecaster,
    *,
    as_of: datetime | str,
    shock_event: ShockIngestEvent | None = None,
    scenario_name: str = "crude_feedstock_supply_shock",
    target: TargetName = "REV_YOY_GT_10",
    limits: RiskLimits | None = None,
) -> ShockReplayReport:
    """Replay a historical or simulated shock against point-in-time portfolio state."""
    t_total_start = time.perf_counter()
    as_of_dt = parse_ist_datetime(as_of)
    assets = data_store.list_assets(as_of=as_of_dt)

    forecasts = forecaster.predict_batch(
        data_store, [a.asset_id for a in assets], as_of=as_of_dt, target=target
    )
    pre_signals: list[AssetSignalInput] = []
    for asset in assets:
        fc = forecasts[asset.asset_id]
        vol = compute_realized_ann_vol(data_store, asset.asset_id, as_of=as_of_dt)
        rfs = scan_red_flags(data_store, fact_store, asset.asset_id, as_of=as_of_dt)
        pre_signals.append(
            AssetSignalInput(
                asset_id=asset.asset_id,
                sector=asset.sector,
                forecast=fc,
                realized_ann_vol=vol,
                red_flags=rfs,
            )
        )

    event = shock_event or ShockIngestEvent(
        event_id="REPLAY_SHOCK_CRUDE_22",
        asset_id=None,
        sector="Energy & Refining",
        headline=(
            "Benchmark imported crude feedstock surged 22% following maritime transit disruption."
        ),
        published_at=as_of_dt,
        trust_tier=TrustTier.REPUTED_MEDIA,
        magnitude_pct=22.0,
    )

    reaction = process_market_shock(
        event,
        assets=assets,
        pre_signals=pre_signals,
        as_of=as_of_dt,
        limits=limits,
    )
    total_ms = round((time.perf_counter() - t_total_start) * 1000.0, 3)

    return ShockReplayReport(
        scenario_name=scenario_name,
        as_of=as_of_dt,
        total_assets=len(assets),
        exposed_count=len(reaction.exposed_asset_ids),
        untouched_count=len(reaction.untouched_asset_ids),
        pre_gross_exposure=reaction.pre_allocation.gross_exposure,
        post_gross_exposure=reaction.post_allocation.gross_exposure,
        cash_raised_pct=round(reaction.cash_weight_delta * 100.0, 2),
        shock_reaction_latency_ms=reaction.latency_ms,
        total_replay_latency_ms=total_ms,
        reaction=reaction,
    )
