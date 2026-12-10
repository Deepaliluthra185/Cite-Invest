"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiPost } from "@/lib/api";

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
      injection_detected: boolean;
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

export default function ShockReplayPage() {
  const [sector, setSector] = useState("Energy & Refining");
  const [headline, setHeadline] = useState(
    "Benchmark imported crude feedstock surged 22% following maritime transit disruption."
  );
  const [magnitude, setMagnitude] = useState(22);
  const [res, setRes] = useState<ShockReplayResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runReplay = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await apiPost<ShockReplayResponse>("/api/shock-replay", {
        scenario_name: "interactive_shock_replay",
        sector,
        headline,
        magnitude_pct: magnitude,
        trust_tier: 3,
      });
      setRes(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Replay failed");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runReplay();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="max-w-6xl mx-auto px-6 py-8 space-y-6">
      <div className="hairline-b pb-3">
        <h1 className="font-serif-prose text-2xl font-medium">Market Shock Replay</h1>
        <p className="text-xs muted-text mt-1">
          Deterministic no-LLM shock path: incremental ingest, exposure routing (re-running only
          exposed names), uncertainty widening, and automatic de-risking.
        </p>
      </div>

      <form onSubmit={runReplay} className="hairline-border p-4 space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs font-mono-num">
          <label className="block space-y-1">
            <span className="muted-text uppercase">Exposed Primary Sector</span>
            <select
              value={sector}
              onChange={(e) => setSector(e.target.value)}
              className="w-full hairline-border bg-[var(--bg)] px-2 py-1.5"
            >
              <option value="Energy & Refining">Energy &amp; Refining</option>
              <option value="Private Banking">Private Banking</option>
              <option value="IT Services">IT Services</option>
              <option value="Engineering & Infra">Engineering &amp; Infra</option>
              <option value="Automobiles">Automobiles</option>
            </select>
          </label>
          <label className="block space-y-1">
            <span className="muted-text uppercase">Magnitude (%)</span>
            <input
              type="number"
              value={magnitude}
              onChange={(e) => setMagnitude(Number(e.target.value))}
              className="w-full hairline-border bg-[var(--bg)] px-2 py-1.5"
            />
          </label>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={loading}
              className="w-full px-4 py-2 bg-[var(--fg)] text-[var(--bg)] text-xs font-mono-num uppercase cursor-pointer"
            >
              {loading ? "Simulating…" : "Replay Shock"}
            </button>
          </div>
        </div>
        <input
          type="text"
          value={headline}
          onChange={(e) => setHeadline(e.target.value)}
          aria-label="Shock headline"
          className="w-full hairline-border bg-[var(--bg)] px-3 py-2 text-sm"
        />
      </form>

      {error && <div className="p-3 hairline-border danger-text font-mono-num text-xs">{error}</div>}

      {res && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 md:grid-cols-5 hairline-border font-mono-num">
            <div className="p-3 hairline-r">
              <div className="text-[10px] muted-text uppercase">Shock Class</div>
              <div className="text-xs font-semibold mt-1">
                {res.reaction.classified_shock.shock_class} (sev{" "}
                {res.reaction.classified_shock.severity_score.toFixed(2)})
              </div>
            </div>
            <div className="p-3 hairline-r">
              <div className="text-[10px] muted-text uppercase">Exposed / Untouched</div>
              <div className="text-sm font-semibold mt-1">
                {res.exposed_count} / {res.untouched_count}
              </div>
            </div>
            <div className="p-3 hairline-r">
              <div className="text-[10px] muted-text uppercase">Gross Exposure</div>
              <div className="text-sm font-semibold mt-1">
                {(res.pre_gross_exposure * 100).toFixed(1)}% →{" "}
                {(res.post_gross_exposure * 100).toFixed(1)}%
              </div>
            </div>
            <div className="p-3 hairline-r">
              <div className="text-[10px] muted-text uppercase">Cash Raised</div>
              <div className="text-sm font-semibold mt-1">+{res.cash_raised_pct.toFixed(2)}%</div>
            </div>
            <div className="p-3">
              <div className="text-[10px] muted-text uppercase">Reaction Latency</div>
              <div className="text-sm font-semibold mt-1">
                {res.shock_reaction_latency_ms.toFixed(2)} ms
              </div>
            </div>
          </div>

          <div className="hairline-border overflow-x-auto">
            <table className="terminal-table">
              <thead>
                <tr>
                  <th>Exposed Asset</th>
                  <th>Sector</th>
                  <th className="text-right">Pre Uncert</th>
                  <th className="text-right">Post Uncert</th>
                  <th className="text-right">Pre Weight</th>
                  <th className="text-right">Post Weight</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {res.reaction.asset_deltas.map((d) => (
                  <tr key={d.asset_id}>
                    <td className="font-mono-num font-semibold">
                      <Link href={`/company/${d.asset_id}`} className="underline">
                        {d.asset_id}
                      </Link>
                    </td>
                    <td>{d.sector}</td>
                    <td className="text-right font-mono-num">
                      {d.pre_uncertainty_hw !== null ? `±${d.pre_uncertainty_hw.toFixed(3)}` : "—"}
                    </td>
                    <td className="text-right font-mono-num">
                      {d.post_uncertainty_hw !== null ? `±${d.post_uncertainty_hw.toFixed(3)}` : "—"}
                    </td>
                    <td className="text-right font-mono-num">{(d.pre_weight * 100).toFixed(2)}%</td>
                    <td className="text-right font-mono-num font-semibold">
                      {(d.post_weight * 100).toFixed(2)}%
                    </td>
                    <td className="font-mono-num text-xs">{d.derisk_action}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="text-xs font-mono-num muted-text">
            Untouched assets (not re-run): {res.reaction.untouched_asset_ids.join(", ")} · No-LLM
            fallback: {String(res.reaction.deterministic_no_llm_fallback)}
          </div>
        </div>
      )}
    </div>
  );
}
