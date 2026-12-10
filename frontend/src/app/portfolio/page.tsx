"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiGet } from "@/lib/api";
import { NavCurveChart } from "@/components/Charts";

interface PortfolioReport {
  as_of: string;
  n_rebalances: number;
  n_trading_days: number;
  total_return_pct: number;
  annualized_return_pct: number;
  annualized_vol_pct: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  avg_cash_weight_pct: number;
  total_cost_bps_paid: number;
  latest_allocation: {
    cash_weight: number;
    gross_exposure: number;
    estimated_portfolio_ann_vol: number;
    circuit_breaker_triggered: boolean;
    soft_throttle_active: boolean;
    limits: {
      kelly_fraction: number;
      max_position_weight: number;
      max_sector_weight: number;
      max_gross_exposure: number;
      target_portfolio_ann_vol: number;
      hard_circuit_breaker_drawdown: number;
    };
    positions: Array<{
      asset_id: string;
      sector: string;
      weight: number;
      forecast_id: string;
      calibrated_probability: number | null;
      uncertainty_halfwidth: number | null;
      raw_kelly_weight: number;
      red_flag_count: number;
      exclusion_or_cap_reason: string | null;
      evidence_span_ids: string[];
    }>;
  } | null;
  rebalance_logs: Array<{
    rebalance_date: string;
    nav_after_cost: number;
    gross_exposure: number;
    cash_weight: number;
    one_way_turnover: number;
    cost_fraction: number;
    drawdown: number;
    circuit_breaker: boolean;
  }>;
}

export default function PortfolioPage() {
  const [data, setData] = useState<PortfolioReport | null>(null);

  useEffect(() => {
    apiGet<PortfolioReport>("/api/portfolio")
      .then(setData)
      .catch(() => {});
  }, []);

  if (!data || !data.latest_allocation) {
    return <div className="p-6 text-xs font-mono-num">Loading rule-based portfolio…</div>;
  }

  const alloc = data.latest_allocation;

  return (
    <div className="max-w-6xl mx-auto px-6 py-8 space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2 hairline-b pb-3">
        <div>
          <h1 className="font-serif-prose text-2xl font-medium">
            Rule-Based Portfolio & Risk Engine
          </h1>
          <p className="text-xs muted-text mt-1">
            Deterministic fractional Kelly (&le; {alloc.limits.kelly_fraction}), volatility
            targeting, drawdown circuit breakers, and Indian delivery cost accounting. Cash by
            default.
          </p>
        </div>
        <Link href="/shock" className="text-xs font-mono-num underline">
          Simulate Market Shock →
        </Link>
      </div>

      {/* Summary metrics strip */}
      <div className="grid grid-cols-2 md:grid-cols-6 hairline-border font-mono-num">
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Total Return</div>
          <div className="text-sm font-semibold mt-1">{data.total_return_pct.toFixed(2)}%</div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Sharpe Ratio</div>
          <div className="text-sm font-semibold mt-1">{data.sharpe_ratio.toFixed(3)}</div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Max Drawdown</div>
          <div className="text-sm font-semibold mt-1">{data.max_drawdown_pct.toFixed(2)}%</div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Current Cash</div>
          <div className="text-sm font-semibold mt-1">{(alloc.cash_weight * 100).toFixed(1)}%</div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Est. Ann. Vol</div>
          <div className="text-sm font-semibold mt-1">
            {(alloc.estimated_portfolio_ann_vol * 100).toFixed(2)}%
          </div>
        </div>
        <div className="p-3">
          <div className="text-[10px] muted-text uppercase">Costs Paid</div>
          <div className="text-sm font-semibold mt-1">{data.total_cost_bps_paid.toFixed(2)} bps</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <div className="hairline-border p-4 space-y-2">
          <div className="text-xs font-mono-num uppercase font-semibold">
            Walk-Forward NAV Curve (Net of STT/Stamp/Brokerage/Slippage)
          </div>
          <NavCurveChart logs={data.rebalance_logs} />
        </div>

        <div className="hairline-border p-4 space-y-2 text-xs font-mono-num">
          <div className="uppercase font-semibold pb-1 hairline-b">Hard Risk Limits</div>
          <div className="flex justify-between">
            <span className="muted-text">Fractional Kelly Cap</span>
            <span>{alloc.limits.kelly_fraction}</span>
          </div>
          <div className="flex justify-between">
            <span className="muted-text">Max Position / Sector / Gross</span>
            <span>
              {(alloc.limits.max_position_weight * 100).toFixed(0)}% /{" "}
              {(alloc.limits.max_sector_weight * 100).toFixed(0)}% /{" "}
              {(alloc.limits.max_gross_exposure * 100).toFixed(0)}%
            </span>
          </div>
          <div className="flex justify-between">
            <span className="muted-text">Portfolio Vol Target</span>
            <span>{(alloc.limits.target_portfolio_ann_vol * 100).toFixed(1)}%</span>
          </div>
          <div className="flex justify-between">
            <span className="muted-text">Hard Circuit Breaker</span>
            <span>
              {(alloc.limits.hard_circuit_breaker_drawdown * 100).toFixed(1)}% (
              {alloc.circuit_breaker_triggered ? "ACTIVE" : "ARMED"})
            </span>
          </div>
        </div>
      </div>

      {/* Positions & Provenance Table */}
      <div className="hairline-border overflow-x-auto">
        <table className="terminal-table">
          <thead>
            <tr>
              <th>Asset</th>
              <th>Sector</th>
              <th className="text-right">Weight %</th>
              <th className="text-right">Prob</th>
              <th className="text-right">Raw Kelly</th>
              <th className="text-right">Flags</th>
              <th>Forecast & Evidence</th>
              <th>Rule Decision</th>
            </tr>
          </thead>
          <tbody>
            {alloc.positions.map((p) => (
              <tr key={p.asset_id}>
                <td className="font-mono-num font-semibold">
                  <Link href={`/company/${p.asset_id}`} className="underline">
                    {p.asset_id}
                  </Link>
                </td>
                <td>{p.sector}</td>
                <td className="text-right font-mono-num font-semibold">
                  {(p.weight * 100).toFixed(2)}%
                </td>
                <td className="text-right font-mono-num">
                  {p.calibrated_probability !== null ? p.calibrated_probability.toFixed(3) : "—"}
                </td>
                <td className="text-right font-mono-num">{(p.raw_kelly_weight * 100).toFixed(2)}%</td>
                <td
                  className={`text-right font-mono-num ${
                    p.red_flag_count > 0 ? "danger-text font-semibold" : "muted-text"
                  }`}
                >
                  {p.red_flag_count}
                </td>
                <td className="font-mono-num text-[11px]">
                  <div>{p.forecast_id}</div>
                  {p.evidence_span_ids.length > 0 && (
                    <span className="muted-text">{p.evidence_span_ids[0]}</span>
                  )}
                </td>
                <td className="text-xs font-mono-num muted-text">
                  {p.exclusion_or_cap_reason ?? "allocated_within_limits"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
