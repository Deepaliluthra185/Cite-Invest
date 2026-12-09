"""Strictly causal walk-forward dataset builder for probabilistic forecasting."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.forecasting.features import (
    AssetFeatureSnapshot,
    TargetName,
    build_asset_features,
)


class ForecastExample(BaseModel):
    """Single causal forecast training/evaluation example."""

    model_config = ConfigDict(frozen=True)

    example_id: str
    asset_id: str
    target: TargetName
    decision_as_of: datetime
    target_period: str
    target_resolution_at: datetime
    label: int
    snapshot: AssetFeatureSnapshot


def build_walk_forward_examples(
    store: PointInTimeDataStore,
    *,
    as_of: datetime | str,
    target: TargetName = "REV_YOY_GT_10",
    asset_ids: list[str] | None = None,
) -> list[ForecastExample]:
    """Construct labeled examples strictly from records published <= as_of."""
    eval_dt = parse_ist_datetime(as_of)
    assets = store.list_assets(as_of=eval_dt)
    if asset_ids is not None:
        allowed = set(asset_ids)
        assets = [a for a in assets if a.asset_id in allowed]

    examples: list[ForecastExample] = []
    for asset in assets:
        fund = store.get_fundamentals(asset.asset_id, as_of=eval_dt)
        prices = store.get_prices(asset.asset_id, as_of=eval_dt)

        if target in ("REV_YOY_GT_10", "PAT_YOY_GT_12"):
            # Need index >= 4 for YoY baseline at t+1 (Q_{t+1} vs Q_{t-3}), so t >= 4 -> t+1 >= 5
            for t_idx in range(4, len(fund) - 1):
                q_curr = fund[t_idx]
                q_next = fund[t_idx + 1]
                q_next_yoy_base = fund[t_idx - 3]
                if q_next.published_at > eval_dt:
                    continue

                decision_dt = q_curr.published_at
                snapshot = build_asset_features(store, asset.asset_id, as_of=decision_dt)
                if snapshot.thin_evidence_reasons:
                    continue

                if target == "REV_YOY_GT_10":
                    if q_next_yoy_base.revenue_cr <= 0:
                        continue
                    yoy = (q_next.revenue_cr - q_next_yoy_base.revenue_cr) / q_next_yoy_base.revenue_cr
                    label = int(yoy > 0.10)
                else:
                    if q_next_yoy_base.pat_cr <= 0:
                        continue
                    yoy = (q_next.pat_cr - q_next_yoy_base.pat_cr) / q_next_yoy_base.pat_cr
                    label = int(yoy > 0.12)

                examples.append(
                    ForecastExample(
                        example_id=f"{target}:{asset.asset_id}:{q_next.period}",
                        asset_id=asset.asset_id,
                        target=target,
                        decision_as_of=decision_dt,
                        target_period=q_next.period,
                        target_resolution_at=q_next.published_at,
                        label=label,
                        snapshot=snapshot,
                    )
                )

        elif target == "FWD_20D_EXCESS_POS":
            for t_idx in range(4, len(fund)):
                q_curr = fund[t_idx]
                decision_dt = q_curr.published_at
                # Find first price bar on or after decision_dt
                start_bar_idx = next(
                    (i for i, b in enumerate(prices) if b.published_at >= decision_dt),
                    None,
                )
                if start_bar_idx is None or start_bar_idx + 20 >= len(prices):
                    continue
                b0 = prices[start_bar_idx]
                b20 = prices[start_bar_idx + 20]
                if b20.published_at > eval_dt:
                    continue

                snapshot = build_asset_features(store, asset.asset_id, as_of=decision_dt)
                if snapshot.thin_evidence_reasons:
                    continue

                asset_ret = (b20.close / b0.close) - 1.0
                bench_ret = (b20.benchmark_close / b0.benchmark_close) - 1.0
                label = int(asset_ret > bench_ret)
                examples.append(
                    ForecastExample(
                        example_id=f"{target}:{asset.asset_id}:{q_curr.period}",
                        asset_id=asset.asset_id,
                        target=target,
                        decision_as_of=decision_dt,
                        target_period=f"{q_curr.period}+20D",
                        target_resolution_at=b20.published_at,
                        label=label,
                        snapshot=snapshot,
                    )
                )

    examples.sort(key=lambda ex: (ex.decision_as_of, ex.asset_id))
    return examples
