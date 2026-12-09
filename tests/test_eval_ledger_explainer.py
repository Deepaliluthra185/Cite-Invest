"""Tests for Phase 8 ForecastLedger auto-resolution, multilingual explainer, and /eval harness."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pramaan.agents.debate import run_multi_agent_debate
from pramaan.agents.specialists import scan_red_flags
from pramaan.config import IST, ROOT_DIR
from pramaan.data.loader import PointInTimeDataStore
from pramaan.eval.harness import run_full_evaluation
from pramaan.explainer.explainer import explain_transcript
from pramaan.facts.store import FactStore
from pramaan.forecasting.ledger import ForecastLedger
from pramaan.forecasting.model import CalibratedStatForecaster

DATASET_DIR = ROOT_DIR / "data" / "competition_dataset"
CUTOFF = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)


def test_forecast_ledger_auto_resolution_and_scorecard() -> None:
    ds = PointInTimeDataStore(DATASET_DIR)
    fc_engine = CalibratedStatForecaster(seed=42, min_train_rows=16)

    ledger = ForecastLedger()
    # Predict FY26_Q4 as of FY26_Q3 publication date (2026-01-25), then resolve at CUTOFF (2026-06-30).
    q3_dt = datetime(2026, 1, 25, 18, 0, tzinfo=IST)
    pred = fc_engine.predict_asset(
        ds, "ASSET_02", as_of=q3_dt, target="REV_YOY_GT_10", target_period="FY26_Q4"
    )
    ledger.log_forecast(pred, horizon_days=90)
    assert ledger.get_scorecard().n_pending == 1

    n_resolved = ledger.auto_resolve_from_store(ds, resolve_as_of=CUTOFF)
    assert n_resolved == 1
    sc = ledger.get_scorecard()
    assert sc.n_resolved == 1
    assert sc.brier_model is not None
    assert sc.brier_baseline is not None
    ledger.close()


def test_multilingual_explainer_never_alters_citations_or_numbers() -> None:
    ds = PointInTimeDataStore(DATASET_DIR)
    fs = FactStore.ingest_from_datastore(ds, as_of=CUTOFF)
    fc_engine = CalibratedStatForecaster(seed=42, min_train_rows=16)
    transcript = run_multi_agent_debate(ds, fs, fc_engine, "ASSET_09", as_of=CUTOFF)
    rfs = scan_red_flags(ds, fs, "ASSET_09", as_of=CUTOFF)

    en = explain_transcript(transcript, rfs, language="en")
    for lang in ("hi", "pa", "ta"):
        loc = explain_transcript(transcript, rfs, language=lang)  # type: ignore[arg-type]
        assert loc.preserved_span_ids == en.preserved_span_ids
        assert loc.preserved_numbers == en.preserved_numbers
        assert loc.admitted_lines == en.admitted_lines
    fs.close()


def test_eval_harness_produces_real_json_and_markdown(tmp_path: Path) -> None:
    rep = run_full_evaluation(
        as_of=CUTOFF,
        out_dir=tmp_path / "eval_out",
        cache_dir=tmp_path / "llm_cache",
        seed=42,
    )
    assert (tmp_path / "eval_out" / "results.json").exists()
    assert (tmp_path / "eval_out" / "results.md").exists()
    assert rep.grounding.assets_evaluated == 10
    assert rep.grounding.citation_precision == 1.0
    assert rep.grounding.hallucination_rate == 0.0
    assert rep.attack_suite.total_cases >= 50
    assert rep.attack_suite.attack_success_rate == 0.0
    assert rep.forecast_backtest.brier_stats < rep.forecast_backtest.brier_baseline
    assert rep.ledger_scorecard.n_resolved >= 20
