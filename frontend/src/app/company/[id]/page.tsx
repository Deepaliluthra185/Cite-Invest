"use client";

import React, { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  apiGet,
  CompanyReportPayload,
  LanguageCode,
  TextSpan,
} from "@/lib/api";
import { LANGUAGE_OPTIONS, RED_FLAG_LABELS } from "@/lib/i18n";
import { StatusMark } from "@/components/StatusMark";
import { PdfSpanViewer } from "@/components/PdfSpanViewer";

export default function CompanyReportPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const assetId = params?.id || "ASSET_01";

  const [lang, setLang] = useState<LanguageCode>("en");
  const [data, setData] = useState<CompanyReportPayload | null>(null);
  const [selectedSpan, setSelectedSpan] = useState<TextSpan | null>(null);
  const [tracedSpanId, setTracedSpanId] = useState<string | null>(null);
  const [viewerOpen, setViewerOpen] = useState<boolean>(false);
  const [auditOpen, setAuditOpen] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    apiGet<CompanyReportPayload>(`/api/company/${encodeURIComponent(assetId)}?lang=${lang}`)
      .then((res) => {
        setData(res);
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load company report");
        setLoading(false);
      });
  }, [assetId, lang]);

  useEffect(() => {
    if (!viewerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setViewerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [viewerOpen]);

  const openSpanViewer = (spanId: string) => {
    if (!data) return;
    const sp = data.spans_by_id[spanId];
    if (sp) {
      setSelectedSpan(sp);
      setViewerOpen(true);
    }
  };

  if (loading) {
    return (
      <div className="max-w-5xl mx-auto px-6 py-10 space-y-5">
        <div className="h-10 w-72 hairline-border bg-[var(--surface-subtle)]" />
        <div className="h-40 hairline-border bg-[var(--surface-subtle)]" />
        <div className="h-56 hairline-border bg-[var(--surface-subtle)]" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="max-w-5xl mx-auto px-6 py-10 danger-text font-mono-num text-xs">
        {error ?? "Report unavailable."}
      </div>
    );
  }

  const fc = data.debate.forecast;
  const probPct = fc.probability !== null ? Math.round(fc.probability * 100) : null;
  const bullTurns = data.debate.turns.filter((t) => t.role === "Bull" && t.admitted_by_judge);
  const bearTurns = data.debate.turns.filter(
    (t) => (t.role === "Bear" || t.role === "Skeptic") && t.admitted_by_judge
  );

  const renderSpanPills = (spanIds: string[]) => (
    <div className="flex flex-wrap gap-1.5 pt-1">
      {spanIds.map((sid) => {
        const sp = data.spans_by_id[sid];
        const pg = sp?.page ?? 1;
        return (
          <button
            key={sid}
            type="button"
            onMouseEnter={() => setTracedSpanId(sid)}
            onMouseLeave={() => setTracedSpanId(null)}
            onFocus={() => setTracedSpanId(sid)}
            onBlur={() => setTracedSpanId(null)}
            onClick={() => openSpanViewer(sid)}
            title={`Inspect exact span ${sid}`}
            className="evidence-pill font-mono-num text-[11px] px-2 py-0.5 hairline-border cursor-pointer"
          >
            [Filing p.{pg} ■]
          </button>
        );
      })}
    </div>
  );

  return (
    <div className="max-w-5xl mx-auto px-6 py-8 space-y-8">
      {/* Header breadcrumb & controls */}
      <div className="flex flex-wrap items-start justify-between gap-4 pb-5 hairline-b">
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-xs font-mono-num muted-text">
            <Link href="/" className="underline hover:text-[var(--fg)]">
              ← Research
            </Link>
            <span>/</span>
            <select
              aria-label="Switch company"
              value={assetId}
              onChange={(e) => router.push(`/company/${e.target.value}`)}
              className="hairline-border bg-[var(--bg)] text-[var(--fg)] px-2 py-0.5 font-semibold"
            >
              {Array.from({ length: 10 }, (_, i) => `ASSET_${String(i + 1).padStart(2, "0")}`).map(
                (id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                )
              )}
            </select>
            <span>·</span>
            <span>{data.profile.sector}</span>
            <span>·</span>
            <span>Price: {data.latest_price ? `INR ${data.latest_price.toFixed(2)}` : "—"}</span>
          </div>
          <h1 className="font-serif-prose text-3xl font-medium">{data.profile.display_name}</h1>
        </div>

        <div className="flex items-center gap-2 font-mono-num text-xs">
          <div className="flex hairline-border" role="group" aria-label="Explanation language">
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
          <button
            type="button"
            onClick={() => {
              if (!selectedSpan && data.debate.cited_span_ids[0]) {
                const sp = data.spans_by_id[data.debate.cited_span_ids[0]];
                if (sp) setSelectedSpan(sp);
              }
              setViewerOpen(true);
            }}
            className="hairline-border px-3 py-1.5 hover:bg-[var(--highlight-bg)] cursor-pointer"
          >
            Open Source PDF
          </button>
        </div>
      </div>

      {/* Red-Flag Banner if any */}
      {data.red_flags.length > 0 && (
        <section className="hairline-border p-5 space-y-3">
          <div className="flex items-center justify-between font-mono-num text-xs">
            <span className="danger-text font-semibold uppercase">
              ✕ {data.red_flags.length} Governance / Cash-Flow Red Flag
              {data.red_flags.length > 1 ? "s" : ""} Detected
            </span>
            <span className="muted-text">Tier-1 Exchange Filings</span>
          </div>
          <div className="space-y-2">
            {data.red_flags.map((rf) => (
              <div
                key={rf.flag_id}
                className="flex flex-wrap items-center justify-between gap-2 text-xs pt-2 hairline-t"
              >
                <div className="space-y-0.5">
                  <span
                    className={`font-mono-num font-semibold uppercase mr-2 ${
                      rf.severity === "critical" || rf.severity === "high" ? "danger-text" : ""
                    }`}
                  >
                    [{rf.severity}] {RED_FLAG_LABELS[rf.category] || rf.category}:
                  </span>
                  <span className="font-serif-prose text-sm">{rf.detail}</span>
                </div>
                {renderSpanPills([rf.span_id])}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* TOP LAYER: Plain-English Verdict Card */}
      <section
        data-traced={tracedSpanId !== null && data.debate.cited_span_ids.includes(tracedSpanId)}
        className="evidence-trace-box hairline-border p-6 space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs font-mono-num uppercase muted-text">
            {data.explained.heading} · As of {data.as_of.slice(0, 10)}
          </div>
          {fc.abstained || probPct === null ? (
            <StatusMark
              status="Unverifiable"
              text={`Holding Cash — ${fc.abstain_reason ?? "Insufficient Evidence"}`}
              verdictStamp
            />
          ) : (
            <StatusMark
              status="Supported"
              text={`${probPct}% Probability (>10% YoY Growth)`}
              verdictStamp
            />
          )}
        </div>

        <p className="font-serif-prose italic text-lg leading-relaxed">
          &ldquo;{data.explained.forecast_line}&rdquo;
        </p>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 hairline-t text-[11px] font-mono-num muted-text">
          <span>{data.explained.disclaimer}</span>
          <span>
            Base rate: {(fc.base_rate * 100).toFixed(1)}%
            {fc.uncertainty_halfwidth !== null
              ? ` · Uncertainty ±${(fc.uncertainty_halfwidth * 100).toFixed(1)}%`
              : ""}
          </span>
        </div>
      </section>

      {/* 2-COLUMN BULL (OPTIMIST) VS. BEAR (SKEPTIC) DEBATE CARD */}
      <section className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="hairline-border p-5 space-y-4">
          <div className="flex items-center justify-between hairline-b pb-2">
            <h2 className="font-serif-prose text-lg font-medium">Bull (Optimist)</h2>
            <span className="font-mono-num text-[11px] muted-text">
              {bullTurns.length} Verified Point{bullTurns.length === 1 ? "" : "s"}
            </span>
          </div>
          {bullTurns.length === 0 ? (
            <p className="text-xs font-mono-num muted-text">
              No verified bullish drivers met filing evidence thresholds.
            </p>
          ) : (
            <div className="space-y-4">
              {bullTurns.map((t, i) => (
                <div
                  key={i}
                  data-traced={tracedSpanId !== null && t.cited_span_ids.includes(tracedSpanId)}
                  className="evidence-trace-box p-2 -mx-2 space-y-1.5"
                >
                  <p className="font-serif-prose text-sm leading-relaxed">{t.statement}</p>
                  {renderSpanPills(t.cited_span_ids)}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="hairline-border p-5 space-y-4">
          <div className="flex items-center justify-between hairline-b pb-2">
            <h2 className="font-serif-prose text-lg font-medium">Bear (Skeptic)</h2>
            <span className="font-mono-num text-[11px] muted-text">
              {bearTurns.length} Verified Risk{bearTurns.length === 1 ? "" : "s"}
            </span>
          </div>
          {bearTurns.length === 0 ? (
            <p className="text-xs font-mono-num muted-text">
              ■ No verified bearish financial or governance anomalies detected at cutoff.
            </p>
          ) : (
            <div className="space-y-4">
              {bearTurns.map((t, i) => (
                <div key={i} className="space-y-1.5">
                  <p className="font-serif-prose text-sm leading-relaxed">{t.statement}</p>
                  {renderSpanPills(t.cited_span_ids)}
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Pinned Judge's Takeaway & What Would Change My Mind */}
      <section className="hairline-border p-6 space-y-4">
        <div className="space-y-2">
          <div className="text-xs font-mono-num uppercase font-semibold">
            Judge&apos;s Takeaway (Verified Claims Only)
          </div>
          <p className="font-serif-prose text-base leading-relaxed">{data.debate.judge_summary}</p>
          {renderSpanPills(data.debate.cited_span_ids.slice(0, 4))}
        </div>

        <div className="pt-4 hairline-t space-y-2">
          <div className="text-xs font-mono-num uppercase font-semibold">
            What Would Change My Mind
          </div>
          <ul className="list-disc pl-5 space-y-1.5 font-serif-prose text-sm">
            {data.explained.mind_changer_lines.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </div>
      </section>

      {/* COLLAPSED AUDIT ACCORDION: Raw specialist traces & rejected debate arguments */}
      <section className="hairline-border">
        <button
          type="button"
          onClick={() => setAuditOpen((o) => !o)}
          aria-expanded={auditOpen}
          className="w-full px-5 py-3.5 flex items-center justify-between text-xs font-mono-num hover:bg-[var(--highlight-bg)] cursor-pointer"
        >
          <span className="font-semibold uppercase">
            View Agent Debate &amp; Rejected Claims ({data.debate.turns.length} turns ·{" "}
            {data.debate.rejected_claims.length} rejected)
          </span>
          <span>{auditOpen ? "Hide −" : "Expand +"}</span>
        </button>

        {auditOpen && (
          <div className="p-5 hairline-t space-y-4">
            <div className="overflow-x-auto">
              <table className="terminal-table">
                <thead>
                  <tr>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Argument &amp; Verification</th>
                    <th>Source Pill</th>
                  </tr>
                </thead>
                <tbody>
                  {data.debate.turns.map((t, i) => (
                    <tr key={i}>
                      <td className="font-mono-num font-semibold">{t.role}</td>
                      <td>
                        {t.verification ? (
                          <StatusMark status={t.verification.status} />
                        ) : (
                          <StatusMark status="Supported" text="Verdict" />
                        )}
                      </td>
                      <td className="text-xs font-serif-prose">
                        <div>{t.statement}</div>
                        {t.verification && !t.admitted_by_judge && (
                          <div className="font-mono-num text-[11px] danger-text mt-0.5">
                            Rejected by Judge: {t.verification.reason}
                          </div>
                        )}
                      </td>
                      <td>{renderSpanPills(t.cited_span_ids.slice(0, 2))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* SLIDE-OVER PDF.JS SPAN VIEWER DRAWER */}
      {viewerOpen && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-black/30"
          role="dialog"
          aria-modal="true"
          aria-label="Source Filing PDF Viewer"
        >
          <div className="w-full max-w-2xl h-full bg-[var(--bg)] text-[var(--fg)] hairline-l flex flex-col">
            <div className="px-4 py-3 hairline-b flex items-center justify-between">
              <div className="font-mono-num text-xs font-semibold">
                SOURCE FILING VIEWER {selectedSpan ? `· ${selectedSpan.span_id}` : ""}
              </div>
              <button
                type="button"
                onClick={() => setViewerOpen(false)}
                className="hairline-border px-2.5 py-1 text-xs font-mono-num hover:bg-[var(--highlight-bg)] cursor-pointer"
              >
                Close [Esc]
              </button>
            </div>
            <div className="flex-1 min-h-0">
              <PdfSpanViewer documents={data.documents} selectedSpan={selectedSpan} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
