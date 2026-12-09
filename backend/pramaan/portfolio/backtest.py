"""Walk-forward portfolio backtester with transaction costs, Sharpe, and max drawdown."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np
from pydantic import BaseModel, ConfigDict

from pramaan.agents.specialists import scan_red_flags
from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.facts.store import FactStore
from pramaan.forecasting.features import TargetName
from pramaan.forecasting.model import CalibratedStatForecaster
from pramaan.portfolio.costs import TransactionCostModel
from pramaan.portfolio.engine import (
    AssetSignalInput,
    PortfolioAllocation,
    RiskLimits,
    allocate_portfolio,
    compute_realized_ann_vol,
    compute_rebalance_cost_fraction,
)


class PortfolioStepLog(BaseModel):
    """Single rebalance snapshot in the walk-forward simulation."""

    model_config = ConfigDict(frozen=True)

    rebalance_date: date
    nav_after_cost: float
    gross_exposure: float
    cash_weight: float
    one_way_turnover: float
    cost_fraction: float
    drawdown: float
    circuit_breaker: bool


class PortfolioBacktestReport(BaseModel):
    """Aggregate walk-forward portfolio performance metrics (real computed values)."""

    model_config = ConfigDict(frozen=True)

    as_of: datetime
    start_date: date | None
    end_date: date | None
    n_rebalances: int
    n_trading_days: int
    total_return_pct: float
    annualized_return_pct: float
    annualized_vol_pct: float
    sharpe_ratio: float
    max_drawdown_pct: float
    avg_cash_weight_pct: float
    total_cost_bps_paid: float
    latest_allocation: PortfolioAllocation | None
    rebalance_logs: list[PortfolioStepLog]


def run_portfolio_walk_forward(
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    forecaster: CalibratedStatForecaster,
    *,
    as_of: datetime | str,
    target: TargetName = "REV_YOY_GT_10",
    limits: RiskLimits | None = None,
    cost_model: TransactionCostModel | None = None,
    rebalance_dates: list[datetime] | None = None,
) -> PortfolioBacktestReport:
    """Simulate causal walk-forward portfolio allocation strictly up to as_of."""
    as_of_dt = parse_ist_datetime(as_of)
    cfg = limits or RiskLimits()
    cm = cost_model or TransactionCostModel()

    assets = data_store.list_assets(as_of=as_of_dt)
    if rebalance_dates is None:
        # Derive rebalance dates from quarterly filing publication windows where >= 6 quarters exist.
        all_funds = data_store.get_fundamentals(assets[0].asset_id, as_of=as_of_dt)
        rebal_dts = [f.published_at for f in all_funds[5:]]
        if not rebal_dts or rebal_dts[-1] < as_of_dt:
            rebal_dts.append(as_of_dt)
    else:
        rebal_dts = sorted(
            parse_ist_datetime(d) for d in rebalance_dates if parse_ist_datetime(d) <= as_of_dt
        )

    # Pre-index daily close prices <= as_of_dt
    price_map: dict[str, dict[date, float]] = {}
    all_dates_set: set[date] = set()
    for a in assets:
        bars = data_store.get_prices(a.asset_id, as_of=as_of_dt)
        price_map[a.asset_id] = {b.trade_date: b.close for b in bars}
        all_dates_set.update(b.trade_date for b in bars)

    trading_days = sorted(all_dates_set)
    nav = 1.0
    peak_nav = 1.0
    max_dd = 0.0
    prev_weights: dict[str, float] = {}
    daily_returns: list[float] = []
    cash_weights: list[float] = []
    total_cost_frac = 0.0
    logs: list[PortfolioStepLog] = []
    latest_alloc: PortfolioAllocation | None = None

    asset_ids = [a.asset_id for a in assets]
    for idx, r_dt in enumerate(rebal_dts):
        curr_dd = (nav / peak_nav) - 1.0
        forecasts = forecaster.predict_batch(data_store, asset_ids, as_of=r_dt, target=target)
        signals: list[AssetSignalInput] = []
        for a in assets:
            fc = forecasts[a.asset_id]
            vol = compute_realized_ann_vol(data_store, a.asset_id, as_of=r_dt)
            rfs = scan_red_flags(data_store, fact_store, a.asset_id, as_of=r_dt)
            signals.append(
                AssetSignalInput(
                    asset_id=a.asset_id,
                    sector=a.sector,
                    forecast=fc,
                    realized_ann_vol=vol,
                    red_flags=rfs,
                )
            )

        alloc = allocate_portfolio(signals, as_of=r_dt, limits=cfg, current_drawdown=curr_dd)
        latest_alloc = alloc
        turnover, cost_frac = compute_rebalance_cost_fraction(prev_weights, alloc, cost_model=cm)
        nav *= max(0.0, 1.0 - cost_frac)
        total_cost_frac += cost_frac
        peak_nav = max(peak_nav, nav)
        curr_dd = (nav / peak_nav) - 1.0
        max_dd = min(max_dd, curr_dd)
        cash_weights.append(alloc.cash_weight)

        logs.append(
            PortfolioStepLog(
                rebalance_date=r_dt.date(),
                nav_after_cost=round(nav, 6),
                gross_exposure=alloc.gross_exposure,
                cash_weight=alloc.cash_weight,
                one_way_turnover=turnover,
                cost_fraction=cost_frac,
                drawdown=round(curr_dd, 6),
                circuit_breaker=alloc.circuit_breaker_triggered,
            )
        )

        # Mark-to-market daily over (r_dt.date(), next_dt.date()]
        next_date = rebal_dts[idx + 1].date() if idx + 1 < len(rebal_dts) else as_of_dt.date()
        period_days = [d for d in trading_days if r_dt.date() < d <= next_date]
        w_map = {p.asset_id: p.weight for p in alloc.positions}

        for d_idx, d in enumerate(period_days):
            prev_d = r_dt.date() if d_idx == 0 else period_days[d_idx - 1]
            port_ret = 0.0
            for aid, w in w_map.items():
                if w <= 0.0:
                    continue
                p_prev = price_map[aid].get(prev_d)
                p_curr = price_map[aid].get(d)
                if p_prev and p_curr and p_prev > 0:
                    port_ret += w * ((p_curr / p_prev) - 1.0)
            nav *= 1.0 + port_ret
            peak_nav = max(peak_nav, nav)
            dd_today = (nav / peak_nav) - 1.0
            max_dd = min(max_dd, dd_today)
            daily_returns.append(port_ret)

        prev_weights = w_map

    n_days = len(daily_returns)
    tot_ret = (nav - 1.0) * 100.0
    if n_days >= 2:
        rets_arr = np.array(daily_returns, dtype=float)
        ann_ret = (((nav) ** (252.0 / n_days)) - 1.0) * 100.0
        ann_vol = float(np.std(rets_arr, ddof=1) * np.sqrt(252.0)) * 100.0
        sharpe = float((np.mean(rets_arr) / max(1e-8, np.std(rets_arr, ddof=1))) * np.sqrt(252.0))
    else:
        ann_ret = 0.0
        ann_vol = 0.0
        sharpe = 0.0

    return PortfolioBacktestReport(
        as_of=as_of_dt,
        start_date=logs[0].rebalance_date if logs else None,
        end_date=as_of_dt.date(),
        n_rebalances=len(logs),
        n_trading_days=n_days,
        total_return_pct=round(tot_ret, 4),
        annualized_return_pct=round(ann_ret, 4),
        annualized_vol_pct=round(ann_vol, 4),
        sharpe_ratio=round(sharpe, 4),
        max_drawdown_pct=round(max_dd * 100.0, 4),
        avg_cash_weight_pct=round(float(np.mean(cash_weights)) * 100.0, 2) if cash_weights else 100.0,
        total_cost_bps_paid=round(total_cost_frac * 10_000.0, 2),
        latest_allocation=latest_alloc,
        rebalance_logs=logs,
    )
