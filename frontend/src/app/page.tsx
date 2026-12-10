"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  apiGet,
  AssetSummaryRow,
  DocumentRecord,
  LanguageCode,
  RedFlagItem,
  TextSpan,
} from "@/lib/api";
import {
  buildAssetThesisSummary,
  LANGUAGE_OPTIONS,
  RED_FLAG_LABELS,
} from "@/lib/i18n";
import { StatusMark } from "@/components/StatusMark";
import { PdfSpanViewer } from "@/components/PdfSpanViewer";

export default function ResearchHomePage() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [lang, setLang] = useState<LanguageCode>("en");
  const [filterMode, setFilterMode] = useState<"all" | "flags" | "conviction">("all");
  const [assets, setAssets] = useState<AssetSummaryRow[]>([]);
  const [flagsByAsset, setFlagsByAsset] = useState<Record<string, RedFlagItem[]>>({});
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [tracedAssetId, setTracedAssetId] = useState<string | null>(null);
  const [viewerData, setViewerData] = useState<{
    docs: DocumentRecord[];
    span: TextSpan | null;
  } | null>(null);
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
      if (viewerData && e.key === "Escape") {
        setViewerData(null);
        return;
      }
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
  }, [filtered, selectedIdx, router, viewerData]);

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

  const openFilingViewer = async (row: AssetSummaryRow) => {
    const period = row.latest_period || "FY26_Q4";
    const docId = `DOC_${row.asset_id}_${period}_FIN`;
    const spanId = `SPAN_${row.asset_id}_${period}_REV`;
    try {
      const res = await apiGet<{ document: DocumentRecord; spans: TextSpan[] }>(
        `/api/documents/${encodeURIComponent(docId)}`
      );
      const sp = res.spans.find((s) => s.span_id === spanId) ?? res.spans[0] ?? null;
      setViewerData({ docs: [res.document], span: sp });
    } catch {
      router.push(`/company/${row.asset_id}`);
    }
  };

  const leadAsset = filtered[0] ?? null;
  const secondaryAssets = filtered.slice(1);

  const renderAssetBadge = (row: AssetSummaryRow, isVerdict = false) => {
    const probPct = row.forecast_prob !== null ? Math.round(row.forecast_prob * 100) : null;
    if (row.abstained || probPct === null) {
      return (
        <StatusMark
          status="Unverifiable"
          text="Holding Cash — Insufficient Evidence"
          verdictStamp={isVerdict}
        />
      );
    }
    return (
      <StatusMark
        status="Supported"
        text={`${probPct}% Probability`}
        verdictStamp={isVerdict}
      />
    );
  };

  return (
    <div className="max-w-6xl mx-auto px-6 py-8 space-y-8">
      {/* Broadsheet Masthead & Controls */}
      <section className="space-y-5 pb-6 hairline-b">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <div className="text-[10px] font-mono-num uppercase tracking-widest muted-text">
              Research Desk · Point-in-Time Verified Filings
            </div>
            <h1 className="font-serif-prose text-3xl sm:text-4xl font-medium tracking-tight mt-1">
              Evidence-First Equity Research
            </h1>
          </div>
          <div className="text-[11px] font-mono-num muted-text">
            {assets.length} Anonymised Assets · Zero Advisory Language
          </div>
        </div>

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
              placeholder="Search ASSET_01..ASSET_10, sector, or paste a WhatsApp tip…"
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

            <div
              data-tour="language-toggle"
              className="flex hairline-border text-xs font-mono-num bg-[var(--bg)]"
              role="group"
              aria-label="Summary language"
            >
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
      </section>

      {error && (
        <div className="p-4 hairline-border danger-text text-xs font-mono-num">{error}</div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 hairline-border">
          <div className="lg:col-span-7 h-72 hairline-r bg-[var(--surface-subtle)]" />
          <div className="lg:col-span-5 h-72 bg-[var(--surface-subtle)]" />
        </div>
      ) : (
        /* ASYMMETRIC SWISS BROADSHEET GRID (1px hairline divisions, no generic SaaS cards) */
        <div className="hairline-border">
          {/* Top Broadsheet Row: 7/12 Lead Filing Brief + 5/12 Guided Desk Dispatches */}
          <div className="grid grid-cols-1 lg:grid-cols-12 hairline-b">
            {/* Lead Story: Featured Asset */}
            <div className="lg:col-span-7 p-6 sm:p-7 lg:border-r border-[var(--border)] flex flex-col justify-between space-y-5">
              {leadAsset ? (
                (() => {
                  const leadFlags = flagsByAsset[leadAsset.asset_id] || [];
                  const hasSevere = leadFlags.some(
                    (f) => f.severity === "critical" || f.severity === "high"
                  );
                  const thesis = buildAssetThesisSummary(leadAsset, leadFlags, lang);

                  return (
                    <>
                      <div className="space-y-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono-num text-[11px] uppercase tracking-wider muted-text">
                            Lead Filing Brief · {leadAsset.asset_id} · {leadAsset.sector}
                          </span>
                          <span className="font-mono-num text-[11px] muted-text">
                            {leadAsset.latest_period ?? "—"}
                          </span>
                        </div>

                        {leadFlags.length > 0 && (
                          <div
                            className={`py-2 px-3 hairline-border text-xs font-mono-num flex items-center justify-between ${
                              hasSevere ? "danger-text" : "muted-text"
                            }`}
                          >
                            <span>
                              ✕ {leadFlags.length} Flag:{" "}
                              {RED_FLAG_LABELS[leadFlags[0].category] || leadFlags[0].category}
                            </span>
                            <span className="uppercase">{leadFlags[0].severity}</span>
                          </div>
                        )}

                        <div
                          data-tour="thesis-verdict"
                          data-traced={tracedAssetId === leadAsset.asset_id}
                          className="evidence-trace-box p-3 -mx-3 space-y-3"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <h2 className="font-serif-prose text-2xl sm:text-3xl font-medium">
                              <Link href={`/company/${leadAsset.asset_id}`} className="hover:underline">
                                {leadAsset.display_name}
                              </Link>
                            </h2>
                            {renderAssetBadge(leadAsset, true)}
                          </div>

                          <p className="font-serif-prose italic text-base sm:text-lg leading-relaxed">
                            &ldquo;{thesis}&rdquo;
                          </p>

                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <button
                              type="button"
                              data-tour="citation-pill"
                              onMouseEnter={() => setTracedAssetId(leadAsset.asset_id)}
                              onMouseLeave={() => setTracedAssetId(null)}
                              onFocus={() => setTracedAssetId(leadAsset.asset_id)}
                              onBlur={() => setTracedAssetId(null)}
                              onClick={() => openFilingViewer(leadAsset)}
                              className="evidence-pill font-mono-num text-[11px] px-2.5 py-1 hairline-border cursor-pointer"
                            >
                              [Filing p.1 ■]
                            </button>
                            <span className="text-[11px] font-mono-num muted-text">
                              Click to inspect highlighted filing span
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="pt-4 hairline-t flex flex-wrap items-center justify-between gap-4">
                        <div className="grid grid-cols-4 gap-5 text-xs font-mono-num">
                          <div>
                            <div className="muted-text text-[10px]">REVENUE</div>
                            <div className="font-semibold">
                              {leadAsset.revenue_cr !== null
                                ? `₹${leadAsset.revenue_cr.toFixed(0)} Cr`
                                : "—"}
                            </div>
                          </div>
                          <div>
                            <div className="muted-text text-[10px]">YOY</div>
                            <div className="font-semibold">
                              {leadAsset.rev_yoy_pct !== null
                                ? `${leadAsset.rev_yoy_pct.toFixed(1)}%`
                                : "—"}
                            </div>
                          </div>
                          <div>
                            <div className="muted-text text-[10px]">EBITDA</div>
                            <div className="font-semibold">
                              {leadAsset.ebitda_margin_pct !== null
                                ? `${leadAsset.ebitda_margin_pct.toFixed(1)}%`
                                : "—"}
                            </div>
                          </div>
                          <div>
                            <div className="muted-text text-[10px]">P/E TTM</div>
                            <div className="font-semibold">
                              {leadAsset.pe_ttm !== null ? `${leadAsset.pe_ttm.toFixed(1)}x` : "—"}
                            </div>
                          </div>
                        </div>

                        <Link
                          href={`/company/${leadAsset.asset_id}`}
                          className="font-mono-num text-xs underline font-semibold"
                        >
                          Open Full Report →
                        </Link>
                      </div>
                    </>
                  );
                })()
              ) : (
                <div className="text-xs font-mono-num muted-text py-10">
                  No matching assets for current filter.
                </div>
              )}
            </div>

            {/* Right 5/12 Column: Guided Desk Dispatches */}
            <aside className="lg:col-span-5 flex flex-col divide-y divide-[var(--border)] border-t lg:border-t-0 border-[var(--border)]">
              <div className="px-5 py-3 bg-[var(--surface-subtle)] text-[10px] font-mono-num uppercase tracking-widest muted-text">
                Guided Walkthrough Presets
              </div>

              <Link
                href="/company/ASSET_01"
                className="p-5 hover:bg-[var(--highlight-bg)] transition-colors space-y-1.5 block flex-1"
              >
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  01 · Verified Filing Desk
                </div>
                <div className="font-serif-prose text-lg font-medium">
                  Inspect a Verified Company (ASSET_01) →
                </div>
                <p className="text-xs muted-text">
                  Bull vs. Bear debate, Judge&apos;s takeaway, and click-to-verify PDF spans.
                </p>
              </Link>

              <Link
                href="/tip?preset=pump"
                className="p-5 hover:bg-[var(--highlight-bg)] transition-colors space-y-1.5 block flex-1"
              >
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  02 · Rumor &amp; Injection Defense
                </div>
                <div className="font-serif-prose text-lg font-medium">
                  Verify a Suspicious WhatsApp Tip →
                </div>
                <p className="text-xs muted-text">
                  Quarantine prompt injections and test viral claims against Tier-1 filings.
                </p>
              </Link>

              <Link
                href="/portfolio?shock=crude"
                className="p-5 hover:bg-[var(--highlight-bg)] transition-colors space-y-1.5 block flex-1"
              >
                <div className="text-[10px] font-mono-num uppercase muted-text">
                  03 · Deterministic Risk Engine
                </div>
                <div className="font-serif-prose text-lg font-medium">
                  Simulate a Crude Oil Market Shock →
                </div>
                <p className="text-xs muted-text">
                  Inspect fractional Kelly cash reserves and trigger a zero-LLM shock replay.
                </p>
              </Link>
            </aside>
          </div>

          {/* Broadsheet Remaining Assets Grid (2-column hairline matrix) */}
          {secondaryAssets.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2">
              {secondaryAssets.map((row, sIdx) => {
                const realIdx = sIdx + 1;
                const flags = flagsByAsset[row.asset_id] || [];
                const hasSevere = flags.some(
                  (f) => f.severity === "critical" || f.severity === "high"
                );
                const thesis = buildAssetThesisSummary(row, flags, lang);
                const isRightCol = sIdx % 2 === 1;

                return (
                  <article
                    key={row.asset_id}
                    data-selected={realIdx === selectedIdx}
                    data-traced={tracedAssetId === row.asset_id}
                    className={`evidence-trace-box p-6 flex flex-col justify-between space-y-4 border-b border-[var(--border)] ${
                      !isRightCol ? "md:border-r border-[var(--border)]" : ""
                    } ${realIdx === selectedIdx ? "bg-[var(--highlight-bg)]" : ""}`}
                  >
                    <div className="space-y-3">
                      {flags.length > 0 && (
                        <div
                          className={`pb-2 hairline-b text-[11px] font-mono-num flex items-center justify-between gap-2 ${
                            hasSevere ? "danger-text font-semibold" : "muted-text"
                          }`}
                        >
                          <span>
                            ✕ {flags.length} Red Flag{flags.length > 1 ? "s" : ""}:{" "}
                            {flags
                              .map((f) => RED_FLAG_LABELS[f.category] || f.category)
                              .slice(0, 2)
                              .join(" · ")}
                          </span>
                          <span className="uppercase">{flags[0].severity}</span>
                        </div>
                      )}

                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <div className="font-mono-num text-[11px] muted-text">
                            {row.asset_id} · {row.sector} · {row.latest_period ?? "—"}
                          </div>
                          <h3 className="font-serif-prose text-xl font-medium mt-0.5">
                            <Link href={`/company/${row.asset_id}`} className="hover:underline">
                              {row.display_name}
                            </Link>
                          </h3>
                        </div>
                        {renderAssetBadge(row, false)}
                      </div>

                      <p className="font-serif-prose italic text-sm leading-relaxed">
                        &ldquo;{thesis}&rdquo;
                      </p>
                    </div>

                    <div className="pt-3 hairline-t flex flex-wrap items-center justify-between gap-3">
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

                      <div className="flex items-center gap-2 shrink-0">
                        <button
                          type="button"
                          onMouseEnter={() => setTracedAssetId(row.asset_id)}
                          onMouseLeave={() => setTracedAssetId(null)}
                          onClick={() => openFilingViewer(row)}
                          className="evidence-pill font-mono-num text-[11px] px-2 py-0.5 hairline-border cursor-pointer"
                        >
                          [Filing p.1 ■]
                        </button>
                        <Link
                          href={`/company/${row.asset_id}`}
                          className="text-xs font-mono-num underline"
                        >
                          Report →
                        </Link>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Slide-over Source Span Viewer Modal from Home pills */}
      {viewerData && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/30"
          role="dialog"
          aria-modal="true"
          aria-label="Source Filing Viewer"
        >
          <div className="w-full max-w-2xl h-full bg-[var(--bg)] text-[var(--fg)] hairline-l flex flex-col">
            <div className="px-4 py-3 hairline-b flex items-center justify-between">
              <span className="font-mono-num text-xs font-semibold">
                SOURCE FILING {viewerData.span ? `· ${viewerData.span.span_id}` : ""}
              </span>
              <button
                type="button"
                onClick={() => setViewerData(null)}
                className="hairline-border px-2.5 py-1 text-xs font-mono-num cursor-pointer"
              >
                Close [Esc]
              </button>
            </div>
            <div className="flex-1 min-h-0">
              <PdfSpanViewer documents={viewerData.docs} selectedSpan={viewerData.span} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
