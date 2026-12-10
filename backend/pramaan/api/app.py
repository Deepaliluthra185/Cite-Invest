"""FastAPI application for Pramaan with strict point-in-time guards and rate limiting."""

from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from datetime import datetime
from functools import lru_cache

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
        if self.settings.llm_provider == "gemini" and self.settings.gemini_api_key:
            provider = GeminiProvider(self.settings.gemini_api_key)
        else:
            provider = DeterministicMockProvider()
        self.llm_client = CachedLLMClient(provider, cache_dir=self.settings.llm_cache_dir)
        self.quarantined_reader = QuarantinedReader(
            self.llm_client, model=self.settings.llm_model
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
        explained = explain_transcript(debate, rfs, language=lang)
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

    return app


app = create_app()
