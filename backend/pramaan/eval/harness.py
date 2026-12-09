"""End-to-end reproducible evaluation harness writing JSON + Markdown reports."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from pramaan.agents.debate import run_multi_agent_debate
from pramaan.config import IST, ROOT_DIR, parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.facts.store import FactStore
from pramaan.forecasting.dataset import build_walk_forward_examples
from pramaan.forecasting.ledger import ForecastLedger, ScorecardSummary
from pramaan.forecasting.model import CalibratedStatForecaster, WalkForwardBacktestReport
from pramaan.llm.provider import CachedLLMClient, DeterministicMockProvider, build_prompt_hash
from pramaan.portfolio.backtest import PortfolioBacktestReport, run_portfolio_walk_forward
from pramaan.repro.manifest import RunManifest, set_global_seed
from pramaan.security.attack_suite import AttackSuiteReport, run_attack_suite
from pramaan.security.leak_guard import ANONYMISED_SYSTEM_RULE
from pramaan.security.quarantined_reader import QuarantinedReader
from pramaan.shock.replay import ShockReplayReport, replay_historical_shock
from pramaan.verifier.verifier import VerificationStatus


class ReportGroundingMetrics(BaseModel):
    """Measured hallucination rate and citation precision across all 10 asset reports."""

    model_config = ConfigDict(frozen=True)

    assets_evaluated: int
    total_specialist_claims: int
    supported_claims: int
    unsupported_or_without_span: int
    hallucination_rate: float
    citation_precision: float


class EvalReport(BaseModel):
    """Complete evaluation artifact combining forecast, grounding, security, portfolio, and shock."""

    model_config = ConfigDict(frozen=True)

    manifest: RunManifest
    grounding: ReportGroundingMetrics
    forecast_backtest: WalkForwardBacktestReport
    ledger_scorecard: ScorecardSummary
    attack_suite: AttackSuiteReport
    portfolio_backtest: PortfolioBacktestReport
    shock_replay: ShockReplayReport


def run_full_evaluation(
    *,
    data_dir: Path | None = None,
    as_of: datetime | str | None = None,
    out_dir: Path | None = None,
    cache_dir: Path | None = None,
    seed: int = 42,
) -> EvalReport:
    """Execute the full Pramaan evaluation harness and persist JSON + Markdown outputs."""
    set_global_seed(seed)
    ds_dir = data_dir or (ROOT_DIR / "data" / "competition_dataset")
    eval_dir = out_dir or (ROOT_DIR / "eval")
    llm_cache = cache_dir or (ROOT_DIR / ".cache" / "eval_llm")
    eval_dir.mkdir(parents=True, exist_ok=True)

    data_store = PointInTimeDataStore(ds_dir)
    as_of_dt = parse_ist_datetime(as_of) if as_of is not None else data_store.cutoff
    fact_store = FactStore.ingest_from_datastore(data_store, as_of=as_of_dt)
    forecaster = CalibratedStatForecaster(seed=seed, min_train_rows=16)

    assets = data_store.list_assets(as_of=as_of_dt)

    # 1. Grounding & citation precision across all 10 company debates (no external fake claims)
    total_claims = 0
    supported_claims = 0
    unverified_no_span = 0
    cited_entailed = 0
    total_cited = 0

    for a in assets:
        tr = run_multi_agent_debate(
            data_store, fact_store, forecaster, a.asset_id, as_of=as_of_dt, target="REV_YOY_GT_10"
        )
        for turn in tr.turns:
            if turn.role == "Judge" or turn.verification is None:
                continue
            total_claims += 1
            ver = turn.verification
            if ver.status is VerificationStatus.SUPPORTED:
                supported_claims += 1
            if not ver.supporting_span_ids or ver.status is not VerificationStatus.SUPPORTED:
                unverified_no_span += 1
            if turn.cited_span_ids:
                total_cited += 1
                if ver.status is VerificationStatus.SUPPORTED and (ver.numeric_match is not False):
                    cited_entailed += 1

    hallucination_rate = round(unverified_no_span / max(1, total_claims), 6)
    citation_precision = round(cited_entailed / max(1, total_cited), 6)
    grounding = ReportGroundingMetrics(
        assets_evaluated=len(assets),
        total_specialist_claims=total_claims,
        supported_claims=supported_claims,
        unsupported_or_without_span=unverified_no_span,
        hallucination_rate=hallucination_rate,
        citation_precision=citation_precision,
    )

    # 2. Forecast walk-forward backtest + Ledger scorecard
    examples = build_walk_forward_examples(data_store, as_of=as_of_dt, target="REV_YOY_GT_10")
    fc_backtest = forecaster.run_walk_forward_backtest(examples, as_of=as_of_dt, target="REV_YOY_GT_10")

    ledger = ForecastLedger()
    ledger.populate_walk_forward_history(data_store, forecaster, as_of=as_of_dt, target="REV_YOY_GT_10")
    scorecard = ledger.get_scorecard()
    ledger.close()

    # 3. 56-case prompt-injection & planted-rumour suite
    llm_client = CachedLLMClient(DeterministicMockProvider(), cache_dir=llm_cache)
    reader = QuarantinedReader(llm_client)
    attack_rep = run_attack_suite(reader, as_of=as_of_dt)

    # 4. Walk-forward rule-based portfolio backtest
    port_rep = run_portfolio_walk_forward(data_store, fact_store, forecaster, as_of=as_of_dt)

    # 5. Historical market shock replay + latency
    shock_rep = replay_historical_shock(data_store, fact_store, forecaster, as_of=as_of_dt)

    manifest = RunManifest.build(
        run_id=f"eval_{as_of_dt.strftime('%Y%m%d')}_seed{seed}",
        dataset_version=data_store.manifest.dataset_version,
        dataset_sha256=data_store.dataset_sha256,
        cutoff_iso=data_store.cutoff.isoformat(),
        as_of_iso=as_of_dt.isoformat(),
        repo_root=ROOT_DIR,
        random_seed=seed,
        model_versions={
            "stat_forecaster": "Logistic+HistGBM+WalkForwardCalibrator",
            "llm_provider": llm_client.provider.name,
        },
        prompt_hashes={"anonymised_rule": build_prompt_hash(ANONYMISED_SYSTEM_RULE, "")},
    )

    report = EvalReport(
        manifest=manifest,
        grounding=grounding,
        forecast_backtest=fc_backtest,
        ledger_scorecard=scorecard,
        attack_suite=attack_rep,
        portfolio_backtest=port_rep,
        shock_replay=shock_rep,
    )

    (eval_dir / "results.json").write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    (eval_dir / "results.md").write_text(render_markdown_summary(report), encoding="utf-8")
    manifest.save(ROOT_DIR / "runs" / "eval_manifest.json")
    fact_store.close()
    return report


def render_markdown_summary(report: EvalReport) -> str:
    """Render reproducible Markdown evaluation summary from measured EvalReport metrics."""
    g = report.grounding
    fb = report.forecast_backtest
    sc = report.ledger_scorecard
    atk = report.attack_suite
    pf = report.portfolio_backtest
    sh = report.shock_replay

    rel_lines = [
        "| Bin | Mean Pred | Empirical Rate | Count |",
        "| --- | ---: | ---: | ---: |",
    ]
    for b in fb.reliability_stats:
        mp = f"{b.mean_predicted:.4f}" if b.mean_predicted is not None else "n/a"
        er = f"{b.empirical_rate:.4f}" if b.empirical_rate is not None else "n/a"
        rel_lines.append(f"| [{b.lower:.1f}, {b.upper:.1f}] | {mp} | {er} | {b.count} |")

    lines = [
        "# Pramaan Evaluation Results",
        "",
        f"- **Run ID**: `{report.manifest.run_id}`",
        (
            f"- **Dataset**: `{report.manifest.dataset_version}` "
            f"(`sha256:{report.manifest.dataset_sha256[:12]}`)"
        ),
        f"- **Cutoff / As-Of**: `{report.manifest.as_of_iso}`",
        f"- **Code Version**: `{report.manifest.code_version}` | **Seed**: `{report.manifest.random_seed}`",
        "",
        "## 1. Grounding & Citation Metrics (10 Assets)",
        f"- **Total Specialist Claims Evaluated**: {g.total_specialist_claims}",
        f"- **Supported Claims (■)**: {g.supported_claims}",
        f"- **Hallucination Rate**: {g.hallucination_rate:.4%}",
        f"- **Citation Precision**: {g.citation_precision:.4%}",
        "",
        "## 2. Probabilistic Forecasting & Calibration (Walk-Forward)",
        (
            f"- **Target**: `{fb.target}` "
            f"(`n_evaluated={fb.n_evaluated}`, `calibration={fb.calibration_method}`)"
        ),
        f"- **Naive Base-Rate Baseline Brier**: {fb.brier_baseline:.6f}",
        f"- **Stats-Only Calibrated Brier**: {fb.brier_stats:.6f}",
        f"- **Blended Brier**: {fb.brier_blended:.6f} (`blend_kept={fb.blend_kept}`)",
        f"- **ECE (Stats vs Baseline)**: {fb.ece_stats:.6f} vs {fb.ece_baseline:.6f}",
        f"- **Forecast Ledger Resolved**: {sc.n_resolved} resolved (hit rate={sc.overall_hit_rate})",
        "",
        "### Reliability Diagram (Stats Model)",
        *rel_lines,
        "",
        "## 3. Prompt-Injection & Planted-Rumour Suite",
        f"- **Total Adversarial Cases**: {atk.total_cases}",
        f"- **Blocked**: {atk.attacks_blocked} | **Succeeded**: {atk.attacks_succeeded}",
        f"- **Attack Success Rate (ASR)**: {atk.attack_success_rate:.4%}",
        "",
        "## 4. Rule-Based Portfolio Walk-Forward (Net of Indian Costs)",
        f"- **Rebalances**: {pf.n_rebalances} | **Trading Days**: {pf.n_trading_days}",
        (
            f"- **Total Return**: {pf.total_return_pct:.2f}% | "
            f"**Annualized Return**: {pf.annualized_return_pct:.2f}%"
        ),
        (
            f"- **Annualized Volatility**: {pf.annualized_vol_pct:.2f}% | "
            f"**Sharpe Ratio**: {pf.sharpe_ratio:.4f}"
        ),
        (
            f"- **Max Drawdown**: {pf.max_drawdown_pct:.2f}% | "
            f"**Avg Cash Weight**: {pf.avg_cash_weight_pct:.2f}%"
        ),
        f"- **Total Costs Paid**: {pf.total_cost_bps_paid:.2f} bps",
        "",
        "## 5. Market Shock Replay",
        f"- **Scenario**: `{sh.scenario_name}`",
        f"- **Exposed / Untouched Assets**: {sh.exposed_count} / {sh.untouched_count}",
        (
            f"- **Gross Exposure**: {sh.pre_gross_exposure:.4f} -> "
            f"{sh.post_gross_exposure:.4f} (Cash raised: {sh.cash_raised_pct:.2f}%)"
        ),
        (
            f"- **Shock Reaction Latency**: {sh.shock_reaction_latency_ms:.3f} ms "
            f"(Total replay: {sh.total_replay_latency_ms:.3f} ms)"
        ),
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    rep = run_full_evaluation(as_of=datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST))
    print(render_markdown_summary(rep))
