"use client";

import React, { useEffect, useState } from "react";
import { apiGet } from "@/lib/api";
import { ReliabilityBin, ReliabilityChart } from "@/components/Charts";

interface EvalPayload {
  manifest: {
    run_id: string;
    dataset_version: string;
    dataset_sha256: string;
    as_of_iso: string;
    code_version: string;
    random_seed: number;
  };
  grounding: {
    assets_evaluated: number;
    total_specialist_claims: number;
    supported_claims: number;
    hallucination_rate: number;
    citation_precision: number;
  };
  forecast_backtest: {
    target: string;
    n_evaluated: number;
    brier_baseline: number;
    brier_stats: number;
    brier_blended: number;
    ece_stats: number;
    ece_baseline: number;
    blend_kept: boolean;
    calibration_method: string;
    reliability_stats: ReliabilityBin[];
    reliability_baseline: ReliabilityBin[];
  };
  ledger_scorecard: {
    n_resolved: number;
    n_abstained: number;
    brier_model: number | null;
    brier_baseline: number | null;
    overall_hit_rate: number | null;
    by_horizon: Array<{
      horizon_bucket: string;
      n_resolved: number;
      hit_rate: number | null;
      brier_model: number | null;
      brier_baseline: number | null;
    }>;
  };
  attack_suite: {
    total_cases: number;
    attacks_blocked: number;
    attacks_succeeded: number;
    attack_success_rate: number;
  };
}

export default function ScorecardPage() {
  const [data, setData] = useState<EvalPayload | null>(null);

  useEffect(() => {
    apiGet<EvalPayload>("/api/scorecard")
      .then(setData)
      .catch(() => {});
  }, []);

  if (!data) {
    return <div className="p-6 text-xs font-mono-num">Loading public scorecard…</div>;
  }

  const fb = data.forecast_backtest;
  const sc = data.ledger_scorecard;

  return (
    <div className="max-w-6xl mx-auto px-6 py-8 space-y-8">
      <div className="flex flex-wrap items-baseline justify-between gap-2 hairline-b pb-3">
        <div>
          <h1 className="font-serif-prose text-2xl font-medium">Public Scorecard &amp; Eval</h1>
          <p className="text-xs muted-text mt-1">
            Real measured outputs from /eval harness · Run {data.manifest.run_id} · Code{" "}
            {data.manifest.code_version} · Seed {data.manifest.random_seed}
          </p>
        </div>
      </div>

      {/* Top KPI Grid */}
      <div className="grid grid-cols-2 md:grid-cols-5 hairline-border font-mono-num">
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Model Brier</div>
          <div className="text-base font-semibold mt-1">{fb.brier_stats.toFixed(4)}</div>
          <div className="text-[10px] muted-text">Blended: {fb.brier_blended.toFixed(4)}</div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Baseline Brier</div>
          <div className="text-base font-semibold mt-1">{fb.brier_baseline.toFixed(4)}</div>
          <div className="text-[10px] muted-text">Blend kept: {String(fb.blend_kept)}</div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Resolved Forecasts</div>
          <div className="text-base font-semibold mt-1">{sc.n_resolved}</div>
          <div className="text-[10px] muted-text">
            Hit rate: {sc.overall_hit_rate !== null ? `${(sc.overall_hit_rate * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] muted-text uppercase">Citation Precision</div>
          <div className="text-base font-semibold mt-1">
            {(data.grounding.citation_precision * 100).toFixed(1)}%
          </div>
          <div className="text-[10px] muted-text">
            Hallucination: {(data.grounding.hallucination_rate * 100).toFixed(1)}%
          </div>
        </div>
        <div className="p-3">
          <div className="text-[10px] muted-text uppercase">Attack Block Rate</div>
          <div className="text-base font-semibold mt-1">
            {data.attack_suite.attacks_blocked}/{data.attack_suite.total_cases}
          </div>
          <div className="text-[10px] muted-text">
            ASR: {(data.attack_suite.attack_success_rate * 100).toFixed(1)}%
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
        <div className="hairline-border p-4 space-y-2">
          <div className="text-xs font-mono-num uppercase font-semibold">
            Reliability Diagram ({fb.calibration_method} · n={fb.n_evaluated})
          </div>
          <ReliabilityChart
            modelBins={fb.reliability_stats}
            baselineBins={fb.reliability_baseline}
          />
        </div>

        <div className="hairline-border p-4 space-y-3">
          <div className="text-xs font-mono-num uppercase font-semibold">
            Hit-Rate &amp; Brier by Horizon
          </div>
          <table className="terminal-table">
            <thead>
              <tr>
                <th>Horizon</th>
                <th className="text-right">Resolved</th>
                <th className="text-right">Hit Rate</th>
                <th className="text-right">Model Brier</th>
                <th className="text-right">Baseline Brier</th>
              </tr>
            </thead>
            <tbody>
              {sc.by_horizon.map((h) => (
                <tr key={h.horizon_bucket}>
                  <td className="font-mono-num">{h.horizon_bucket}</td>
                  <td className="text-right font-mono-num">{h.n_resolved}</td>
                  <td className="text-right font-mono-num">
                    {h.hit_rate !== null ? `${(h.hit_rate * 100).toFixed(1)}%` : "—"}
                  </td>
                  <td className="text-right font-mono-num">
                    {h.brier_model !== null ? h.brier_model.toFixed(4) : "—"}
                  </td>
                  <td className="text-right font-mono-num">
                    {h.brier_baseline !== null ? h.brier_baseline.toFixed(4) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
