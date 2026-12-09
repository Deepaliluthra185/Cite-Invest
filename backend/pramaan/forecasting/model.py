"""Walk-forward statistical forecaster with Platt/Isotonic calibration, shrinkage, and abstention."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.forecasting.dataset import ForecastExample, build_walk_forward_examples
from pramaan.forecasting.features import (
    LLMFeatureSignal,
    TargetName,
    build_asset_features,
)
from pramaan.forecasting.metrics import (
    ReliabilityBin,
    brier_score,
    expected_calibration_error,
    reliability_diagram,
)


class WalkForwardBacktestReport(BaseModel):
    """Out-of-sample walk-forward evaluation comparing stats, LLM blend, and base-rate baseline."""

    model_config = ConfigDict(frozen=True)

    target: TargetName
    as_of: datetime
    n_evaluated: int
    brier_baseline: float
    brier_stats: float
    brier_blended: float
    ece_stats: float
    ece_baseline: float
    blend_kept: bool
    calibration_method: Literal["platt", "isotonic", "shrinkage_only"]
    reliability_stats: list[ReliabilityBin]
    reliability_baseline: list[ReliabilityBin]


class ForecastOutput(BaseModel):
    """Point-in-time calibrated probabilistic forecast with explicit abstention support."""

    model_config = ConfigDict(frozen=True)

    forecast_id: str
    asset_id: str
    target: TargetName
    as_of: datetime
    target_period: str
    abstained: bool
    abstain_reason: str | None
    probability: float | None
    raw_probability: float | None
    base_rate: float
    uncertainty_halfwidth: float | None
    model_used: Literal["abstained", "stats_only", "stats_plus_llm_blend"]
    calibration_method: str
    blend_kept: bool
    backtest_brier_stats: float | None
    backtest_brier_baseline: float | None
    backtest_brier_blended: float | None
    n_train_examples: int
    evidence_span_ids: list[str]


class _StatEnsemble:
    """Regularized LogisticRegression + HistGradientBoosting ensemble."""

    def __init__(self, seed: int) -> None:
        self.logistic = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.35, max_iter=500, random_state=seed)),
            ]
        )
        self.gbm = HistGradientBoostingClassifier(
            max_depth=2,
            max_iter=40,
            learning_rate=0.06,
            l2_regularization=2.0,
            min_samples_leaf=5,
            random_state=seed,
        )

    def fit(self, X: np.ndarray, y: np.ndarray) -> _StatEnsemble:
        self.logistic.fit(X, y)
        self.gbm.fit(X, y)
        return self

    def predict_pos_proba(self, X: np.ndarray) -> np.ndarray:
        p_log = self.logistic.predict_proba(X)[:, 1]
        p_gbm = self.gbm.predict_proba(X)[:, 1]
        return 0.5 * p_log + 0.5 * p_gbm


def _apply_calibrator(
    raw_cal_probs: np.ndarray,
    y_cal: np.ndarray,
    raw_test_probs: np.ndarray,
    method: Literal["auto", "platt", "isotonic"],
    base_rate: float,
    shrinkage_k: float,
) -> tuple[np.ndarray, Literal["platt", "isotonic", "shrinkage_only"]]:
    """Calibrate probabilities on OOF slice only and shrink toward historical base rate."""
    used_method: Literal["platt", "isotonic", "shrinkage_only"] = "shrinkage_only"
    cal_probs = raw_test_probs.copy()

    if len(y_cal) >= 12 and len(np.unique(y_cal)) >= 2:
        chosen = method
        if chosen == "auto":
            chosen = "isotonic" if len(y_cal) >= 25 else "platt"

        if chosen == "isotonic":
            iso = IsotonicRegression(y_min=0.02, y_max=0.98, out_of_bounds="clip")
            iso.fit(raw_cal_probs, y_cal)
            cal_probs = np.asarray(iso.predict(raw_test_probs), dtype=float)
            used_method = "isotonic"
        else:
            eps = 1e-4
            clipped_tr = np.clip(raw_cal_probs, eps, 1.0 - eps)
            logits_tr = np.log(clipped_tr / (1.0 - clipped_tr)).reshape(-1, 1)
            clipped_te = np.clip(raw_test_probs, eps, 1.0 - eps)
            logits_te = np.log(clipped_te / (1.0 - clipped_te)).reshape(-1, 1)
            platt = LogisticRegression(C=1.0, max_iter=200)
            platt.fit(logits_tr, y_cal)
            cal_probs = platt.predict_proba(logits_te)[:, 1]
            used_method = "platt"

    alpha = shrinkage_k / (shrinkage_k + max(1, len(y_cal)))
    shrunk = (1.0 - alpha) * cal_probs + alpha * base_rate
    return np.clip(shrunk, 0.02, 0.98), used_method


def _smooth_base_rate(y_train: np.ndarray) -> float:
    """Beta(1, 1) Laplace-smoothed empirical positive rate."""
    return float((np.sum(y_train) + 1.0) / (len(y_train) + 2.0))


class CalibratedStatForecaster:
    """Walk-forward calibrated statistical forecaster with Brier-gated LLM feature blending."""

    def __init__(
        self,
        *,
        seed: int = 42,
        min_train_rows: int = 16,
        shrinkage_k: float = 12.0,
        calibration: Literal["auto", "platt", "isotonic"] = "auto",
    ) -> None:
        self.seed = seed
        self.min_train_rows = min_train_rows
        self.shrinkage_k = shrinkage_k
        self.calibration = calibration

    def _collect_walk_forward(
        self,
        examples: list[ForecastExample],
    ) -> tuple[
        list[int],
        list[float],
        list[float],
        list[float],
        list[float],
        list[float],
        Literal["platt", "isotonic", "shrinkage_only"],
    ]:
        ordered = sorted(examples, key=lambda e: (e.decision_as_of, e.asset_id))
        unique_dates = sorted({ex.decision_as_of for ex in ordered})

        y_true_all: list[int] = []
        p_base_all: list[float] = []
        p_stat_all: list[float] = []
        p_blend_all: list[float] = []
        oof_stat_probs: list[float] = []
        oof_blend_probs: list[float] = []
        last_cal_method: Literal["platt", "isotonic", "shrinkage_only"] = "shrinkage_only"

        for fold_dt in unique_dates:
            train_ex = [ex for ex in ordered if ex.target_resolution_at <= fold_dt]
            test_ex = [ex for ex in ordered if ex.decision_as_of == fold_dt]
            if len(train_ex) < self.min_train_rows or not test_ex:
                continue

            y_tr = np.array([ex.label for ex in train_ex], dtype=int)
            if len(np.unique(y_tr)) < 2:
                continue

            X_tr_stat = np.vstack([ex.snapshot.to_stat_vector() for ex in train_ex])
            X_te_stat = np.vstack([ex.snapshot.to_stat_vector() for ex in test_ex])
            X_tr_blend = np.vstack([ex.snapshot.to_blended_vector() for ex in train_ex])
            X_te_blend = np.vstack([ex.snapshot.to_blended_vector() for ex in test_ex])

            stat_ens = _StatEnsemble(self.seed).fit(X_tr_stat, y_tr)
            blend_ens = _StatEnsemble(self.seed).fit(X_tr_blend, y_tr)

            raw_te_stat = stat_ens.predict_pos_proba(X_te_stat)
            raw_te_blend = blend_ens.predict_pos_proba(X_te_blend)
            base_rate = _smooth_base_rate(y_tr)

            if len(y_true_all) >= 12 and len(set(y_true_all)) >= 2:
                cal_tr_stat = np.array(oof_stat_probs, dtype=float)
                cal_tr_blend = np.array(oof_blend_probs, dtype=float)
                cal_y = np.array(y_true_all, dtype=int)
            else:
                cal_tr_stat = stat_ens.predict_pos_proba(X_tr_stat)
                cal_tr_blend = blend_ens.predict_pos_proba(X_tr_blend)
                cal_y = y_tr

            cal_te_stat, last_cal_method = _apply_calibrator(
                cal_tr_stat, cal_y, raw_te_stat, self.calibration, base_rate, self.shrinkage_k
            )
            cal_te_blend, _ = _apply_calibrator(
                cal_tr_blend, cal_y, raw_te_blend, self.calibration, base_rate, self.shrinkage_k
            )

            for i, ex in enumerate(test_ex):
                y_true_all.append(ex.label)
                p_base_all.append(base_rate)
                p_stat_all.append(float(cal_te_stat[i]))
                p_blend_all.append(float(cal_te_blend[i]))
                oof_stat_probs.append(float(raw_te_stat[i]))
                oof_blend_probs.append(float(raw_te_blend[i]))

        return (
            y_true_all,
            p_base_all,
            p_stat_all,
            p_blend_all,
            oof_stat_probs,
            oof_blend_probs,
            last_cal_method,
        )

    def run_walk_forward_backtest(
        self,
        examples: list[ForecastExample],
        *,
        as_of: datetime,
        target: TargetName,
    ) -> WalkForwardBacktestReport:
        """Evaluate stats-only, stats+LLM blend, and naive base rate strictly out-of-sample."""
        (
            y_true_all,
            p_base_all,
            p_stat_all,
            p_blend_all,
            _,
            _,
            last_cal_method,
        ) = self._collect_walk_forward(examples)

        if not y_true_all:
            raise ValueError(
                f"Insufficient walk-forward folds for target={target} at as_of={as_of.isoformat()} "
                f"(examples={len(examples)}, min_train_rows={self.min_train_rows})."
            )

        b_base = brier_score(y_true_all, p_base_all)
        b_stat = brier_score(y_true_all, p_stat_all)
        b_blend = brier_score(y_true_all, p_blend_all)
        ece_stat = expected_calibration_error(y_true_all, p_stat_all, n_bins=5)
        ece_base = expected_calibration_error(y_true_all, p_base_all, n_bins=5)

        return WalkForwardBacktestReport(
            target=target,
            as_of=as_of,
            n_evaluated=len(y_true_all),
            brier_baseline=round(b_base, 6),
            brier_stats=round(b_stat, 6),
            brier_blended=round(b_blend, 6),
            ece_stats=round(ece_stat, 6),
            ece_baseline=round(ece_base, 6),
            blend_kept=(b_blend < b_stat),
            calibration_method=last_cal_method,
            reliability_stats=reliability_diagram(y_true_all, p_stat_all, n_bins=5),
            reliability_baseline=reliability_diagram(y_true_all, p_base_all, n_bins=5),
        )

    def _abstained_output(
        self,
        *,
        fid: str,
        asset_id: str,
        target: TargetName,
        as_of_dt: datetime,
        target_period: str,
        reason: str,
        base_rate: float,
        n_train: int,
        evidence_span_ids: list[str],
    ) -> ForecastOutput:
        return ForecastOutput(
            forecast_id=fid,
            asset_id=asset_id,
            target=target,
            as_of=as_of_dt,
            target_period=target_period,
            abstained=True,
            abstain_reason=reason,
            probability=None,
            raw_probability=None,
            base_rate=round(base_rate, 4),
            uncertainty_halfwidth=None,
            model_used="abstained",
            calibration_method="none",
            blend_kept=False,
            backtest_brier_stats=None,
            backtest_brier_baseline=None,
            backtest_brier_blended=None,
            n_train_examples=n_train,
            evidence_span_ids=evidence_span_ids,
        )

    def predict_batch(
        self,
        store: PointInTimeDataStore,
        asset_ids: list[str],
        *,
        as_of: datetime | str,
        target: TargetName = "REV_YOY_GT_10",
        target_period: str = "NEXT_Q",
        llm_signals: dict[str, LLMFeatureSignal] | None = None,
    ) -> dict[str, ForecastOutput]:
        """Generate calibrated point-in-time forecasts for multiple assets sharing one fit at as_of."""
        as_of_dt = parse_ist_datetime(as_of)
        snapshots = {
            aid: build_asset_features(
                store, aid, as_of=as_of_dt, llm_signal=(llm_signals or {}).get(aid)
            )
            for aid in asset_ids
        }
        examples = build_walk_forward_examples(store, as_of=as_of_dt, target=target)
        train_ex = [ex for ex in examples if ex.target_resolution_at <= as_of_dt]
        y_tr = np.array([ex.label for ex in train_ex], dtype=int) if train_ex else np.array([], dtype=int)
        base_rate = _smooth_base_rate(y_tr) if len(y_tr) > 0 else 0.5

        results: dict[str, ForecastOutput] = {}
        ready_aids: list[str] = []

        for aid in asset_ids:
            snap = snapshots[aid]
            fid = f"FC_{target}_{aid}_{as_of_dt.strftime('%Y%m%d')}"
            if snap.thin_evidence_reasons:
                results[aid] = self._abstained_output(
                    fid=fid,
                    asset_id=aid,
                    target=target,
                    as_of_dt=as_of_dt,
                    target_period=target_period,
                    reason="; ".join(snap.thin_evidence_reasons),
                    base_rate=base_rate,
                    n_train=len(train_ex),
                    evidence_span_ids=snap.evidence_span_ids,
                )
            elif len(train_ex) < self.min_train_rows or len(np.unique(y_tr)) < 2:
                results[aid] = self._abstained_output(
                    fid=fid,
                    asset_id=aid,
                    target=target,
                    as_of_dt=as_of_dt,
                    target_period=target_period,
                    reason=f"insufficient_historical_training_rows:{len(train_ex)}<{self.min_train_rows}",
                    base_rate=base_rate,
                    n_train=len(train_ex),
                    evidence_span_ids=snap.evidence_span_ids,
                )
            else:
                ready_aids.append(aid)

        if not ready_aids:
            return results

        (
            y_oof,
            p_base_oof,
            p_stat_oof,
            p_blend_oof,
            oof_raw_stat,
            oof_raw_blend,
            _,
        ) = self._collect_walk_forward(train_ex)

        if not y_oof:
            for aid in ready_aids:
                snap = snapshots[aid]
                fid = f"FC_{target}_{aid}_{as_of_dt.strftime('%Y%m%d')}"
                results[aid] = self._abstained_output(
                    fid=fid,
                    asset_id=aid,
                    target=target,
                    as_of_dt=as_of_dt,
                    target_period=target_period,
                    reason="insufficient_walk_forward_folds",
                    base_rate=base_rate,
                    n_train=len(train_ex),
                    evidence_span_ids=snap.evidence_span_ids,
                )
            return results

        b_base = round(brier_score(y_oof, p_base_oof), 6)
        b_stat = round(brier_score(y_oof, p_stat_oof), 6)
        b_blend = round(brier_score(y_oof, p_blend_oof), 6)
        use_blend = b_blend < b_stat

        if use_blend:
            X_tr = np.vstack([ex.snapshot.to_blended_vector() for ex in train_ex])
            X_te = np.vstack([snapshots[aid].to_blended_vector() for aid in ready_aids])
            oof_raw = np.array(oof_raw_blend, dtype=float)
            model_used: Literal["stats_only", "stats_plus_llm_blend"] = "stats_plus_llm_blend"
        else:
            X_tr = np.vstack([ex.snapshot.to_stat_vector() for ex in train_ex])
            X_te = np.vstack([snapshots[aid].to_stat_vector() for aid in ready_aids])
            oof_raw = np.array(oof_raw_stat, dtype=float)
            model_used = "stats_only"

        ens = _StatEnsemble(self.seed).fit(X_tr, y_tr)
        raw_te = ens.predict_pos_proba(X_te)
        cal_te, cal_method = _apply_calibrator(
            oof_raw,
            np.array(y_oof, dtype=int),
            raw_te,
            self.calibration,
            base_rate,
            self.shrinkage_k,
        )
        halfwidth = round(float(np.clip(np.sqrt(b_stat) * 0.5, 0.04, 0.35)), 4)

        for idx, aid in enumerate(ready_aids):
            snap = snapshots[aid]
            fid = f"FC_{target}_{aid}_{as_of_dt.strftime('%Y%m%d')}"
            results[aid] = ForecastOutput(
                forecast_id=fid,
                asset_id=aid,
                target=target,
                as_of=as_of_dt,
                target_period=target_period,
                abstained=False,
                abstain_reason=None,
                probability=round(float(cal_te[idx]), 4),
                raw_probability=round(float(raw_te[idx]), 4),
                base_rate=round(base_rate, 4),
                uncertainty_halfwidth=halfwidth,
                model_used=model_used,
                calibration_method=cal_method,
                blend_kept=use_blend,
                backtest_brier_stats=b_stat,
                backtest_brier_baseline=b_base,
                backtest_brier_blended=b_blend,
                n_train_examples=len(train_ex),
                evidence_span_ids=snap.evidence_span_ids,
            )
        return results

    def predict_asset(
        self,
        store: PointInTimeDataStore,
        asset_id: str,
        *,
        as_of: datetime | str,
        target: TargetName = "REV_YOY_GT_10",
        target_period: str = "NEXT_Q",
        llm_signal: LLMFeatureSignal | None = None,
    ) -> ForecastOutput:
        """Generate a calibrated point-in-time forecast for asset_id, abstaining if evidence is thin."""
        llm_map = {asset_id: llm_signal} if llm_signal is not None else None
        return self.predict_batch(
            store,
            [asset_id],
            as_of=as_of,
            target=target,
            target_period=target_period,
            llm_signals=llm_map,
        )[asset_id]
