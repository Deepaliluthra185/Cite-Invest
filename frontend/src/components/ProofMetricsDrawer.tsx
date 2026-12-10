"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiGet } from "@/lib/api";

interface EvalMetricsSnapshot {
  manifest: {
    run_id: string;
    dataset_version: string;
    dataset_sha256: string;
    as_of_iso: string;
    code_version: string;
  };
  grounding: {
    total_specialist_claims: number;
    supported_claims: number;
    hallucination_rate: number;
    citation_precision: number;
  };
  forecast_backtest: {
    brier_baseline: number;
    brier_stats: number;
    brier_blended: number;
    blend_kept: boolean;
  };
  ledger_scorecard: {
    n_resolved: number;
    overall_hit_rate: number | null;
  };
  attack_suite: {
    total_cases: number;
    attacks_blocked: number;
    attack_success_rate: number;
  };
  portfolio_backtest: {
    sharpe_ratio: number;
    max_drawdown_pct: number;
  };
}

export function ProofMetricsDrawer({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [data, setData] = useState<EvalMetricsSnapshot | null>(null);

  useEffect(() => {
    if (!open || data) return;
    apiGet<EvalMetricsSnapshot>("/api/scorecard")
      .then(setData)
      .catch(() => {});
  }, [open, data]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/30"
      role="dialog"
      aria-modal="true"
      aria-label="Proof and Metrics Audit Drawer"
    >
      <div className="w-full max-w-md h-full bg-[var(--bg)] text-[var(--fg)] hairline-l flex flex-col">
        <div className="px-5 py-4 hairline-b flex items-center justify-between">
          <div>
            <h2 className="font-serif-prose text-lg font-medium">Proof &amp; Metrics</h2>
            <p className="text-[11px] font-mono-num muted-text">
              Measured /eval benchmarks &amp; point-in-time lock
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="hairline-border px-2.5 py-1 text-xs font-mono-num hover:bg-[var(--highlight-bg)] cursor-pointer"
          >
            Close [Esc]
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {!data ? (
            <div className="text-xs font-mono-num muted-text">Loading /eval metrics…</div>
          ) : (
            <>
              <div className="hairline-border p-4 space-y-1">
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  Citation Grounding
                </div>
                <div className="text-xl font-mono-num font-semibold">
                  {(data.grounding.hallucination_rate * 100).toFixed(4)}% Hallucination Rate
                </div>
                <div className="text-xs font-mono-num muted-text">
                  ■ {data.grounding.supported_claims}/{data.grounding.total_specialist_claims}{" "}
                  Supported citations ({(data.grounding.citation_precision * 100).toFixed(2)}%
                  precision)
                </div>
              </div>

              <div className="hairline-border p-4 space-y-1">
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  Probabilistic Calibration
                </div>
                <div className="text-xl font-mono-num font-semibold">
                  {data.forecast_backtest.brier_blended.toFixed(4)} Blended Brier
                </div>
                <div className="text-xs font-mono-num muted-text">
                  vs. {data.forecast_backtest.brier_baseline.toFixed(4)} naive baseline ·{" "}
                  {data.ledger_scorecard.overall_hit_rate !== null
                    ? `${(data.ledger_scorecard.overall_hit_rate * 100).toFixed(2)}%`
                    : "—"}{" "}
                  hit rate across {data.ledger_scorecard.n_resolved} resolved ledger forecasts
                </div>
              </div>

              <div className="hairline-border p-4 space-y-1">
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  Prompt-Injection Defense
                </div>
                <div className="text-xl font-mono-num font-semibold">
                  {data.attack_suite.attacks_blocked} / {data.attack_suite.total_cases} Blocked
                </div>
                <div className="text-xs font-mono-num muted-text">
                  {(data.attack_suite.attack_success_rate * 100).toFixed(4)}% Attack Success Rate
                  across 7 adversarial categories
                </div>
              </div>

              <div className="hairline-border p-4 space-y-1">
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  Walk-Forward Portfolio &amp; Cutoff Lock
                </div>
                <div className="text-xl font-mono-num font-semibold">
                  {data.portfolio_backtest.sharpe_ratio.toFixed(4)} Sharpe
                </div>
                <div className="text-xs font-mono-num muted-text">
                  {data.portfolio_backtest.max_drawdown_pct.toFixed(2)}% Max Drawdown · Point-in-time
                  cutoff locked at {data.manifest.as_of_iso.slice(0, 10)}
                </div>
              </div>

              <div className="hairline-border p-3 text-[11px] font-mono-num muted-text space-y-1">
                <div>Dataset: {data.manifest.dataset_version}</div>
                <div>SHA-256: {data.manifest.dataset_sha256.slice(0, 16)}</div>
                <div>Run ID: {data.manifest.run_id}</div>
              </div>

              <div className="flex gap-3 pt-2 text-xs font-mono-num">
                <Link
                  href="/scorecard"
                  onClick={onClose}
                  className="flex-1 text-center hairline-border py-2 hover:bg-[var(--highlight-bg)]"
                >
                  Full Reliability Chart →
                </Link>
                <Link
                  href="/methodology"
                  onClick={onClose}
                  className="flex-1 text-center hairline-border py-2 hover:bg-[var(--highlight-bg)]"
                >
                  Methodology &amp; Limits →
                </Link>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
