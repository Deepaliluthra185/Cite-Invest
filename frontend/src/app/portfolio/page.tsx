"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { apiGet, apiPost } from "@/lib/api";
import { NavCurveChart } from "@/components/Charts";
import { LiveJudgeFeed } from "@/components/LiveJudgeFeed";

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

interface ShockReplayResponse {
  scenario_name: string;
  total_assets: number;
  exposed_count: number;
  untouched_count: number;
  pre_gross_exposure: number;
  post_gross_exposure: number;
  cash_raised_pct: number;
  shock_reaction_latency_ms: number;
  total_replay_latency_ms: number;
  reaction: {
    classified_shock: {
      shock_class: string;
      severity_score: number;
      exposed_sectors: string[];
      uncertainty_bump: number;
      breaches_derisk_threshold: boolean;
      position_haircut: number;
    };
    exposed_asset_ids: string[];
    untouched_asset_ids: string[];
    deterministic_no_llm_fallback: boolean;
    asset_deltas: Array<{
      asset_id: string;
      sector: string;
      pre_uncertainty_hw: number | null;
      post_uncertainty_hw: number | null;
      pre_weight: number;
      post_weight: number;
      derisk_action: string;
    }>;
  };
}

function PortfolioInner() {
  const searchParams = useSearchParams();
  const autoShock = searchParams.get("shock") === "crude";

  const [data, setData] = useState<PortfolioReport | null>(null);
  const [sector, setSector] = useState("Energy & Refining");
  const [headline, setHeadline] = useState(
    "Benchmark imported crude feedstock surged 22% following maritime transit disruption."
  );
  const [magnitude, setMagnitude] = useState(22);
  const [shockRes, setShockRes] = useState<ShockReplayResponse | null>(null);
  const [shockLoading, setShockLoading] = useState(false);
  const [shockError, setShockError] = useState<string | null>(null);
  const [judgeOpen, setJudgeOpen] = useState(false);

  useEffect(() => {
    apiGet<PortfolioReport>("/api/portfolio")
      .then(setData)
      .catch(() => {});
  }, []);

  const triggerShock = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setShockLoading(true);
    setShockError(null);
    try {
      const res = await apiPost<ShockReplayResponse>("/api/shock-replay", {
        scenario_name: "crude_oil_market_shock",
        sector,
        headline,
        magnitude_pct: magnitude,
        trust_tier: 3,
      });
      setShockRes(res);
    } catch (err) {
      setShockError(err instanceof Error ? err.message : "Shock simulation failed");
    } finally {
      setShockLoading(false);
    }
  };

  useEffect(() => {
    if (autoShock) {
      triggerShock();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoShock]);

  if (!data || !data.latest_allocation) {
    return (
      <div className="max-w-6xl mx-auto px-6 py-10 text-xs font-mono-num muted-text">
        Loading rule-based paper portfolio…
      </div>
    );
  }

  const alloc = data.latest_allocation;
  const activePct = Math.round(alloc.gross_exposure * 1000) / 10;
  const cashPct = Math.round(alloc.cash_weight * 1000) / 10;

  return (
    <div className="max-w-6xl mx-auto px-6 py-10 space-y-10">
      <div className="space-y-2 hairline-b pb-4">
        <h1 className="font-serif-prose text-3xl font-medium">Paper Portfolio &amp; Shock Risk</h1>
        <p className="font-serif-prose text-base muted-text max-w-3xl">
          Rule-based simulation only — never LLM-driven and never real-money execution. Cash is held
          by default whenever filing evidence is thin or red flags breach safety limits.
        </p>
      </div>

      {/* Plain-English Allocation Bar & Explanation Box */}
      <section className="hairline-border p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono-num">
          <span className="uppercase font-semibold">Current Allocation Split</span>
          <span>
            Active Equities: {activePct.toFixed(1)}% · Cash Reserve: {cashPct.toFixed(1)}%
          </span>
        </div>

        {/* Clean horizontal allocation bar */}
        <div className="w-full h-7 hairline-border flex overflow-hidden">
          <div
            style={{ width: `${activePct}%` }}
            className="h-full bg-[var(--fg)] text-[var(--bg)] text-[11px] font-mono-num flex items-center px-2 truncate"
          >
            {activePct >= 10 ? `EQUITIES ${activePct.toFixed(1)}%` : ""}
          </div>
          <div
            style={{ width: `${cashPct}%` }}
            className="h-full bg-[var(--bg)] text-[var(--fg)] text-[11px] font-mono-num flex items-center justify-end px-3"
          >
            CASH {cashPct.toFixed(1)}%
          </div>
        </div>

        <div className="hairline-border p-4 bg-[var(--surface-subtle)] space-y-1">
          <div className="font-mono-num text-[11px] uppercase font-semibold">
            Why {cashPct.toFixed(1)}% is in Cash (Avg Walk-Forward Cash: {data.avg_cash_weight_pct.toFixed(2)}%)
          </div>
          <p className="font-serif-prose text-sm leading-relaxed">
            Fractional Kelly sizing (&le; {alloc.limits.kelly_fraction}), a{" "}
            {(alloc.limits.target_portfolio_ann_vol * 100).toFixed(0)}% portfolio volatility cap,
            critical governance red-flag exclusions (such as auditor resignations), and abstention
            rules automatically hold cash when filing evidence is thin or uncertainty widens.
          </p>
        </div>

        {/* Performance KPIs */}
        <div className="grid grid-cols-2 md:grid-cols-5 hairline-border font-mono-num">
          <div className="p-3 hairline-r">
            <div className="text-[10px] muted-text uppercase">Total Return (Net)</div>
            <div className="text-base font-semibold mt-1">{data.total_return_pct.toFixed(2)}%</div>
          </div>
          <div className="p-3 hairline-r">
            <div className="text-[10px] muted-text uppercase">Walk-Forward Sharpe</div>
            <div className="text-base font-semibold mt-1">{data.sharpe_ratio.toFixed(3)}</div>
          </div>
          <div className="p-3 hairline-r">
            <div className="text-[10px] muted-text uppercase">Max Drawdown</div>
            <div className="text-base font-semibold mt-1">{data.max_drawdown_pct.toFixed(2)}%</div>
          </div>
          <div className="p-3 hairline-r">
            <div className="text-[10px] muted-text uppercase">Est. Ann. Vol</div>
            <div className="text-base font-semibold mt-1">
              {(alloc.estimated_portfolio_ann_vol * 100).toFixed(2)}%
            </div>
          </div>
          <div className="p-3">
            <div className="text-[10px] muted-text uppercase">Indian Tx Costs Paid</div>
            <div className="text-base font-semibold mt-1">
              {data.total_cost_bps_paid.toFixed(2)} bps
            </div>
          </div>
        </div>
      </section>

      {/* Interactive Market Shock Tester (embedded directly on Paper Portfolio) */}
      <section className="hairline-border p-6 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3 pb-3 hairline-b">
          <div>
            <h2 className="font-serif-prose text-xl font-medium">
              Interactive Market Shock Tester
            </h2>
            <p className="text-xs muted-text mt-1">
              Simulates an incremental shock using deterministic exposure routing — re-running only
              exposed assets and auto-de-risking to cash without any LLM calls.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setJudgeOpen(true)}
                className="px-4 py-2.5 text-xs font-mono-num hairline-border hover:bg-[var(--highlight-bg)] cursor-pointer shrink-0"
              >
                ■ Live Judge Feed
              </button>
          <button
            type="button"
            onClick={() => triggerShock()}
            disabled={shockLoading}
            className="px-5 py-2.5 bg-[var(--fg)] text-[var(--bg)] text-xs font-mono-num uppercase tracking-wider cursor-pointer shrink-0"
          >
            {shockLoading ? "Simulating…" : "Simulate Crude Oil Shock"}
          </button>
          </div>
        </div>

        <form onSubmit={triggerShock} className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs font-mono-num">
          <label className="block space-y-1">
            <span className="muted-text uppercase">Exposed Sector</span>
            <select
              value={sector}
              onChange={(e) => setSector(e.target.value)}
              className="w-full hairline-border bg-[var(--bg)] px-2.5 py-2"
            >
              <option value="Energy & Refining">Energy &amp; Refining</option>
              <option value="Private Banking">Private Banking</option>
              <option value="IT Services">IT Services</option>
              <option value="Engineering & Infra">Engineering &amp; Infra</option>
              <option value="Automobiles">Automobiles</option>
            </select>
          </label>
          <label className="block space-y-1 md:col-span-2">
            <span className="muted-text uppercase">Shock Headline</span>
            <input
              type="text"
              value={headline}
              onChange={(e) => setHeadline(e.target.value)}
              className="w-full hairline-border bg-[var(--bg)] px-2.5 py-2"
            />
          </label>
          <label className="block space-y-1">
            <span className="muted-text uppercase">Magnitude (%)</span>
            <input
              type="number"
              value={magnitude}
              onChange={(e) => setMagnitude(Number(e.target.value))}
              className="w-full hairline-border bg-[var(--bg)] px-2.5 py-2"
            />
          </label>
        </form>

        {shockError && (
          <div className="p-3 hairline-border danger-text text-xs font-mono-num">{shockError}</div>
        )}

        {shockRes && (
          <div className="space-y-4 pt-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono-num">
              <span className="font-semibold">
                Gross Exposure: {(shockRes.pre_gross_exposure * 100).toFixed(2)}% →{" "}
                {(shockRes.post_gross_exposure * 100).toFixed(2)}% (+
                {shockRes.cash_raised_pct.toFixed(2)}% cash raised)
              </span>
              <span className="hairline-border px-2.5 py-1 font-semibold">
                {shockRes.shock_reaction_latency_ms.toFixed(3)} ms · Zero-LLM Deterministic Path
              </span>
            </div>

            <div className="hairline-border overflow-x-auto">
              <table className="terminal-table">
                <thead>
                  <tr>
                    <th>Exposed Asset</th>
                    <th>Sector</th>
                    <th className="text-right">Pre Weight</th>
                    <th className="text-right">Post Weight</th>
                    <th className="text-right">Uncertainty</th>
                    <th>Auto De-Risk Action</th>
                  </tr>
                </thead>
                <tbody>
                  {shockRes.reaction.asset_deltas.map((d) => (
                    <tr key={d.asset_id}>
                      <td className="font-mono-num font-semibold">
                        <Link href={`/company/${d.asset_id}`} className="underline">
                          {d.asset_id}
                        </Link>
                      </td>
                      <td>{d.sector}</td>
                      <td className="text-right font-mono-num">
                        {(d.pre_weight * 100).toFixed(2)}%
                      </td>
                      <td className="text-right font-mono-num font-semibold">
                        {(d.post_weight * 100).toFixed(2)}%
                      </td>
                      <td className="text-right font-mono-num">
                        {d.pre_uncertainty_hw !== null ? `±${d.pre_uncertainty_hw.toFixed(2)}` : "—"}{" "}
                        →{" "}
                        {d.post_uncertainty_hw !== null
                          ? `±${d.post_uncertainty_hw.toFixed(2)}`
                          : "—"}
                      </td>
                      <td className="font-mono-num text-xs">{d.derisk_action}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="text-xs font-mono-num muted-text">
              Untouched assets ({shockRes.untouched_count} not re-run):{" "}
              {shockRes.reaction.untouched_asset_ids.join(", ")}
            </div>
          </div>
        )}
      </section>

      {/* Walk-Forward NAV Chart + Position Provenance Table */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <div className="hairline-border p-5 space-y-2">
          <div className="text-xs font-mono-num uppercase font-semibold">
            Walk-Forward NAV Curve (Net of Costs)
          </div>
          <NavCurveChart logs={data.rebalance_logs} />
        </div>

        <div className="hairline-border p-5 space-y-2 text-xs font-mono-num">
          <div className="uppercase font-semibold pb-1 hairline-b">Hard Governance Caps</div>
          <div className="flex justify-between py-1">
            <span className="muted-text">Fractional Kelly Cap</span>
            <span>&le; {alloc.limits.kelly_fraction}</span>
          </div>
          <div className="flex justify-between py-1">
            <span className="muted-text">Max Position / Sector / Gross</span>
            <span>
              {(alloc.limits.max_position_weight * 100).toFixed(0)}% /{" "}
              {(alloc.limits.max_sector_weight * 100).toFixed(0)}% /{" "}
              {(alloc.limits.max_gross_exposure * 100).toFixed(0)}%
            </span>
          </div>
          <div className="flex justify-between py-1">
            <span className="muted-text">Hard Drawdown Circuit Breaker</span>
            <span>
              {(alloc.limits.hard_circuit_breaker_drawdown * 100).toFixed(1)}% (
              {alloc.circuit_breaker_triggered ? "ACTIVE" : "ARMED"})
            </span>
          </div>
        </div>
      </div>

      <section className="space-y-2">
        <div className="text-xs font-mono-num uppercase font-semibold">
          Position Sizing &amp; Evidence Links
        </div>
        <div className="hairline-border overflow-x-auto">
          <table className="terminal-table">
            <thead>
              <tr>
                <th>Asset</th>
                <th>Sector</th>
                <th className="text-right">Weight</th>
                <th className="text-right">Prob</th>
                <th className="text-right">Flags</th>
                <th>Forecast &amp; Span</th>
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
                    {p.calibrated_probability !== null
                      ? `${Math.round(p.calibrated_probability * 100)}%`
                      : "—"}
                  </td>
                  <td
                    className={`text-right font-mono-num ${
                      p.red_flag_count > 0 ? "danger-text font-semibold" : "muted-text"
                    }`}
                  >
                    {p.red_flag_count}
                  </td>
                  <td className="font-mono-num text-[11px]">
                    <div>{p.forecast_id}</div>
                    {p.evidence_span_ids[0] && (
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
      </section>
      <LiveJudgeFeed open={judgeOpen} onClose={() => setJudgeOpen(false)} />
    </div>
  );
}

export default function PortfolioPage() {
  return (
    <Suspense fallback={<div className="p-6 text-xs font-mono-num">Loading portfolio…</div>}>
      <PortfolioInner />
    </Suspense>
  );
}
