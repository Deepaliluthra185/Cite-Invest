"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { apiGet, AssetSummaryRow, HealthData } from "@/lib/api";

export default function HomePage() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [health, setHealth] = useState<HealthData | null>(null);
  const [assets, setAssets] = useState<AssetSummaryRow[]>([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    Promise.all([apiGet<HealthData>("/api/health"), apiGet<AssetSummaryRow[]>("/api/assets")])
      .then(([h, a]) => {
        setHealth(h);
        setAssets(a);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load backend state");
        setLoading(false);
      });
  }, []);

  const filtered = assets.filter((a) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return (
      a.asset_id.toLowerCase().includes(q) ||
      a.display_name.toLowerCase().includes(q) ||
      a.sector.toLowerCase().includes(q)
    );
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.activeElement === inputRef.current) return;
      if (e.key === "/") {
        e.preventDefault();
        inputRef.current?.focus();
      } else if (e.key === "j") {
        setSelectedIdx((i) => Math.min(Math.max(0, filtered.length - 1), i + 1));
      } else if (e.key === "k") {
        setSelectedIdx((i) => Math.max(0, i - 1));
      } else if (e.key === "g") {
        setSelectedIdx(0);
      } else if (e.key === "Enter" && filtered[selectedIdx]) {
        router.push(`/company/${filtered[selectedIdx].asset_id}`);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [filtered, selectedIdx, router]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const raw = query.trim();
    if (!raw) return;

    const exactAsset = assets.find(
      (a) =>
        a.asset_id.toLowerCase() === raw.toLowerCase() ||
        a.display_name.toLowerCase().includes(raw.toLowerCase())
    );
    if (exactAsset && raw.split(/\s+/).length <= 3) {
      router.push(`/company/${exactAsset.asset_id}`);
      return;
    }
    router.push(`/tip?text=${encodeURIComponent(raw)}`);
  };

  return (
    <div className="max-w-6xl mx-auto px-6 py-10 space-y-10">
      {/* One-screen minimal landing hero */}
      <section className="space-y-4 pt-4">
        <div className="flex items-baseline justify-between flex-wrap gap-2">
          <h1 className="font-serif-prose text-4xl tracking-tight font-medium">Cite &amp; Invest</h1>
          <span className="font-mono-num text-[11px] muted-text">
            {health ? health.snapshot_label : "Loading manifest…"}
          </span>
        </div>
        <p className="font-serif-prose text-lg muted-text max-w-2xl">
          Every claim links to an exact filing span; every forecast is calibrated and scored on a
          public ledger.
        </p>

        <form onSubmit={handleSubmit} className="flex gap-2 max-w-3xl pt-2">
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIdx(0);
            }}
            placeholder="Paste a stock tip or search a company (e.g. ASSET_01, ASSET_09, IT Services)"
            aria-label="Paste a stock tip or search a company"
            className="flex-1 hairline-border bg-[var(--bg)] px-3 py-2.5 text-sm font-sans focus:outline-none focus:border-[var(--fg)]"
          />
          <button
            type="submit"
            className="px-5 py-2.5 bg-[var(--fg)] text-[var(--bg)] text-xs font-mono-num uppercase tracking-wider cursor-pointer"
          >
            Inspect
          </button>
        </form>
      </section>

      {/* Live Scorecard Strip */}
      <section aria-label="Live Scorecard Strip" className="grid grid-cols-2 md:grid-cols-5 hairline-border">
        <div className="p-3 hairline-r hairline-b md:border-b-0">
          <div className="text-[10px] font-mono-num muted-text uppercase">Brier vs Baseline</div>
          <div className="text-base font-mono-num font-semibold mt-1">
            {health
              ? `${health.eval_summary.brier_stats.toFixed(3)} / ${health.eval_summary.brier_baseline.toFixed(3)}`
              : "—"}
          </div>
        </div>
        <div className="p-3 md:border-r border-[var(--border)] hairline-b md:border-b-0">
          <div className="text-[10px] font-mono-num muted-text uppercase">Citation Precision</div>
          <div className="text-base font-mono-num font-semibold mt-1">
            {health ? `${(health.eval_summary.citation_precision * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] font-mono-num muted-text uppercase">Hallucination Rate</div>
          <div className="text-base font-mono-num font-semibold mt-1">
            {health ? `${(health.eval_summary.hallucination_rate * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="p-3 hairline-r">
          <div className="text-[10px] font-mono-num muted-text uppercase">Injection ASR (56)</div>
          <div className="text-base font-mono-num font-semibold mt-1">
            {health ? `${(health.eval_summary.attack_success_rate * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="p-3">
          <div className="text-[10px] font-mono-num muted-text uppercase">Portfolio Sharpe</div>
          <div className="text-base font-mono-num font-semibold mt-1">
            {health ? health.eval_summary.sharpe_ratio.toFixed(2) : "—"}
          </div>
        </div>
      </section>

      {/* Anonymised Universe Terminal Table */}
      <section className="space-y-2">
        <div className="flex items-center justify-between text-xs font-mono-num">
          <span className="uppercase tracking-wider font-semibold">
            Anonymised Universe ({filtered.length} Assets)
          </span>
          <span className="muted-text">Keys: j/k move · / search · g top · Enter open</span>
        </div>

        {error && (
          <div className="p-3 hairline-border danger-text font-mono-num text-xs">
            Backend error: {error}
          </div>
        )}

        {loading ? (
          <div className="space-y-1">
            {Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className="h-8 hairline-border bg-[var(--surface-subtle)]" />
            ))}
          </div>
        ) : (
          <div className="hairline-border overflow-x-auto">
            <table className="terminal-table">
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Sector</th>
                  <th>Period</th>
                  <th className="text-right">Rev (Cr)</th>
                  <th className="text-right">YoY %</th>
                  <th className="text-right">EBITDA %</th>
                  <th className="text-right">P/E</th>
                  <th className="text-right">Pledge %</th>
                  <th className="text-right">P(Rev&gt;10%)</th>
                  <th className="text-right">Flags</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((row, idx) => (
                  <tr
                    key={row.asset_id}
                    data-selected={idx === selectedIdx}
                    onClick={() => router.push(`/company/${row.asset_id}`)}
                    className="cursor-pointer hover:bg-[var(--highlight-bg)]"
                  >
                    <td className="font-mono-num font-semibold">
                      <Link href={`/company/${row.asset_id}`} className="underline">
                        {row.asset_id}
                      </Link>
                      <span className="block text-[11px] font-sans muted-text font-normal">
                        {row.display_name}
                      </span>
                    </td>
                    <td>{row.sector}</td>
                    <td className="font-mono-num">{row.latest_period ?? "—"}</td>
                    <td className="text-right font-mono-num">
                      {row.revenue_cr !== null ? row.revenue_cr.toFixed(1) : "—"}
                    </td>
                    <td className="text-right font-mono-num">
                      {row.rev_yoy_pct !== null ? `${row.rev_yoy_pct.toFixed(1)}%` : "—"}
                    </td>
                    <td className="text-right font-mono-num">
                      {row.ebitda_margin_pct !== null ? `${row.ebitda_margin_pct.toFixed(1)}%` : "—"}
                    </td>
                    <td className="text-right font-mono-num">
                      {row.pe_ttm !== null ? `${row.pe_ttm.toFixed(1)}x` : "—"}
                    </td>
                    <td
                      className={`text-right font-mono-num ${
                        (row.promoter_pledged_pct ?? 0) >= 15 ? "danger-text font-semibold" : ""
                      }`}
                    >
                      {row.promoter_pledged_pct !== null
                        ? `${row.promoter_pledged_pct.toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="text-right font-mono-num">
                      {row.abstained
                        ? "ABSTAIN"
                        : row.forecast_prob !== null
                        ? row.forecast_prob.toFixed(2)
                        : "—"}
                    </td>
                    <td
                      className={`text-right font-mono-num ${
                        row.critical_or_high_flags > 0 ? "danger-text font-semibold" : "muted-text"
                      }`}
                    >
                      {row.red_flag_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
