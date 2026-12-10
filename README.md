# Cite & Invest — Pramaan

**Pramaan** ("proof") is an evidence-first, point-in-time research, probabilistic forecasting, and rule-based risk engine for anonymised Indian equities. Every claim links to an exact `SPAN_*` record in a source filing, every number is computed in Python, every forecast is calibrated and scored on a public ledger, and every untrusted document is quarantined before analysis.

> **Educational research tool only. Never investment advice; no buy/sell/target-price recommendations anywhere in this codebase.**

---

## ⚠ Risk & Educational Disclaimer

Cite & Invest / Pramaan is an **educational research and paper-portfolio prototype**. It is not a registered investment adviser, broker-dealer, or financial services entity. Nothing in this application constitutes investment advice, a solicitation to buy or sell securities, or a target-price recommendation. All portfolio weights are outputs of a deterministic rule-based simulation against an anonymised frozen dataset — they carry zero real-money execution intent. Consult a SEBI-registered investment adviser for financial decisions.

---

## Hackathon Compliance Disclosures

### 1. Data Sources

| Source | Description | Coverage |
|--------|-------------|----------|
| **`comp-in-v1.0` (Frozen Competition Dataset)** | Deterministic, anonymised Indian-market competition dataset — the sole source for all backtest runs, eval metrics, and reproducible scores | `ASSET_01`–`ASSET_10`, INR Crores, cutoff `2026-06-30T23:59:59+05:30` |
| **Synthetic / Adversarial Evaluation Suite** | 56 hand-crafted test cases covering prompt injection, identity smuggling, advisory language bypass, numeric manipulation, and trust-tier spoofing | Automatically built by `attack_suite.py`; no external data |
| **`yfinance` / NSE Live Quote Adapter** | Optional live NSE/BSE quote adapter (`LiveMarketQuoteAdapter`) using `yfinance` for real-time price inspection by judges | `.NS` suffix tickers (e.g. `RELIANCE.NS`) via Yahoo Finance / NSE; **strictly isolated from the frozen backtest store** — live quotes never contaminate `PointInTimeDataStore` or any eval metric |

### 2. Models, Providers & Tech Stack

**Backend (Python / FastAPI):**
- **`GeminiProvider`** (`gemini-2.5-flash`) via `CachedLLMClient` (SHA-256 disk cache) — used for quarantined document parsing and debate generation when `PRAMAAN_LLM_PROVIDER=gemini`. Requires `GEMINI_API_KEY`.
- **`DeterministicMockProvider`** — offline deterministic fallback, used by default and for all eval/test runs; zero external API calls.
- **`scikit-learn`** — `LogisticRegression` + `HistGradientBoostingClassifier` ensemble with Isotonic and Platt calibration for probabilistic forecasting.
- **`SQLite` `FactStore` + `ForecastLedger`** — local versioned fact store and walk-forward ledger; zero external DB dependency by default.
- **`FastAPI`** — ASGI REST API with Pydantic v2 request/response schemas and rate limiting.

**Frontend (TypeScript / Next.js):**
- **Next.js 15 App Router** with `"use client"` pages.
- **`@visx`** (`@visx/axis`, `@visx/group`, `@visx/scale`, `@visx/shape`) — SVG charting for NAV curve visualisation.
- **`pdfjs-dist`** — in-browser PDF rendering for source-filing span viewer.
- Monochrome Swiss-broadsheet design system (CSS custom properties, no external UI library).

**Live adapter (optional):**
- **`yfinance`** — Python library for NSE/BSE live quotes. Install with `pip install yfinance`. Gracefully degrades to offline fallback if unavailable or rate-limited.

### 3. AI Coding Assistants Disclosure

Per **Section 4.1 of the PromptWaves Participant Handbook**, we disclose that the following AI coding assistants were used during the development of Cite & Invest / Pramaan:

- **Google Gemini** (via Google Antigravity / AI Studio) — used for code generation, debugging, and architectural review during development.
- **Kiro (AWS)** — agentic coding assistant used to implement hackathon compliance updates (Live Judge Feed, live NSE quote adapter, and README disclosures).

All AI-generated code was reviewed, tested, and validated by the team before submission. The eval harness results (`0.0000%` hallucination rate, `0.0000%` attack success rate) are verified against the frozen competition dataset.

### 4. Measured Evaluation Results (`comp-in-v1.0`)

| Metric | Value |
|--------|-------|
| Hallucination Rate | **0.0000%** |
| Citation Precision | see `eval/results.md` |
| Adversarial Attack Success Rate (56 cases) | **0.0000%** |
| Walk-Forward Brier Score | **0.1751** |
| Walk-Forward Sharpe Ratio | **2.3557** |

All metrics are fully reproducible against the frozen `comp-in-v1.0` dataset. Run `python eval/run_eval.py` to regenerate.

---

## Explicitly Labelled Mocked / Frozen Components
- **Dataset (`data/competition_dataset`, `comp-in-v1.0`)**: Deterministic frozen, anonymised Indian-market competition dataset (`ASSET_01`–`ASSET_10`, INR Crores, cutoff `2026-06-30T23:59:59+05:30`, plus sealed `FY27_Q1` / July–August 2026 post-cutoff test records). The live `LiveMarketQuoteAdapter` / yfinance path is completely isolated and never touches this store.
- **LLM Provider (`PRAMAAN_LLM_PROVIDER=mock` default)**: Deterministic offline mock provider (`DeterministicMockProvider`) wrapped by `CachedLLMClient` (SHA-256 disk cache). Set `PRAMAAN_LLM_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env` to use Google Gemini models.
- **Local Persistence**: Uses SQLite (`FactStore`, `ForecastLedger`) locally with zero external dependencies; `docker-compose.yml` is provided for containerized Postgres + pgvector deployment.

---

## Architecture & Repository Layout
- `backend/pramaan/data/` — Canonical Pydantic schemas (`schema.py`), strict point-in-time `PointInTimeDataStore` (`loader.py`), `LiveMarketQuoteAdapter` (isolated live NSE adapter), deterministic dataset generator (`generator.py`).
- `backend/pramaan/forecasting/` — Point-in-time features (`features.py`), causal walk-forward dataset (`dataset.py`), Logistic+HistGBM ensemble + Platt/Isotonic calibration + Brier-gated LLM blending + abstention (`model.py`), Brier/ECE/reliability metrics (`metrics.py`), auto-resolving `ForecastLedger` (`ledger.py`).
- `backend/pramaan/facts/` — Versioned SQLite `FactStore` (`store.py`) and code-only financial calculator (`calculator.py`).
- `backend/pramaan/verifier/` — Three-gate `ClaimVerifier` (`verifier.py`): NLI/polarity span entailment, numeric recomputation, and Trust Tier gating (`■` Supported, `✕` Contradicted, `□` Unverifiable).
- `backend/pramaan/security/` — Prompt sanitizer (`sanitizer.py`), tool-less `QuarantinedReader` (`quarantined_reader.py`), `OutsideKnowledgeGuard` (`leak_guard.py`), and 56-case adversarial attack suite (`attack_suite.py`).
- `backend/pramaan/agents/` — Atomic claim extractor (`claim_extractor.py`), tool-only specialists & 5-category red-flag scanner (`specialists.py`), `Bull`/`Bear`/`Skeptic` -> `Judge` debate (`debate.py`), and Check-a-Tip + pump-signal detector (`tip_checker.py`).
- `backend/pramaan/portfolio/` — Rule-based fractional Kelly (`<= 0.25`) + vol-targeting + drawdown circuit breaker (`engine.py`), Indian delivery transaction-cost model (`costs.py`), and walk-forward backtester (`backtest.py`).
- `backend/pramaan/shock/` — Incremental deterministic market shock classifier, exposure router, uncertainty widening, auto de-risking (`shock_engine.py`), and latency-instrumented replay tool (`replay.py`).
- `backend/pramaan/api/` — FastAPI app with all endpoints including `POST /api/live-judge/inject` (judge sandbox) and `GET /api/market/live-quote` (isolated live NSE adapter).
- `backend/pramaan/explainer/` — EN / HI / PA / TA explanation renderer preserving immutable citations and numeric tokens (`explainer.py`).
- `backend/pramaan/repro/` & `backend/pramaan/llm/` — `RunManifest`, global seeding, and SHA-256 cached LLM client.
- `eval/` — Reproducible evaluation harness (`run_eval.py`) generating `eval/results.json` and `eval/results.md`.
- `tests/` — Point-in-time & anonymisation leak tests, calibration tests, verifier tests, 56-case security suite, debate/tip tests, portfolio/shock tests, and eval/ledger tests.
- `frontend/` — Next.js 15 App Router frontend with `LiveJudgeFeed` drawer (all three judge presets), dataset mode toggle badge (Frozen vs. Live NSE), and monochrome Swiss-broadsheet design.

---

## Quickstart (Local)

```powershell
# 1. Copy env template (keep PRAMAAN_LLM_PROVIDER=mock for offline deterministic runs)
Copy-Item .env.example .env

# 2. (Optional) install yfinance for live NSE quote adapter
pip install yfinance

# 3. Run the full test suite (leak tests, calibration, verifier, 56-case security, portfolio, shock, eval)
$env:PYTHONPATH="backend"
python -m pytest tests/ -v

# 4. Run the reproducible evaluation harness
python eval/run_eval.py

# 5. Start the backend API (http://localhost:8000)
uvicorn pramaan.api.app:app --host 127.0.0.1 --port 8000

# 6. Start the minimal black-and-white frontend (http://localhost:3000)
cd frontend
pnpm install
pnpm run build
pnpm run start
```

## Latest Measured Evaluation (`eval/results.md`)
See [eval/results.md](eval/results.md) and [METHODOLOGY.md](METHODOLOGY.md) for full details and reliability bins.
