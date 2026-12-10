import { AssetSummaryRow, LanguageCode, RedFlagItem } from "@/lib/api";

export const LANGUAGE_OPTIONS: Array<{ code: LanguageCode; label: string }> = [
  { code: "en", label: "EN" },
  { code: "hi", label: "हिंदी" },
  { code: "pa", label: "ਪੰਜਾਬੀ" },
  { code: "ta", label: "தமிழ்" },
];

export const RED_FLAG_LABELS: Record<string, string> = {
  promoter_pledging: "Promoter Pledging",
  auditor_resignation: "Auditor Resignation",
  related_party_transaction: "Related-Party Transactions",
  cfo_pat_divergence: "CFO vs. PAT Divergence",
  accounting_or_regulatory_change: "Accounting / Regulatory Change",
};

/**
 * Generates a plain-English (or HI/PA/TA) 2-sentence thesis summary from deterministic API fields.
 * Numbers, asset IDs, and status marks remain completely immutable across languages.
 */
export function buildAssetThesisSummary(
  row: AssetSummaryRow,
  flags: RedFlagItem[],
  lang: LanguageCode
): string {
  const period = row.latest_period ?? "N/A";
  const rev = row.revenue_cr !== null ? `INR ${row.revenue_cr.toFixed(1)} Cr` : "N/A";
  const yoy = row.rev_yoy_pct !== null ? `${row.rev_yoy_pct.toFixed(1)}%` : "N/A";
  const margin = row.ebitda_margin_pct !== null ? `${row.ebitda_margin_pct.toFixed(1)}%` : "N/A";
  const pe = row.pe_ttm !== null ? `${row.pe_ttm.toFixed(1)}x` : "N/A";
  const probText = row.abstained
    ? "ABSTAINED (cash)"
    : row.forecast_prob !== null
    ? `${(row.forecast_prob * 100).toFixed(0)}%`
    : "N/A";
  const flagNote =
    flags.length > 0
      ? `${flags.length} filing risk flag(s) flagged (${flags[0].span_id})`
      : `0 governance red flags in ${period}`;

  if (lang === "hi") {
    return `${row.asset_id} ने ${period} में ${rev} राजस्व (${yoy} YoY), ${margin} EBITDA मार्जिन और ${pe} P/E दर्ज किया। मॉडल पूर्वानुमान: ${probText}; ${flagNote}।`;
  }
  if (lang === "pa") {
    return `${row.asset_id} ਨੇ ${period} ਵਿੱਚ ${rev} ਆਮਦਨ (${yoy} YoY), ${margin} EBITDA ਮਾਰਜਿਨ ਅਤੇ ${pe} P/E ਦਰਜ ਕੀਤਾ। ਮਾਡਲ ਅਨੁਮਾਨ: ${probText}; ${flagNote}।`;
  }
  if (lang === "ta") {
    return `${row.asset_id} ${period} காலாண்டில் ${rev} வருவாய் (${yoy} YoY), ${margin} EBITDA வரம்பு மற்றும் ${pe} P/E பதிவு செய்தது. கணிப்பு: ${probText}; ${flagNote}.`;
  }
  return `${row.asset_id} reported ${rev} revenue (${yoy} YoY) with ${margin} EBITDA margin and ${pe} P/E in ${period}. Model forecast for next-quarter >10% YoY growth is ${probText}, with ${flagNote}.`;
}

export const TIP_UI_COPY: Record<
  LanguageCode,
  {
    verifiedStamp: string;
    contradictedStamp: string;
    unverifiableStamp: string;
    pumpTitle: string;
    disclaimer: string;
  }
> = {
  en: {
    verifiedStamp: "■ Verified in Filings",
    contradictedStamp: "✕ Contradicted by Filings",
    unverifiableStamp: "□ Unverifiable Rumor",
    pumpTitle: "Social Pump Risk Meter",
    disclaimer: "Educational research only. Never investment advice or a buy/sell call.",
  },
  hi: {
    verifiedStamp: "■ फाइलिंग में सत्यापित (Verified)",
    contradictedStamp: "✕ फाइलिंग के विपरीत (Contradicted)",
    unverifiableStamp: "□ असत्यापित अफवाह (Unverifiable)",
    pumpTitle: "सोशल पंप जोखिम मीटर",
    disclaimer: "केवल शैक्षणिक शोध। यह निवेश सलाह या खरीद/बिक्री की सिफारिश नहीं है।",
  },
  pa: {
    verifiedStamp: "■ ਫਾਈਲਿੰਗ ਵਿੱਚ ਪ੍ਰਮਾਣਿਤ (Verified)",
    contradictedStamp: "✕ ਫਾਈਲਿੰਗ ਦੇ ਉਲਟ (Contradicted)",
    unverifiableStamp: "□ ਗੈਰ-ਪ੍ਰਮਾਣਿਤ ਅਫ਼ਵਾਹ (Unverifiable)",
    pumpTitle: "ਸੋਸ਼ਲ ਪੰਪ ਜੋਖਮ ਮੀਟਰ",
    disclaimer: "ਸਿਰਫ਼ ਸਿੱਖਿਆ ਖੋਜ ਲਈ। ਇਹ ਨਿਵੇਸ਼ ਸਲਾਹ ਜਾਂ ਖਰੀਦ/ਵੇਚ ਦੀ ਸਿਫ਼ਾਰਸ਼ ਨਹੀਂ ਹੈ।",
  },
  ta: {
    verifiedStamp: "■ ஆவணங்களில் சரிபார்க்கப்பட்டது (Verified)",
    contradictedStamp: "✕ ஆவணங்களுக்கு முரணானது (Contradicted)",
    unverifiableStamp: "□ சரிபார்க்கப்படாத வதந்தி (Unverifiable)",
    pumpTitle: "சமூக பம்ப் அபாய அளவீடு",
    disclaimer: "கல்வி ஆராய்ச்சி மட்டும். இது முதலீட்டு ஆலோசனை அல்ல.",
  },
};
