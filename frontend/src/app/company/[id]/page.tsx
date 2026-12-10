"use client";

import React, { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  apiGet,
  CompanyReportPayload,
  LanguageCode,
  TextSpan,
} from "@/lib/api";
import { StatusMark } from "@/components/StatusMark";
import { PdfSpanViewer } from "@/components/PdfSpanViewer";

const LANGUAGES: Array<{ code: LanguageCode; label: string }> = [
  { code: "en", label: "EN" },
  { code: "hi", label: "HI" },
  { code: "pa", label: "PA" },
  { code: "ta", label: "TA" },
];

export default function CompanyReportPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const assetId = params?.id || "ASSET_01";

  const [lang, setLang] = useState<LanguageCode>("en");
  const [showEvidence, setShowEvidence] = useState<boolean>(true);
  const [splitPct, setSplitPct] = useState<number>(54);
  const [dragging, setDragging] = useState<boolean>(false);
  const [data, setData] = useState<CompanyReportPayload | null>(null);
  const [selectedSpan, setSelectedSpan] = useState<TextSpan | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setError(null);
    apiGet<CompanyReportPayload>(`/api/company/${encodeURIComponent(assetId)}?lang=${lang}`)
      .then((res) => {
        setData(res);
        const firstSpanId = res.debate.cited_span_ids[0];
        if (firstSpanId && res.spans_by_id[firstSpanId]) {
          setSelectedSpan(res.spans_by_id[firstSpanId]);
        }
        setLoading(false);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load company report");
        setLoading(false);
      });
  }, [assetId, lang]);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (e: MouseEvent) => {
      const pct = Math.min(75, Math.max(30, ((e.clientX - 56) / (window.innerWidth - 56)) * 100));
      setSplitPct(pct);
    };
    const onUp = () => setDragging(false);
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [dragging]);

  const jumpToSpan = (spanId: string) => {
    if (!data) return;
    const sp = data.spans_by_id[spanId];
    if (sp) setSelectedSpan(sp);
  };

  if (loading) {
    return (
      <div className="p-6 space-y-3">
        <div className="h-8 w-64 hairline-border bg-[var(--surface-subtle)]" />
        <div className="h-48 hairline-border bg-[var(--surface-subtle)]" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-6 danger-text font-mono-num text-xs">
        {error ?? "Report unavailable."}
      </div>
    );
  }

  const fc = data.debate.forecast;

  return (
    <div className="h-[calc(100vh-40px)] flex flex-col lg:flex-row overflow-hidden">
      {/* LEFT PANE: Evidence-first report */}
      <div
        style={{ width: `${splitPct}%` }}
        className="w-full lg:w-auto h-full overflow-y-auto p-6 space-y-6 hairline-r"
      >
        {/* Header & controls */}
        <div className="flex flex-wrap items-start justify-between gap-3 pb-4 hairline-b">
          <div>
            <div className="flex items-center gap-2 font-mono-num text-xs">
              <select
                aria-label="Switch asset"
                value={assetId}
                onChange={(e) => router.push(`/company/${e.target.value}`)}
                className="hairline-border bg-[var(--bg)] px-2 py-1 font-semibold"
              >
                {Array.from({ length: 10 }, (_, i) => `ASSET_${String(i + 1).padStart(2, "0")}`).map(
                  (id) => (
                    <option key={id} value={id}>
                      {id}
                    </option>
                  )
                )}
              </select>
              <span className="muted-text">{data.profile.sector}</span>
              <span className="muted-text">·</span>
              <span className="muted-text">As of {data.as_of.slice(0, 10)}</span>
            </div>
            <h1 className="font-serif-prose text-2xl font-medium mt-2">
              {data.profile.display_name}
            </h1>
          </div>

          <div className="flex items-center gap-2 font-mono-num text-[11px]">
            <button
              type="button"
              onClick={() => setShowEvidence((v) => !v)}
              className="hairline-border px-2.5 py-1 hover:bg-[var(--highlight-bg)] cursor-pointer"
            >
              {showEvidence ? "Hide evidence" : "Show evidence"}
            </button>
            <div className="flex hairline-border" role="group" aria-label="Explanation language">
              {LANGUAGES.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  onClick={() => setLang(l.code)}
                  className={`px-2 py-1 cursor-pointer ${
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

        {/* Forecast card (no advisory language) */}
        <section className="hairline-border p-4 space-y-2">
          <div className="flex items-center justify-between text-[11px] font-mono-num muted-text">
            <span>{data.explained.heading}</span>
            <span>PRICE: {data.latest_price ? `INR ${data.latest_price.toFixed(2)}` : "—"}</span>
          </div>
          <p className="font-mono-num text-sm font-semibold">{data.explained.forecast_line}</p>
          <p className="text-[11px] muted-text">{data.explained.disclaimer}</p>
        </section>

        {/* Admitted Evidence-Backed Findings */}
        <section className="space-y-3">
          <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
            Verified Report Findings ({data.debate.admitted_claims.length})
          </h2>
          <div className="space-y-3 font-serif-prose text-[15px] leading-relaxed">
            {data.debate.admitted_claims.map((turn, idx) => (
              <div key={idx} className="space-y-1">
                <div className="flex items-start gap-2">
                  <StatusMark status="Supported" text="" />
                  <p className="m-0 flex-1">
                    <span className="font-mono-num text-[11px] uppercase muted-text mr-2">
                      [{turn.role}]
                    </span>
                    {turn.statement}
                  </p>
                </div>
                {showEvidence && turn.cited_span_ids.length > 0 && (
                  <div className="pl-5 flex flex-wrap gap-1.5">
                    {turn.cited_span_ids.map((sid, sIdx) => (
                      <button
                        key={sid}
                        type="button"
                        onClick={() => jumpToSpan(sid)}
                        className={`font-mono-num text-[11px] px-1.5 py-0.5 hairline-border cursor-pointer ${
                          selectedSpan?.span_id === sid
                            ? "bg-[var(--fg)] text-[var(--bg)]"
                            : "hover:bg-[var(--highlight-bg)]"
                        }`}
                      >
                        [{idx + 1}.{sIdx + 1}] {sid}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>

        {/* Red Flags for this Asset */}
        <section className="space-y-2">
          <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
            Governance & Cash-Flow Red Flags ({data.red_flags.length})
          </h2>
          {data.red_flags.length === 0 ? (
            <p className="text-xs font-mono-num muted-text">
              ■ No material governance or cash-flow red flags detected at cutoff.
            </p>
          ) : (
            <div className="space-y-2">
              {data.red_flags.map((rf) => (
                <div key={rf.flag_id} className="hairline-border p-3 space-y-1">
                  <div className="flex items-center justify-between text-xs font-mono-num">
                    <span
                      className={`font-semibold uppercase ${
                        rf.severity === "critical" || rf.severity === "high" ? "danger-text" : ""
                      }`}
                    >
                      {rf.severity} · {rf.title}
                    </span>
                    <button
                      type="button"
                      onClick={() => jumpToSpan(rf.span_id)}
                      className="underline cursor-pointer"
                    >
                      {rf.span_id}
                    </button>
                  </div>
                  <p className="text-xs font-serif-prose">{rf.detail}</p>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* What Would Change My Mind */}
        <section className="space-y-2">
          <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
            What Would Change My Mind
          </h2>
          <ul className="list-disc pl-5 space-y-1 text-sm font-serif-prose">
            {data.explained.mind_changer_lines.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        </section>

        {/* Bull / Bear / Skeptic -> Judge Transcript */}
        <section className="space-y-2">
          <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
            Multi-Agent Debate Transcript (Judge Gated)
          </h2>
          <div className="hairline-border overflow-x-auto">
            <table className="terminal-table">
              <thead>
                <tr>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Argument</th>
                  <th>Citations</th>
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
                    <td className="text-xs font-serif-prose">{t.statement}</td>
                    <td className="font-mono-num text-[11px]">
                      {t.cited_span_ids.slice(0, 2).map((sid) => (
                        <button
                          key={sid}
                          type="button"
                          onClick={() => jumpToSpan(sid)}
                          className="underline block text-left cursor-pointer"
                        >
                          {sid}
                        </button>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {fc.uncertainty_halfwidth !== null && (
            <p className="text-[11px] font-mono-num muted-text">
              Uncertainty half-width: ±{fc.uncertainty_halfwidth.toFixed(3)} · Base rate:{" "}
              {fc.base_rate.toFixed(3)}
            </p>
          )}
        </section>
      </div>

      {/* Resizable divider */}
      <div
        role="separator"
        aria-orientation="vertical"
        tabIndex={0}
        onMouseDown={() => setDragging(true)}
        className="hidden lg:block w-1.5 cursor-col-resize bg-[var(--border)] hover:bg-[var(--fg)] transition-colors shrink-0"
        title="Drag to resize report and source viewer"
      />

      {/* RIGHT PANE: Source PDF & exact span highlighter */}
      <div className="flex-1 h-full min-w-0">
        <PdfSpanViewer documents={data.documents} selectedSpan={selectedSpan} />
      </div>
    </div>
  );
}
