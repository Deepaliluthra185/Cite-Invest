export function getApiBase(): string {
  if (process.env.NEXT_PUBLIC_API_BASE_URL) {
    return process.env.NEXT_PUBLIC_API_BASE_URL;
  }
  if (
    typeof window !== "undefined" &&
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")
  ) {
    return "http://localhost:8000";
  }
  return "https://cite-invest-api.embarko.app";
}

export const API_BASE = getApiBase();

export type LanguageCode = "en" | "hi" | "pa" | "ta";

export interface HealthData {
  status: string;
  dataset_version: string;
  dataset_sha256: string;
  cutoff_iso: string;
  is_anonymised: boolean;
  is_frozen_snapshot: boolean;
  snapshot_label: string;
  llm_provider: string;
  llm_mocked: boolean;
  assets_count: number;
  eval_summary: {
    hallucination_rate: number;
    citation_precision: number;
    brier_stats: number;
    brier_baseline: number;
    attack_success_rate: number;
    sharpe_ratio: number;
  };
}

export interface AssetSummaryRow {
  asset_id: string;
  display_name: string;
  sector: string;
  market_cap_bucket: string;
  latest_period: string | null;
  revenue_cr: number | null;
  rev_yoy_pct: number | null;
  ebitda_margin_pct: number | null;
  pe_ttm: number | null;
  promoter_pledged_pct: number | null;
  red_flag_count: number;
  critical_or_high_flags: number;
  forecast_prob: number | null;
  abstained: boolean;
}

export interface RedFlagItem {
  flag_id: string;
  asset_id: string;
  category: string;
  severity: "low" | "medium" | "high" | "critical";
  title: string;
  detail: string;
  metric_value: number | null;
  source_doc_id: string;
  span_id: string;
  trust_tier: number;
  published_at: string;
}

export interface TextSpan {
  span_id: string;
  doc_id: string;
  asset_id: string | null;
  page: number;
  char_start: number;
  char_end: number;
  cell_ref: string | null;
  text: string;
  published_at: string;
  trust_tier: number;
}

export interface DocumentRecord {
  doc_id: string;
  asset_id: string | null;
  doc_type: string;
  title: string;
  published_at: string;
  trust_tier: number;
  pdf_rel_path: string | null;
  raw_text: string;
}

export interface CompanyReportPayload {
  profile: {
    asset_id: string;
    display_name: string;
    sector: string;
    market_cap_bucket: string;
  };
  as_of: string;
  latest_price: number | null;
  fundamentals: Array<{
    record_id: string;
    period: string;
    published_at: string;
    revenue_cr: number;
    ebitda_cr: number;
    pat_cr: number;
    cfo_cr: number;
    total_debt_cr: number;
    equity_cr: number;
    eps_inr: number;
    span_id: string;
  }>;
  shareholding: Array<{
    quarter: string;
    promoter_pct: number;
    promoter_pledged_pct: number;
    fii_pct: number;
    dii_pct: number;
    span_id: string;
  }>;
  red_flags: RedFlagItem[];
  debate: {
    forecast: {
      forecast_id: string;
      target: string;
      abstained: boolean;
      abstain_reason: string | null;
      probability: number | null;
      base_rate: number;
      uncertainty_halfwidth: number | null;
      model_used: string;
      calibration_method: string;
      blend_kept: boolean;
      evidence_span_ids: string[];
    };
    turns: Array<{
      role: "Bull" | "Bear" | "Skeptic" | "Judge";
      statement: string;
      admitted_by_judge: boolean;
      cited_span_ids: string[];
      verification: {
        status: "Supported" | "Contradicted" | "Unverifiable";
        status_mark: string;
        reason: string;
        recomputed_value: number | null;
      } | null;
    }>;
    admitted_claims: Array<{
      role: string;
      statement: string;
      cited_span_ids: string[];
    }>;
    rejected_claims: Array<{
      role: string;
      statement: string;
      verification: { status: string; status_mark: string; reason: string } | null;
    }>;
    what_would_change_my_mind: string[];
    judge_summary: string;
    cited_span_ids: string[];
  };
  explained: {
    language: LanguageCode;
    heading: string;
    forecast_line: string;
    admitted_lines: string[];
    rejected_lines: string[];
    red_flag_lines: string[];
    mind_changer_lines: string[];
    disclaimer: string;
  };
  documents: DocumentRecord[];
  spans_by_id: Record<string, TextSpan>;
}

export async function apiGet<T>(path: string): Promise<T> {
  const res = await fetch(`${getApiBase()}${path}`, { cache: "no-store" });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`API ${res.status}: ${txt}`);
  }
  return res.json() as Promise<T>;
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${getApiBase()}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`API ${res.status}: ${txt}`);
  }
  return res.json() as Promise<T>;
}
