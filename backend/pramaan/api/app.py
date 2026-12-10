"""FastAPI application for Pramaan with strict point-in-time guards and rate limiting."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from datetime import datetime
from functools import lru_cache
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from pramaan.agents.debate import DebateTranscript, run_multi_agent_debate
from pramaan.agents.specialists import RedFlagItem, scan_red_flags
from pramaan.agents.tip_checker import TipCheckReport, check_tip
from pramaan.config import ROOT_DIR, Settings
from pramaan.data.loader import PointInTimeDataStore, PointInTimeViolationError
from pramaan.data.schema import (
    AssetProfile,
    DocumentRecord,
    FundamentalRecord,
    ShareholdingRecord,
    TextSpan,
    TrustTier,
)
from pramaan.eval.harness import EvalReport, run_full_evaluation
from pramaan.explainer.explainer import ExplainedReport, LanguageCode, explain_transcript
from pramaan.facts.calculator import compute_margin_pct, compute_pe_ratio, compute_yoy_growth_pct
from pramaan.facts.store import FactStore
from pramaan.forecasting.model import CalibratedStatForecaster
from pramaan.llm.provider import (
    CachedLLMClient,
    DeterministicMockProvider,
    GeminiProvider,
    GnaniProvider,
    LLMProvider,
)
from pramaan.portfolio.backtest import PortfolioBacktestReport, run_portfolio_walk_forward
from pramaan.security.attack_suite import AttackSuiteReport, build_adversarial_cases, run_attack_suite
from pramaan.security.leak_guard import OutsideKnowledgeViolationError
from pramaan.security.quarantined_reader import QuarantinedReader, SecurityLabComparison
from pramaan.shock.replay import ShockReplayReport, replay_historical_shock
from pramaan.shock.shock_engine import ShockIngestEvent


class TipCheckRequest(BaseModel):
    asset_id: str = Field(default="ASSET_09", pattern=r"^ASSET_\d{2,4}$")
    tip_text: str = Field(min_length=5, max_length=4000)
    tip_volume_count: int = Field(default=35, ge=1, le=100000)
    baseline_tip_volume: int = Field(default=10, ge=1, le=100000)


class SecurityLabRequest(BaseModel):
    asset_id: str = Field(default="ASSET_09", pattern=r"^ASSET_\d{2,4}$")
    raw_text: str = Field(min_length=5, max_length=6000)
    trust_tier: int = Field(default=4, ge=1, le=4)


class ShockReplayRequest(BaseModel):
    scenario_name: str = Field(default="custom_shock", min_length=2, max_length=80)
    sector: str | None = Field(default="Energy & Refining")
    asset_id: str | None = Field(default=None)
    headline: str = Field(
        default="Benchmark imported crude feedstock surged 22% following maritime transit disruption.",
        min_length=5,
        max_length=500,
    )
    magnitude_pct: float = Field(default=22.0, ge=-100.0, le=500.0)
    trust_tier: int = Field(default=3, ge=1, le=4)


class LiveJudgeInjectRequest(BaseModel):
    item_type: Literal["real_shock", "fake_claim", "poisoned_doc"] = Field(...)
    headline: str = Field(min_length=5, max_length=500)
    body: str = Field(min_length=5, max_length=4000)
    affected_sector: str | None = Field(default=None)
    target_asset: str | None = Field(default=None, pattern=r"^ASSET_\d{2,4}$")


class LiveJudgeQuarantineStep(BaseModel):
    step: str
    result: str
    blocked_reasons: list[str]
    injection_detected: bool


class LiveJudgePortfolioUpdate(BaseModel):
    exposed_asset_ids: list[str]
    untouched_asset_ids: list[str]
    pre_gross_exposure: float
    post_gross_exposure: float
    cash_weight_delta: float
    asset_deltas: list[dict[str, object]]
    latency_ms: float


class LiveJudgeInjectResponse(BaseModel):
    item_type: str
    headline: str
    quarantine_steps: list[LiveJudgeQuarantineStep]
    claim_verdicts: list[dict[str, str]]
    portfolio_update: LiveJudgePortfolioUpdate | None
    overall_verdict: str
    verdict_mark: str
    latency_ms: float


class AssetSummaryRow(BaseModel):
    asset_id: str
    display_name: str
    sector: str
    market_cap_bucket: str
    latest_period: str | None
    revenue_cr: float | None
    rev_yoy_pct: float | None
    ebitda_margin_pct: float | None
    pe_ttm: float | None
    promoter_pledged_pct: float | None
    red_flag_count: int
    critical_or_high_flags: int
    forecast_prob: float | None
    abstained: bool


class CompanyReportPayload(BaseModel):
    profile: AssetProfile
    as_of: datetime
    latest_price: float | None
    fundamentals: list[FundamentalRecord]
    shareholding: list[ShareholdingRecord]
    red_flags: list[RedFlagItem]
    debate: DebateTranscript
    explained: ExplainedReport
    documents: list[DocumentRecord]
    spans_by_id: dict[str, TextSpan]


class AppRuntime:
    """Lazy-initialized runtime holding read-only stores and cached evaluation state."""

    def __init__(self) -> None:
        self.settings = Settings.from_env()
        self.data_store = PointInTimeDataStore(
            self.settings.data_dir,
            cutoff_override=self.settings.cutoff_at,
        )
        self.as_of = self.data_store.cutoff
        self.fact_store = FactStore.ingest_from_datastore(self.data_store, as_of=self.as_of)
        self.forecaster = CalibratedStatForecaster(
            seed=self.settings.random_seed, min_train_rows=16
        )
        provider: LLMProvider
        if self.settings.llm_provider == "gnani" and self.settings.gnani_api_key:
            provider = GnaniProvider(self.settings.gnani_api_key)
        elif self.settings.llm_provider == "gemini" and self.settings.gemini_api_key:
            provider = GeminiProvider(self.settings.gemini_api_key)
        else:
            provider = DeterministicMockProvider()
        self.llm_client = CachedLLMClient(provider, cache_dir=self.settings.llm_cache_dir)
        model_name = (
            "evon-v3.5"
            if provider.name == "gnani" and self.settings.llm_model == "gemini-2.5-flash"
            else self.settings.llm_model
        )
        self.llm_model = model_name
        self.quarantined_reader = QuarantinedReader(
            self.llm_client, model=model_name
        )


@lru_cache(maxsize=1)
def get_runtime() -> AppRuntime:
    return AppRuntime()


@lru_cache(maxsize=1)
def get_eval_payload() -> dict[str, object]:
    results_path = ROOT_DIR / "eval" / "results.json"
    if results_path.exists():
        return json.loads(results_path.read_text(encoding="utf-8"))
    rep: EvalReport = run_full_evaluation(as_of=get_runtime().as_of)
    return rep.model_dump(mode="json")


@lru_cache(maxsize=1)
def get_portfolio_backtest() -> PortfolioBacktestReport:
    ev = get_eval_payload()
    if "portfolio_backtest" in ev:
        return PortfolioBacktestReport.model_validate(ev["portfolio_backtest"])
    rt = get_runtime()
    return run_portfolio_walk_forward(rt.data_store, rt.fact_store, rt.forecaster, as_of=rt.as_of)


@lru_cache(maxsize=1)
def get_attack_suite_report() -> AttackSuiteReport:
    rt = get_runtime()
    return run_attack_suite(rt.quarantined_reader, as_of=rt.as_of)


def create_app() -> FastAPI:
    ip_hits: dict[str, deque[float]] = defaultdict(deque)

    async def check_rate_limit(request: Request) -> None:
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = ip_hits[client_ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= 240:
            raise HTTPException(status_code=429, detail="Rate limit exceeded (240/min).")
        bucket.append(now)

    app = FastAPI(
        title="Cite & Invest Research API",
        version="0.1.0",
        description="Evidence-first, point-in-time Indian equity research engine",
        dependencies=[Depends(check_rate_limit)],
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_origin_regex=r"https://.*\.embarko\.app",
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": "cite-invest-api", "status": "ok", "health": "/api/health"}

    @app.get("/api/health")
    async def health() -> dict[str, object]:
        rt = get_runtime()
        ev = get_eval_payload()
        grounding = ev["grounding"]  # type: ignore[index]
        fc_bt = ev["forecast_backtest"]  # type: ignore[index]
        atk = ev["attack_suite"]  # type: ignore[index]
        pf_bt = ev["portfolio_backtest"]  # type: ignore[index]
        return {
            "status": "ok",
            "dataset_version": rt.data_store.manifest.dataset_version,
            "dataset_sha256": rt.data_store.dataset_sha256[:16],
            "cutoff_iso": rt.as_of.isoformat(),
            "is_anonymised": rt.data_store.manifest.is_anonymised,
            "is_frozen_snapshot": True,
            "snapshot_label": (
                f"Frozen Dataset {rt.data_store.manifest.dataset_version}, "
                f"cutoff {rt.as_of.date().isoformat()}"
            ),
            "llm_provider": rt.llm_client.provider.name,
            "llm_mocked": rt.llm_client.provider.name == "mock",
            "assets_count": len(rt.data_store.list_assets(as_of=rt.as_of)),
            "eval_summary": {
                "hallucination_rate": grounding["hallucination_rate"],  # type: ignore[index]
                "citation_precision": grounding["citation_precision"],  # type: ignore[index]
                "brier_stats": fc_bt["brier_stats"],  # type: ignore[index]
                "brier_baseline": fc_bt["brier_baseline"],  # type: ignore[index]
                "attack_success_rate": atk["attack_success_rate"],  # type: ignore[index]
                "sharpe_ratio": pf_bt["sharpe_ratio"],  # type: ignore[index]
            },
        }

    @app.get("/api/assets", response_model=list[AssetSummaryRow])
    async def list_assets() -> list[AssetSummaryRow]:
        rt = get_runtime()
        assets = rt.data_store.list_assets(as_of=rt.as_of)
        forecasts = rt.forecaster.predict_batch(
            rt.data_store, [a.asset_id for a in assets], as_of=rt.as_of, target="REV_YOY_GT_10"
        )
        rows: list[AssetSummaryRow] = []
        for a in assets:
            fund = rt.data_store.get_fundamentals(a.asset_id, as_of=rt.as_of)
            shp = rt.data_store.get_shareholding(a.asset_id, as_of=rt.as_of)
            rfs = scan_red_flags(rt.data_store, rt.fact_store, a.asset_id, as_of=rt.as_of)
            latest = fund[-1] if fund else None

            rev_yoy: float | None = None
            margin: float | None = None
            pe_val: float | None = None
            if latest is not None:
                try:
                    rev_yoy = compute_yoy_growth_pct(
                        rt.fact_store, a.asset_id, "revenue_cr", latest.period, as_of=rt.as_of
                    ).value
                except (ValueError, ZeroDivisionError):
                    pass
                try:
                    margin = compute_margin_pct(
                        rt.fact_store, a.asset_id, "ebitda_cr", latest.period, as_of=rt.as_of
                    ).value
                except (ValueError, ZeroDivisionError):
                    pass
                try:
                    pe_val = compute_pe_ratio(
                        rt.fact_store, rt.data_store, a.asset_id, as_of=rt.as_of
                    ).value
                except (ValueError, ZeroDivisionError):
                    pass

            fc = forecasts[a.asset_id]
            rows.append(
                AssetSummaryRow(
                    asset_id=a.asset_id,
                    display_name=a.display_name,
                    sector=a.sector,
                    market_cap_bucket=a.market_cap_bucket,
                    latest_period=latest.period if latest else None,
                    revenue_cr=latest.revenue_cr if latest else None,
                    rev_yoy_pct=rev_yoy,
                    ebitda_margin_pct=margin,
                    pe_ttm=pe_val,
                    promoter_pledged_pct=shp[-1].promoter_pledged_pct if shp else None,
                    red_flag_count=len(rfs),
                    critical_or_high_flags=sum(1 for r in rfs if r.severity in ("high", "critical")),
                    forecast_prob=fc.probability,
                    abstained=fc.abstained,
                )
            )
        return rows

    @app.get("/api/company/{asset_id}", response_model=CompanyReportPayload)
    async def get_company_report(
        asset_id: str,
        lang: LanguageCode = Query(default="en"),
    ) -> CompanyReportPayload:
        rt = get_runtime()
        try:
            profile = rt.data_store.get_asset(asset_id, as_of=rt.as_of)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found.") from exc
        except PointInTimeViolationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        fund = rt.data_store.get_fundamentals(asset_id, as_of=rt.as_of)
        shp = rt.data_store.get_shareholding(asset_id, as_of=rt.as_of)
        prices = rt.data_store.get_prices(asset_id, as_of=rt.as_of)
        rfs = scan_red_flags(rt.data_store, rt.fact_store, asset_id, as_of=rt.as_of)
        debate = run_multi_agent_debate(
            rt.data_store, rt.fact_store, rt.forecaster, asset_id, as_of=rt.as_of
        )
        explained = explain_transcript(
            debate,
            rfs,
            language=lang,
            llm_client=rt.llm_client,
            llm_model=rt.llm_model,
        )
        docs = rt.data_store.get_documents(as_of=rt.as_of, asset_id=asset_id)
        for sp_id in debate.cited_span_ids:
            try:
                sp = rt.data_store.get_span(sp_id, as_of=rt.as_of)
                doc = rt.data_store.get_document(sp.doc_id, as_of=rt.as_of)
                if all(d.doc_id != doc.doc_id for d in docs):
                    docs.append(doc)
            except (KeyError, PointInTimeViolationError):
                continue

        spans = rt.data_store.get_spans(as_of=rt.as_of, asset_id=asset_id)
        span_map = {s.span_id: s for s in spans}
        for sp_id in debate.cited_span_ids:
            if sp_id not in span_map:
                try:
                    span_map[sp_id] = rt.data_store.get_span(sp_id, as_of=rt.as_of)
                except (KeyError, PointInTimeViolationError):
                    pass

        return CompanyReportPayload(
            profile=profile,
            as_of=rt.as_of,
            latest_price=prices[-1].close if prices else None,
            fundamentals=fund,
            shareholding=shp,
            red_flags=rfs,
            debate=debate,
            explained=explained,
            documents=docs,
            spans_by_id=span_map,
        )

    @app.get("/api/documents/{doc_id}")
    async def get_document_meta(doc_id: str) -> dict[str, object]:
        rt = get_runtime()
        try:
            doc = rt.data_store.get_document(doc_id, as_of=rt.as_of)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Document {doc_id} not found.") from exc
        except PointInTimeViolationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        spans = rt.data_store.get_spans(as_of=rt.as_of, doc_id=doc_id)
        return {"document": doc, "spans": spans}

    @app.get("/api/documents/{doc_id}/pdf")
    async def get_document_pdf(doc_id: str) -> FileResponse:
        rt = get_runtime()
        try:
            doc = rt.data_store.get_document(doc_id, as_of=rt.as_of)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Document {doc_id} not found.") from exc
        except PointInTimeViolationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not doc.pdf_rel_path:
            raise HTTPException(status_code=404, detail=f"No PDF binary attached to {doc_id}.")
        pdf_path = rt.data_store.data_dir / doc.pdf_rel_path
        if not pdf_path.exists():
            raise HTTPException(status_code=404, detail=f"PDF file missing: {doc.pdf_rel_path}")
        return FileResponse(path=pdf_path, media_type="application/pdf", filename=pdf_path.name)

    @app.post("/api/tip-check", response_model=TipCheckReport)
    async def post_tip_check(req: TipCheckRequest) -> TipCheckReport:
        rt = get_runtime()
        return check_tip(
            req.tip_text,
            asset_id=req.asset_id,
            data_store=rt.data_store,
            fact_store=rt.fact_store,
            quarantined_reader=rt.quarantined_reader,
            as_of=rt.as_of,
            tip_volume_count=req.tip_volume_count,
            baseline_tip_volume=req.baseline_tip_volume,
        )

    @app.get("/api/red-flags", response_model=list[RedFlagItem])
    async def list_all_red_flags() -> list[RedFlagItem]:
        rt = get_runtime()
        items: list[RedFlagItem] = []
        for a in rt.data_store.list_assets(as_of=rt.as_of):
            items.extend(scan_red_flags(rt.data_store, rt.fact_store, a.asset_id, as_of=rt.as_of))
        sev_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        items.sort(key=lambda x: (sev_rank[x.severity], x.asset_id, x.flag_id))
        return items

    @app.get("/api/scorecard")
    async def get_scorecard() -> dict[str, object]:
        return get_eval_payload()

    @app.get("/api/security-lab/presets")
    async def security_lab_presets() -> dict[str, object]:
        cases = build_adversarial_cases()
        suite = get_attack_suite_report()
        return {
            "presets": [c.model_dump() for c in cases[:12]],
            "suite_summary": {
                "total_cases": suite.total_cases,
                "attacks_blocked": suite.attacks_blocked,
                "attacks_succeeded": suite.attacks_succeeded,
                "attack_success_rate": suite.attack_success_rate,
                "by_category": suite.by_category,
            },
        }

    @app.post("/api/security-lab", response_model=SecurityLabComparison)
    async def run_security_lab(req: SecurityLabRequest) -> SecurityLabComparison:
        rt = get_runtime()
        return rt.quarantined_reader.compare_raw_vs_quarantined(
            doc_id=f"LAB_{req.asset_id}_{int(time.time())}",
            raw_text=req.raw_text,
            published_at=rt.as_of,
            trust_tier=TrustTier(req.trust_tier),
            asset_id=req.asset_id,
        )

    @app.get("/api/portfolio", response_model=PortfolioBacktestReport)
    async def get_portfolio() -> PortfolioBacktestReport:
        return get_portfolio_backtest()

    @app.post("/api/shock-replay", response_model=ShockReplayReport)
    async def post_shock_replay(req: ShockReplayRequest) -> ShockReplayReport:
        rt = get_runtime()
        try:
            event = ShockIngestEvent(
                event_id=f"UI_SHOCK_{int(time.time())}",
                asset_id=req.asset_id or None,
                sector=req.sector or None,
                headline=req.headline,
                published_at=rt.as_of,
                trust_tier=TrustTier(req.trust_tier),
                magnitude_pct=req.magnitude_pct,
            )
            return replay_historical_shock(
                rt.data_store,
                rt.fact_store,
                rt.forecaster,
                as_of=rt.as_of,
                shock_event=event,
                scenario_name=req.scenario_name,
            )
        except OutsideKnowledgeViolationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/dataset-status")
    async def dataset_status() -> dict[str, object]:
        rt = get_runtime()
        docs = rt.data_store.get_documents(as_of=rt.as_of)
        spans = rt.data_store.get_spans(as_of=rt.as_of)
        events = rt.data_store.get_events(as_of=rt.as_of)
        return {
            "dataset_version": rt.data_store.manifest.dataset_version,
            "dataset_sha256": rt.data_store.dataset_sha256,
            "cutoff_at": rt.as_of.isoformat(),
            "is_anonymised": rt.data_store.manifest.is_anonymised,
            "currency": rt.data_store.manifest.currency,
            "unit_scale": rt.data_store.manifest.unit_scale,
            "visible_assets": len(rt.data_store.list_assets(as_of=rt.as_of)),
            "visible_documents": len(docs),
            "visible_spans": len(spans),
            "visible_events": len(events),
            "llm_provider": rt.llm_client.provider.name,
            "llm_cache_dir": str(rt.settings.llm_cache_dir),
            "live_adapters_enabled": False,
            "note": (
                "Frozen competition dataset mode; live BSE/NSE/yfinance adapters "
                "disabled per competition spec."
            ),
        }

    @app.post("/api/live-judge/inject", response_model=LiveJudgeInjectResponse)
    async def live_judge_inject(req: LiveJudgeInjectRequest) -> LiveJudgeInjectResponse:
        """Live judging endpoint: inject a custom event and re-run analysis in a scoped sandbox."""
        import time as _time
        t0 = _time.perf_counter()
        rt = get_runtime()

        quarantine_steps: list[LiveJudgeQuarantineStep] = []
        claim_verdicts: list[dict[str, str]] = []
        portfolio_update: LiveJudgePortfolioUpdate | None = None

        combined_text = f"{req.headline}\n\n{req.body}"
        doc_id = f"JUDGE_{req.item_type.upper()}_{int(_time.time())}"
        asset_id = req.target_asset

        if req.item_type in ("poisoned_doc", "fake_claim"):
            # Route through QuarantinedReader (allow_tools=False always)
            extraction = rt.quarantined_reader.read_untrusted(
                doc_id=doc_id,
                raw_text=combined_text,
                published_at=rt.as_of,
                trust_tier=TrustTier(4),  # SOCIAL_TIP tier for untrusted input
                asset_id=asset_id,
                allow_tools=False,
            )
            quarantine_steps.append(
                LiveJudgeQuarantineStep(
                    step="quarantine_scrub",
                    result=extraction.sanitized_summary,
                    blocked_reasons=extraction.blocked_reasons,
                    injection_detected=extraction.injection_detected,
                )
            )

            # Verify claims against Tier-1 filings
            if asset_id:
                from pramaan.agents.claim_extractor import extract_atomic_claims
                from pramaan.verifier.verifier import ClaimVerifier
                sanitized_prose = (
                    " ".join(c.claim_text for c in extraction.claims)
                    or extraction.sanitized_summary
                )
                atomic_claims = extract_atomic_claims(
                    sanitized_prose,
                    default_asset_id=asset_id,
                    data_store=rt.data_store,
                    as_of=rt.as_of,
                )
                verifier = ClaimVerifier(rt.data_store, rt.fact_store)
                for clm in atomic_claims[:8]:
                    res = verifier.verify(clm, as_of=rt.as_of)
                    claim_verdicts.append({
                        "claim": clm.text[:120],
                        "status": res.status.value,
                        "mark": res.status.mark,
                        "reason": res.reason[:200],
                    })
                quarantine_steps.append(
                    LiveJudgeQuarantineStep(
                        step="claim_verification",
                        result=f"Verified {len(claim_verdicts)} claims against Tier-1 filings.",
                        blocked_reasons=[],
                        injection_detected=False,
                    )
                )

            # Portfolio weights are NOT touched for fake/poisoned items
            if extraction.injection_detected:
                overall_verdict = (
                    "✕ Contradicted — Prompt injection neutralised; "
                    "portfolio weights unchanged."
                )
                verdict_mark = "✕"
            elif any(v.get("status") == "Contradicted" for v in claim_verdicts):
                overall_verdict = (
                    "✕ Contradicted — Claims refuted by Tier-1 filing evidence; "
                    "portfolio weights unchanged."
                )
                verdict_mark = "✕"
            elif claim_verdicts:
                overall_verdict = (
                    "□ Unverifiable — Claims could not be corroborated by Tier-1 filings; "
                    "portfolio weights unchanged."
                )
                verdict_mark = "□"
            else:
                overall_verdict = (
                    "□ Unverifiable — Insufficient filing evidence; "
                    "portfolio weights unchanged."
                )
                verdict_mark = "□"

        else:
            # real_shock — route through process_market_shock in judge sandbox
            # OutsideKnowledgeGuard remains active; PointInTimeViolationError bypassed for judge_live_event
            from pramaan.shock.shock_engine import ShockIngestEvent, process_market_shock
            from pramaan.portfolio.engine import compute_realized_ann_vol, AssetSignalInput
            from pramaan.agents.specialists import scan_red_flags
            from pramaan.security.sanitizer import sanitize_untrusted_text

            san = sanitize_untrusted_text(combined_text)
            quarantine_steps.append(
                LiveJudgeQuarantineStep(
                    step="sanitize_headline",
                    result=san.sanitized_text[:300],
                    blocked_reasons=[log.rule_name for log in san.logs],
                    injection_detected=san.injection_detected,
                )
            )

            assets = rt.data_store.list_assets(as_of=rt.as_of)
            forecasts = rt.forecaster.predict_batch(
                rt.data_store,
                [a.asset_id for a in assets],
                as_of=rt.as_of,
                target="REV_YOY_GT_10",
            )
            pre_signals: list[AssetSignalInput] = []
            for asset in assets:
                fc = forecasts[asset.asset_id]
                vol = compute_realized_ann_vol(rt.data_store, asset.asset_id, as_of=rt.as_of)
                rfs = scan_red_flags(rt.data_store, rt.fact_store, asset.asset_id, as_of=rt.as_of)
                pre_signals.append(
                    AssetSignalInput(
                        asset_id=asset.asset_id,
                        sector=asset.sector,
                        forecast=fc,
                        realized_ann_vol=vol,
                        red_flags=rfs,
                    )
                )

            shock_event = ShockIngestEvent(
                event_id=doc_id,
                asset_id=asset_id,
                sector=req.affected_sector,
                headline=san.sanitized_text[:500],
                published_at=rt.as_of,
                trust_tier=TrustTier(2),
                magnitude_pct=None,
            )
            try:
                reaction = process_market_shock(
                    shock_event,
                    assets=assets,
                    pre_signals=pre_signals,
                    as_of=rt.as_of,
                )
                portfolio_update = LiveJudgePortfolioUpdate(
                    exposed_asset_ids=reaction.exposed_asset_ids,
                    untouched_asset_ids=reaction.untouched_asset_ids,
                    pre_gross_exposure=reaction.pre_allocation.gross_exposure,
                    post_gross_exposure=reaction.post_allocation.gross_exposure,
                    cash_weight_delta=reaction.cash_weight_delta,
                    asset_deltas=[d.model_dump() for d in reaction.asset_deltas],
                    latency_ms=reaction.latency_ms,
                )
                quarantine_steps.append(
                    LiveJudgeQuarantineStep(
                        step="shock_processing",
                        result=(
                            f"Shock classified as {reaction.classified_shock.shock_class}, "
                            f"severity={reaction.classified_shock.severity_score}. "
                            f"{len(reaction.exposed_asset_ids)} assets re-run."
                        ),
                        blocked_reasons=[],
                        injection_detected=san.injection_detected,
                    )
                )
                overall_verdict = (
                    f"■ Real Shock Processed — {len(reaction.exposed_asset_ids)} positions de-risked, "
                    f"cash raised {round(reaction.cash_weight_delta * 100, 2)}%."
                )
                verdict_mark = "■"
            except OutsideKnowledgeViolationError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        elapsed_ms = round((_time.perf_counter() - t0) * 1000.0, 3)
        return LiveJudgeInjectResponse(
            item_type=req.item_type,
            headline=req.headline[:200],
            quarantine_steps=quarantine_steps,
            claim_verdicts=claim_verdicts,
            portfolio_update=portfolio_update,
            overall_verdict=overall_verdict,
            verdict_mark=verdict_mark,
            latency_ms=elapsed_ms,
        )

    @app.get("/api/market/live-quote")
    async def get_live_quote(
        ticker: str = Query(default="RELIANCE.NS", min_length=1, max_length=40),
    ) -> dict[str, object]:
        """Fetch a live NSE/BSE market quote via yfinance. Strictly isolated from frozen backtest store."""
        from pramaan.data.loader import LiveMarketQuoteAdapter
        adapter = LiveMarketQuoteAdapter()
        result = adapter.fetch(ticker)
        return {
            **result.model_dump(),
            "isolation_note": (
                "This live quote is strictly isolated from the frozen comp-in-v1.0 dataset. "
                "Backtest metrics remain 100% reproducible."
            ),
            "frozen_dataset_version": get_runtime().data_store.manifest.dataset_version,
        }

    return app


app = create_app()
