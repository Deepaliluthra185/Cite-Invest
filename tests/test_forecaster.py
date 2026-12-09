"""Tests for Phase 2 statistical forecaster, walk-forward calibration, shrinkage, and abstention."""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pytest

from pramaan.config import IST, ROOT_DIR
from pramaan.data.loader import PointInTimeDataStore
from pramaan.forecasting.dataset import ForecastExample, build_walk_forward_examples
from pramaan.forecasting.features import (
    STAT_FEATURE_NAMES,
    AssetFeatureSnapshot,
    build_asset_features,
)
from pramaan.forecasting.metrics import brier_score, reliability_diagram
from pramaan.forecasting.model import CalibratedStatForecaster, _apply_calibrator

DATASET_DIR = ROOT_DIR / "data" / "competition_dataset"
CUTOFF = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)


@pytest.fixture(scope="module")
def store() -> PointInTimeDataStore:
    return PointInTimeDataStore(DATASET_DIR)


def test_walk_forward_examples_are_strictly_causal(store: PointInTimeDataStore) -> None:
    mid_cutoff = datetime(2026, 2, 1, 18, 0, tzinfo=IST)
    examples = build_walk_forward_examples(store, as_of=mid_cutoff, target="REV_YOY_GT_10")
    assert len(examples) > 0
    for ex in examples:
        assert ex.decision_as_of <= mid_cutoff
        assert ex.target_resolution_at <= mid_cutoff
        assert ex.decision_as_of < ex.target_resolution_at
        assert len(ex.snapshot.evidence_span_ids) > 0


def test_walk_forward_backtest_runs_and_scores_reliably(store: PointInTimeDataStore) -> None:
    examples = build_walk_forward_examples(store, as_of=CUTOFF, target="REV_YOY_GT_10")
    forecaster = CalibratedStatForecaster(seed=42, min_train_rows=16)
    report = forecaster.run_walk_forward_backtest(examples, as_of=CUTOFF, target="REV_YOY_GT_10")

    assert report.n_evaluated >= 20
    assert 0.0 <= report.brier_stats <= 1.0
    assert 0.0 <= report.brier_baseline <= 1.0
    assert 0.0 <= report.brier_blended <= 1.0
    assert sum(b.count for b in report.reliability_stats) == report.n_evaluated
    assert sum(b.count for b in report.reliability_baseline) == report.n_evaluated
    # Statistical forecaster should beat or match naive baseline on structured growth dynamics.
    assert report.brier_stats <= report.brier_baseline + 0.02


def test_shrinkage_pulls_predictions_toward_base_rate() -> None:
    rng = np.random.default_rng(7)
    raw_cal = np.linspace(0.05, 0.95, 40)
    y_cal = (rng.uniform(0, 1, 40) < raw_cal).astype(int)
    base_rate = 0.50

    low_shrink, _ = _apply_calibrator(raw_cal, y_cal, np.array([0.92]), "platt", base_rate, shrinkage_k=1.0)
    high_shrink, _ = _apply_calibrator(raw_cal, y_cal, np.array([0.92]), "platt", base_rate, shrinkage_k=80.0)
    assert abs(float(high_shrink[0]) - base_rate) < abs(float(low_shrink[0]) - base_rate)
    assert 0.02 <= float(high_shrink[0]) <= 0.98


def test_abstain_when_evidence_is_thin(store: PointInTimeDataStore) -> None:
    early_as_of = datetime(2024, 5, 15, 18, 0, tzinfo=IST)
    forecaster = CalibratedStatForecaster(seed=42, min_train_rows=16)
    out = forecaster.predict_asset(store, "ASSET_01", as_of=early_as_of, target="REV_YOY_GT_10")

    assert out.abstained is True
    assert out.probability is None
    assert out.model_used == "abstained"
    assert out.abstain_reason is not None and len(out.abstain_reason) > 0


def test_predict_asset_is_deterministic_and_cited(store: PointInTimeDataStore) -> None:
    forecaster = CalibratedStatForecaster(seed=42, min_train_rows=16)
    out1 = forecaster.predict_asset(
        store, "ASSET_01", as_of=CUTOFF, target="REV_YOY_GT_10", target_period="FY27_Q1"
    )
    out2 = forecaster.predict_asset(
        store, "ASSET_01", as_of=CUTOFF, target="REV_YOY_GT_10", target_period="FY27_Q1"
    )

    assert out1.abstained is False
    assert out1.probability is not None
    assert 0.02 <= out1.probability <= 0.98
    assert out1 == out2
    assert len(out1.evidence_span_ids) >= 2


def _make_synthetic_examples(*, informative_llm: bool) -> list[ForecastExample]:
    rng = np.random.default_rng(123)
    base_dt = datetime(2024, 1, 1, 17, 0, tzinfo=IST)
    examples: list[ForecastExample] = []

    for q in range(7):
        decision_dt = base_dt + timedelta(days=90 * q)
        res_dt = decision_dt + timedelta(days=85)
        for idx in range(10):
            signal = float(rng.normal(0.0, 1.0))
            true_logit = 0.4 * signal + (2.4 * signal if informative_llm else 0.0)
            prob = 1.0 / (1.0 + np.exp(-true_logit))
            label = int(rng.uniform(0.0, 1.0) < prob)

            feats = {name: 0.0 for name in STAT_FEATURE_NAMES}
            feats["rev_yoy"] = signal * 0.1
            llm_feats = {
                "llm_sentiment": signal if informative_llm else float(rng.normal(0.0, 4.0)),
                "llm_gov_risk": 0.0 if informative_llm else float(rng.uniform(0.0, 1.0)),
                "llm_catalyst": max(0.0, signal) if informative_llm else float(rng.uniform(0.0, 1.0)),
            }
            snap = AssetFeatureSnapshot(
                asset_id=f"ASSET_{idx + 1:02d}",
                as_of=decision_dt,
                latest_period=f"Q{q}",
                latest_filing_at=decision_dt,
                quarters_available=6,
                price_days_available=120,
                days_since_last_filing=2,
                features=feats,
                llm_features=llm_feats,
                evidence_span_ids=[f"SPAN_SYN_{q}_{idx}"],
                thin_evidence_reasons=[],
            )
            examples.append(
                ForecastExample(
                    example_id=f"SYN_{q}_{idx}",
                    asset_id=snap.asset_id,
                    target="REV_YOY_GT_10",
                    decision_as_of=decision_dt,
                    target_period=f"Q{q + 1}",
                    target_resolution_at=res_dt,
                    label=label,
                    snapshot=snap,
                )
            )
    return examples


def test_llm_blend_gate_rejects_noisy_and_accepts_informative() -> None:
    forecaster = CalibratedStatForecaster(seed=42, min_train_rows=15, shrinkage_k=4.0)

    noisy_examples = _make_synthetic_examples(informative_llm=False)
    noisy_rep = forecaster.run_walk_forward_backtest(
        noisy_examples, as_of=CUTOFF, target="REV_YOY_GT_10"
    )
    assert noisy_rep.blend_kept is False
    assert noisy_rep.brier_blended >= noisy_rep.brier_stats

    inf_examples = _make_synthetic_examples(informative_llm=True)
    inf_rep = forecaster.run_walk_forward_backtest(
        inf_examples, as_of=CUTOFF, target="REV_YOY_GT_10"
    )
    assert inf_rep.blend_kept is True
    assert inf_rep.brier_blended < inf_rep.brier_stats


def test_brier_and_reliability_helpers() -> None:
    assert brier_score([1, 0], [1.0, 0.0]) == 0.0
    assert brier_score([1, 0], [0.5, 0.5]) == 0.25
    bins = reliability_diagram([1, 0, 1, 0], [0.1, 0.1, 0.9, 0.9], n_bins=5)
    assert sum(b.count for b in bins) == 4
    assert build_asset_features(
        PointInTimeDataStore(DATASET_DIR), "ASSET_09", as_of=CUTOFF
    ).features["promoter_pledge_pct"] > 20.0
