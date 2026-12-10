"use client";

import React, { useEffect, useState } from "react";
import { apiGet } from "@/lib/api";

interface DatasetStatus {
  dataset_version: string;
  dataset_sha256: string;
  cutoff_at: string;
  is_anonymised: boolean;
  currency: string;
  unit_scale: string;
  visible_assets: number;
  visible_documents: number;
  visible_spans: number;
  visible_events: number;
  llm_provider: string;
  llm_cache_dir: string;
  live_adapters_enabled: boolean;
  note: string;
}

export default function MethodologyPage() {
  const [status, setStatus] = useState<DatasetStatus | null>(null);

  useEffect(() => {
    apiGet<DatasetStatus>("/api/dataset-status")
      .then(setStatus)
      .catch(() => {});
  }, []);

  return (
    <div className="max-w-4xl mx-auto px-6 py-8 space-y-8">
      <div className="hairline-b pb-3">
        <h1 className="font-serif-prose text-2xl font-medium">
          Dataset Status &amp; Methodology
        </h1>
        <p className="text-xs muted-text mt-1">
          Point-in-time architecture, calibration pipeline, and honest system limitations.
        </p>
      </div>

      {status && (
        <section className="hairline-border p-4 space-y-2 text-xs font-mono-num">
          <div className="uppercase font-semibold hairline-b pb-1">
            Active Dataset &amp; Runtime Status
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2 pt-1">
            <div>Dataset: {status.dataset_version}</div>
            <div>SHA-256: {status.dataset_sha256.slice(0, 16)}</div>
            <div>Point-in-Time Cutoff: {status.cutoff_at}</div>
            <div>Anonymised: {String(status.is_anonymised)}</div>
            <div>
              Visible Records: {status.visible_assets} assets · {status.visible_documents} docs ·{" "}
              {status.visible_spans} spans
            </div>
            <div>
              LLM Mode: {status.llm_provider.toUpperCase()} · Live Adapters:{" "}
              {String(status.live_adapters_enabled)}
            </div>
          </div>
          <p className="pt-2 muted-text">{status.note}</p>
        </section>
      )}

      <section className="space-y-4 font-serif-prose text-[15px] leading-relaxed">
        <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
          1. Core Principles
        </h2>
        <p>
          Every quantitative claim in Cite &amp; Invest is computed deterministically in Python from the
          versioned Fact Store and linked to an exact source span (`SPAN_*`) dated at or before the
          requested `as_of` timestamp. Sentences without Tier-1 or Tier-2 filing corroboration are
          flagged as Unverifiable (□) or Contradicted (✕) and excluded by the debate Judge.
        </p>

        <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
          2. Point-in-Time &amp; Anonymisation Guards
        </h2>
        <p>
          `PointInTimeDataStore` raises `PointInTimeViolationError` on any query exceeding the
          competition cutoff (`2026-06-30`) or directly requesting a sealed post-cutoff filing.
          `OutsideKnowledgeGuard` rejects outputs referencing real-world Indian company names,
          tickers, ISINs, or unverified span IDs.
        </p>

        <h2 className="font-mono-num text-xs uppercase tracking-wider font-semibold hairline-b pb-1">
          3. Honest Limitations
        </h2>
        <ul className="list-disc pl-5 space-y-1">
          <li>
            <strong>Frozen Competition Dataset</strong>: Live BSE/NSE/yfinance scrapers are disabled
            per competition rules; figures come from the frozen anonymised `comp-in-v1.0` dataset
            (marked as a snapshot throughout the UI).
          </li>
          <li>
            <strong>Mocked LLM Default</strong>: Unless `PRAMAAN_LLM_PROVIDER=gemini` and
            `GEMINI_API_KEY` are enabled, extraction and explanations run on `DeterministicMockProvider`
            with identical SHA-256 caching and strict schema validation.
          </li>
          <li>
            <strong>Educational Tool Only</strong>: Cite &amp; Invest never issues buy, sell, or target-price
            recommendations.
          </li>
        </ul>
      </section>
    </div>
  );
}
