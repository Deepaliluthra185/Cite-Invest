# Pramaan Methodology & Limitations

Pramaan ("proof") is an evidence-first, point-in-time educational research and probabilistic forecasting engine. It is never investment advice and never emits "buy", "sell", or "target price" language.

## 1. Point-in-Time & Anonymisation Isolation
- **Strict Cutoff Enforcement**: Every query to `PointInTimeDataStore` requires an `as_of` timestamp. Querying beyond the dataset `cutoff` (`2026-06-30T23:59:59+05:30` for `comp-in-v1.0`) or directly fetching any record with `published_at > as_of` raises `PointInTimeViolationError`.
- **Publication vs. Period-End Separation**: Financial filings are indexed by exchange `published_at`, preventing lookahead between fiscal quarter-end (e.g., March 31) and filing release (e.g., May).
- **Anonymisation Guard**: All assets are anonymised (`ASSET_01`–`ASSET_10`). `OutsideKnowledgeGuard` rejects real-world Indian company names, tickers, ISINs, uncited assertions, and future dates.

## 2. Provenance-First Fact Store & Verification
- **Extraction Precedence**: Facts are stored with `source_doc_id`, `span_id`, `page`, `bbox_cell_ref`, `extracted_by`, and `trust_tier` (1 = regulatory filing, 2 = company release, 3 = reputed media, 4 = social tip). Canonical resolution prefers Tier 1 > Tier 2 > Tier 3 > Tier 4 and `xbrl` > `table_parser` > `llm_reader`.
- **Code-Only Calculations**: YoY/QoQ growth, margins, CFO/PAT, Debt/Equity, and TTM P/E run deterministically in Python (`calculator.py`).
- **Three-Gate Verifier**: Every claim passes (a) span provenance + NLI/polarity entailment, (b) deterministic numeric recomputation tolerance check, and (c) trust-tier authority check, yielding `Supported` (`■`), `Contradicted` (`✕`), or `Unverifiable` (`□`).

## 3. Statistical Forecasting, Calibration & Gated Blending
- Forecasts are produced by a regularized `LogisticRegression` + `HistGradientBoostingClassifier` ensemble trained on expanding strictly causal walk-forward folds (`target_resolution_at <= fold_dt`).
- Out-of-fold raw probabilities are calibrated via isotonic regression (`n >= 25`) or Platt scaling (`n >= 12`), then shrunk toward a Beta(1,1)-smoothed historical base rate (`alpha = k / (k + n)`).
- **Brier Gate**: Pre-`as_of` LLM/event signals are blended **only** if walk-forward backtest Brier score strictly improves over the stats-only baseline.
- **Abstention**: Thin history (`< 5` quarters, `< 65` price bars), stale filings (`> 140` days), or insufficient training folds trigger explicit abstention (`abstained=True`, `probability=None`).

## 4. Quarantined Reader & Debate Gate
- Untrusted documents and tips enter `QuarantinedReader` (`allow_tools=False`), which strips hidden HTML/CSS, zero-width obfuscation, role-escape delimiters, and instruction directives before validating strict JSON (`extra="forbid"`).
- Multi-agent debate (`Bull`, `Bear`, `Skeptic` → `Judge`) logs all turns and admits **only** claims verified as `Supported` (`■`).

## 5. Rule-Based Portfolio, Risk & Market Shock Path
- Portfolio sizing is strictly deterministic (no LLM decisions): fractional Kelly (`<= 0.25`) adjusted for epistemic uncertainty, realized volatility targeting (`12%` portfolio vol target), position cap (`15%`), sector cap (`30%`), gross cap (`85%`), soft/hard drawdown circuit breakers (`-6%` / `-10%`), and an Indian equity delivery transaction-cost model (`20.2` bps one-way). Cash is the default when edge is thin or critical red flags exist.
- The Market Shock Path classifies incremental events deterministically without LLM dependency (`deterministic_no_llm_fallback=True`), re-runs only exposed sectors/assets, widens uncertainty, and auto de-risks on threshold breach.

## 6. Honest Limitations
1. **Frozen Competition Dataset (`comp-in-v1.0`)**: Because live exchange adapters are disabled per competition rules, `data/competition_dataset` is a deterministic synthetic anonymised Indian equity dataset generated for reproducible benchmarking; real-world financial regimes exhibit non-stationarity, corporate restructurings, and fat-tail liquidity gaps not fully captured in synthetic bars.
2. **Offline Mock LLM Mode**: When `PRAMAAN_LLM_PROVIDER=mock`, `QuarantinedReader` and pre-`as_of` signal extractors operate deterministically without external Gemini API calls; switching `PRAMAAN_LLM_PROVIDER=gemini` with `GEMINI_API_KEY` enables live Gemini extraction behind the same SHA-256 cache.
3. **NLI Entailment Heuristic**: The local verifier relies on deterministic entity, period, concept, polarity, and numeric recomputation checks rather than a GPU cross-encoder NLI model; subtle syntactic paraphrases outside defined concept dictionaries may be conservatively flagged `Unverifiable`.
