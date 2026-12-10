# Pramaan

**Pramaan** ("proof") is an evidence-first, point-in-time research, probabilistic forecasting, and rule-based risk engine for anonymised Indian equities. Every claim links to an exact `SPAN_*` record in a source filing, every number is computed in Python, every forecast is calibrated and scored on a public ledger, and every untrusted document is quarantined before analysis.

> Educational research tool only. Never investment advice; no buy/sell/target-price recommendations anywhere.

## Explicitly Labelled Mocked / Frozen Components
- **Dataset (`data/competition_dataset`, `comp-in-v1.0`)**: Deterministic frozen, anonymised Indian-market competition dataset (`ASSET_01`–`ASSET_10`, INR Crores, cutoff `2026-06-30T23:59:59+05:30`, plus sealed `FY27_Q1` / July–August 2026 post-cutoff test records). Live BSE/NSE/yfinance scrapers are intentionally excluded per competition rules.
- **LLM Provider (`PRAMAAN_LLM_PROVIDER=mock` default)**: Deterministic offline mock provider (`DeterministicMockProvider`) wrapped by `CachedLLMClient` (SHA-256 disk cache). Set `PRAMAAN_LLM_PROVIDER=gemini` and `GEMINI_API_KEY` in `.env` to use Google Gemini models.
- **Local Persistence**: Uses SQLite (`FactStore`, `ForecastLedger`) locally with zero external dependencies; `docker-compose.yml` is provided for containerized Postgres + pgvector deployment.

## Architecture & Repository Layout
- `backend/pramaan/data/` — Canonical Pydantic schemas (`schema.py`), strict point-in-time `PointInTimeDataStore` (`loader.py`), deterministic dataset generator (`generator.py`).
- `backend/pramaan/forecasting/` — Point-in-time features (`features.py`), causal walk-forward dataset (`dataset.py`), Logistic+HistGBM ensemble + Platt/Isotonic calibration + Brier-gated LLM blending + abstention (`model.py`), Brier/ECE/reliability metrics (`metrics.py`), auto-resolving `ForecastLedger` (`ledger.py`).
- `backend/pramaan/facts/` — Versioned SQLite `FactStore` (`store.py`) and code-only financial calculator (`calculator.py`).
- `backend/pramaan/verifier/` — Three-gate `ClaimVerifier` (`verifier.py`): NLI/polarity span entailment, numeric recomputation, and Trust Tier gating (`■` Supported, `✕` Contradicted, `□` Unverifiable).
- `backend/pramaan/security/` — Prompt sanitizer (`sanitizer.py`), tool-less `QuarantinedReader` (`quarantined_reader.py`), `OutsideKnowledgeGuard` (`leak_guard.py`), and 56-case adversarial attack suite (`attack_suite.py`).
- `backend/pramaan/agents/` — Atomic claim extractor (`claim_extractor.py`), tool-only specialists & 5-category red-flag scanner (`specialists.py`), `Bull`/`Bear`/`Skeptic` -> `Judge` debate (`debate.py`), and Check-a-Tip + pump-signal detector (`tip_checker.py`).
- `backend/pramaan/portfolio/` — Rule-based fractional Kelly (`<= 0.25`) + vol-targeting + drawdown circuit breaker (`engine.py`), Indian delivery transaction-cost model (`costs.py`), and walk-forward backtester (`backtest.py`).
- `backend/pramaan/shock/` — Incremental deterministic market shock classifier, exposure router, uncertainty widening, auto de-risking (`shock_engine.py`), and latency-instrumented replay tool (`replay.py`).
- `backend/pramaan/explainer/` — EN / HI / PA / TA explanation renderer preserving immutable citations and numeric tokens (`explainer.py`).
- `backend/pramaan/repro/` & `backend/pramaan/llm/` — `RunManifest`, global seeding, and SHA-256 cached LLM client.
- `eval/` — Reproducible evaluation harness (`run_eval.py`) generating `eval/results.json` and `eval/results.md`.
- `tests/` — Point-in-time & anonymisation leak tests, calibration tests, verifier tests, 56-case security suite, debate/tip tests, portfolio/shock tests, and eval/ledger tests.

## Quickstart (Local)

```powershell
# 1. Copy env template (keep PRAMAAN_LLM_PROVIDER=mock for offline deterministic runs)
Copy-Item .env.example .env

# 2. Run the full test suite (leak tests, calibration, verifier, 56-case security, portfolio, shock, eval)
$env:PYTHONPATH="backend"
python -m pytest tests/ -v

# 3. Run the reproducible evaluation harness
python eval/run_eval.py

# 4. Start the backend API (http://localhost:8000)
uvicorn pramaan.api.app:app --host 127.0.0.1 --port 8000

# 5. Start the minimal black-and-white frontend (http://localhost:3000)
cd frontend
pnpm install
pnpm run build
pnpm run start
```

## Latest Measured Evaluation (`eval/results.md`)
See [eval/results.md](eval/results.md) and [METHODOLOGY.md](METHODOLOGY.md) for full details and reliability bins.
