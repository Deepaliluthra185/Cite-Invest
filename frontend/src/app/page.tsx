"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { apiGet, AssetSummaryRow, LanguageCode, RedFlagItem } from "@/lib/api";
import {
  buildAssetThesisSummary,
  LANGUAGE_OPTIONS,
  RED_FLAG_LABELS,
} from "@/lib/i18n";

export default function ResearchHomePage() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [lang, setLang] = useState<LanguageCode>("en");
  const [filterMode, setFilterMode] = useState<"all" | "flags" | "conviction">("all");
  const [assets, setAssets] = useState<AssetSummaryRow[]>([]);
  const [flagsByAsset, setFlagsByAsset] = useState<Record<string, RedFlagItem[]>>({});
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    Promise.all([
      apiGet<AssetSummaryRow[]>("/api/assets"),
      apiGet<RedFlagItem[]>("/api/red-flags"),
    ])
      .then(([assetRows, flagRows]) => {
        setAssets(assetRows);
        const grouped: Record<string, RedFlagItem[]> = {};
        for (const f of flagRows) {
          grouped[f.asset_id] = grouped[f.asset_id] || [];
          grouped[f.asset_id].push(f);
        }
        setFlagsByAsset(grouped);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load research universe");
        setLoading(false);
      });
  }, []);

  const filtered = assets.filter((a) => {
    const q = query.trim().toLowerCase();
    if (q) {
      const hit =
        a.asset_id.toLowerCase().includes(q) ||
        a.display_name.toLowerCase().includes(q) ||
        a.sector.toLowerCase().includes(q);
      if (!hit) return false;
    }
    if (filterMode === "flags") return a.red_flag_count > 0;
    if (filterMode === "conviction") return !a.abstained && (a.forecast_prob ?? 0) >= 0.65;
    return true;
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

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const raw = query.trim();
    if (!raw) return;
    const match = assets.find(
      (a) =>
        a.asset_id.toLowerCase() === raw.toLowerCase() ||
        a.display_name.toLowerCase().includes(raw.toLowerCase())
    );
    if (match && raw.split(/\s+/).length <= 3) {
      router.push(`/company/${match.asset_id}`);
      return;
    }
    if (raw.split(/\s+/).length >= 5) {
      router.push(`/tip?text=${encodeURIComponent(raw)}`);
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-6 py-10 space-y-10">
      {/* Intro & Guided Demo Strip */}
      <section className="space-y-6">
        <div className="space-y-2 max-w-3xl">
          <h1 className="font-serif-prose text-3xl sm:text-4xl font-medium tracking-tight">
            Evidence-First Equity Research
          </h1>
          <p className="font-serif-prose text-base sm:text-lg muted-text">
            Every claim links to an exact filing span; every probability is calibrated against
            historical base rates. Educational research only.
          </p>
        </div>

        {/* 3 Guided Demo Preset Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Link
            href="/company/ASSET_01"
            className="hairline-border p-5 hover:bg-[var(--highlight-bg)] transition-colors space-y-2 block"
          >
            <div className="text-[10px] font-mono-num uppercase muted-text">
              Demo 01 · Filing Research
            </div>
            <div className="font-serif-prose text-lg font-medium">
              Inspect a Verified Company (ASSET_01)
            </div>
            <p className="text-xs muted-text">
              Read the Bull vs. Bear debate, Judge&apos;s takeaway, and click any [Filing ■] pill
              to jump into the source PDF.
            </p>
          </Link>

          <Link
            href="/tip?preset=pump"
            className="hairline-border p-5 hover:bg-[var(--highlight-bg)] transition-colors space-y-2 block"
          >
            <div className="text-[10px] font-mono-num uppercase muted-text">
              Demo 02 · Rumor Defense
            </div>
            <div className="font-serif-prose text-lg font-medium">
              Verify a Suspicious WhatsApp Tip
            </div>
            <p className="text-xs muted-text">
              Test a viral stock tip with embedded prompt injection and see filings expose false
              claims.
            </p>
          </Link>

          <Link
            href="/portfolio?shock=crude"
            className="hairline-border p-5 hover:bg-[var(--highlight-bg)] transition-colors space-y-2 block"
          >
            <div className="text-[10px] font-mono-num uppercase muted-text">
              Demo 03 · Risk &amp; Shock
            </div>
            <div className="font-serif-prose text-lg font-medium">
              Simulate a Crude Oil Market Shock
            </div>
            <p className="text-xs muted-text">
              Inspect rule-based fractional Kelly cash reserves and trigger a zero-LLM shock
              rebalance.
            </p>
          </Link>
        </div>
      </section>

      {/* Search, Filters & Inline Language Switcher */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <form onSubmit={handleSearchSubmit} className="flex flex-1 min-w-[260px] gap-2">
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setSelectedIdx(0);
              }}
              placeholder="Search ASSET_01..ASSET_10, sector, or paste a long tip…"
              aria-label="Search companies or paste a tip"
              className="flex-1 hairline-border bg-[var(--bg)] px-3 py-2 text-sm focus:outline-none focus:border-[var(--fg)]"
            />
          </form>

          <div className="flex flex-wrap items-center gap-3">
            <div className="flex hairline-border text-xs font-mono-num" role="group" aria-label="Asset filter">
              {(
                [
                  { id: "all", label: `All (${assets.length})` },
                  { id: "flags", label: "Red Flags" },
                  { id: "conviction", label: "High Prob" },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => {
                    setFilterMode(f.id);
                    setSelectedIdx(0);
                  }}
                  className={`px-3 py-1.5 cursor-pointer ${
                    filterMode === f.id
                      ? "bg-[var(--fg)] text-[var(--bg)] font-semibold"
                      : "hover:bg-[var(--highlight-bg)]"
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>

            <div className="flex hairline-border text-xs font-mono-num" role="group" aria-label="Summary language">
              {LANGUAGE_OPTIONS.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  onClick={() => setLang(l.code)}
                  className={`px-2.5 py-1.5 cursor-pointer ${
                    lang === l.code
                      ? "bg-[var(--fg)] text-[var(--bg)] font-semibold"
                      : "hover:bg-[var(--highlight-bg)]"
                  }`}
                >
                  {l.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {error && (
          <div className="p-4 hairline-border danger-text text-xs font-mono-num">{error}</div>
        )}

        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-52 hairline-border bg-[var(--surface-subtle)]" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {filtered.map((row, idx) => {
              const flags = flagsByAsset[row.asset_id] || [];
              const hasSevereFlag = flags.some(
                (f) => f.severity === "critical" || f.severity === "high"
              );
              const probPct =
                row.forecast_prob !== null ? Math.round(row.forecast_prob * 100) : null;
              const thesis = buildAssetThesisSummary(row, flags, lang);

              return (
                <article
                  key={row.asset_id}
                  data-selected={idx === selectedIdx}
                  className={`hairline-border flex flex-col justify-between transition-colors ${
                    idx === selectedIdx ? "bg-[var(--highlight-bg)]" : "bg-[var(--bg)]"
                  }`}
                >
                  {/* Red-Flag Banner if scan_red_flags flagged any of the 5 risk categories */}
                  {flags.length > 0 && (
                    <div
                      className={`px-5 py-2.5 hairline-b text-xs font-mono-num flex items-center justify-between gap-2 ${
                        hasSevereFlag ? "danger-text" : "muted-text"
                      }`}
                    >
                      <span className="font-semibold">
                        ✕ {flags.length} Red Flag{flags.length > 1 ? "s" : ""}:{" "}
                        {flags
                          .map((f) => RED_FLAG_LABELS[f.category] || f.category)
                          .slice(0, 2)
                          .join(" · ")}
                      </span>
                      <span className="shrink-0 uppercase">{flags[0].severity}</span>
                    </div>
                  )}

                  <div className="p-5 space-y-4 flex-1 flex flex-col justify-between">
                    <div className="space-y-3">
                      {/* Header: Name & Conviction Badge */}
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <div className="font-mono-num text-[11px] muted-text">
                            {row.asset_id} · {row.sector} · {row.latest_period ?? "—"}
                          </div>
                          <h2 className="font-serif-prose text-xl font-medium mt-0.5">
                            <Link href={`/company/${row.asset_id}`} className="hover:underline">
                              {row.display_name}
                            </Link>
                          </h2>
                        </div>

                        {row.abstained || probPct === null ? (
                          <span className="hairline-border px-2.5 py-1 text-[11px] font-mono-num muted-text shrink-0">
                            □ Holding Cash — Insufficient Filing Evidence
                          </span>
                        ) : (
                          <span className="hairline-border px-2.5 py-1 text-xs font-mono-num font-semibold shrink-0">
                            ■ {probPct}% Probability
                          </span>
                        )}
                      </div>

                      {/* Plain-English 2-sentence thesis summary */}
                      <p className="font-serif-prose text-sm leading-relaxed text-[var(--fg)]">
                        {thesis}
                      </p>
                    </div>

                    {/* Clean 4-metric tabular row + open action */}
                    <div className="pt-3 hairline-t flex items-center justify-between gap-4">
                      <div className="grid grid-cols-4 gap-3 text-[11px] font-mono-num flex-1">
                        <div>
                          <div className="muted-text text-[10px]">REV</div>
                          <div>{row.revenue_cr !== null ? `${row.revenue_cr.toFixed(0)} Cr` : "—"}</div>
                        </div>
                        <div>
                          <div className="muted-text text-[10px]">YOY</div>
                          <div>{row.rev_yoy_pct !== null ? `${row.rev_yoy_pct.toFixed(1)}%` : "—"}</div>
                        </div>
                        <div>
                          <div className="muted-text text-[10px]">EBITDA</div>
                          <div>
                            {row.ebitda_margin_pct !== null
                              ? `${row.ebitda_margin_pct.toFixed(1)}%`
                              : "—"}
                          </div>
                        </div>
                        <div>
                          <div className="muted-text text-[10px]">P/E</div>
                          <div>{row.pe_ttm !== null ? `${row.pe_ttm.toFixed(1)}x` : "—"}</div>
                        </div>
                      </div>

                      <Link
                        href={`/company/${row.asset_id}`}
                        className="text-xs font-mono-num underline shrink-0"
                      >
                        Read Report →
                      </Link>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
