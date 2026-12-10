"""Forecast Ledger with auto-resolution, Brier scoring, hit-rate by horizon, and reliability data."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.forecasting.dataset import build_walk_forward_examples
from pramaan.forecasting.features import TargetName
from pramaan.forecasting.metrics import ReliabilityBin, brier_score, reliability_diagram
from pramaan.forecasting.model import CalibratedStatForecaster, ForecastOutput


class LedgerEntry(BaseModel):
    """Single logged forecast record and optional resolution outcome."""

    model_config = ConfigDict(frozen=True)

    forecast_id: str
    asset_id: str
    target: TargetName
    target_period: str
    as_of: datetime
    resolution_due_at: datetime | None
    horizon_days: int
    abstained: bool
    abstain_reason: str | None
    probability: float | None
    base_rate: float
    model_used: str
    evidence_span_ids: list[str]
    resolved: bool
    actual_outcome: int | None
    resolved_at: datetime | None
    brier_error: float | None
    baseline_brier_error: float | None


class HorizonHitRate(BaseModel):
    """Accuracy and Brier summary bucketed by forecast horizon."""

    model_config = ConfigDict(frozen=True)

    horizon_bucket: str
    n_resolved: int
    hit_rate: float | None
    brier_model: float | None
    brier_baseline: float | None


class ScorecardSummary(BaseModel):
    """Public forecast ledger scorecard comparing Pramaan vs. naive base-rate baseline."""

    model_config = ConfigDict(frozen=True)

    total_logged: int
    n_resolved: int
    n_abstained: int
    n_pending: int
    brier_model: float | None
    brier_baseline: float | None
    overall_hit_rate: float | None
    by_horizon: list[HorizonHitRate]
    reliability_model: list[ReliabilityBin]
    reliability_baseline: list[ReliabilityBin]


class ForecastLedger:
    """SQLite-backed forecast ledger supporting logging and automated filing-based resolution."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self._conn = sqlite3.connect(
            str(db_path) if db_path is not None else ":memory:",
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS forecast_ledger (
                forecast_id TEXT PRIMARY KEY,
                asset_id TEXT NOT NULL,
                target TEXT NOT NULL,
                target_period TEXT NOT NULL,
                as_of TEXT NOT NULL,
                resolution_due_at TEXT,
                horizon_days INTEGER NOT NULL,
                abstained INTEGER NOT NULL,
                abstain_reason TEXT,
                probability REAL,
                base_rate REAL NOT NULL,
                model_used TEXT NOT NULL,
                evidence_span_ids TEXT NOT NULL,
                resolved INTEGER NOT NULL,
                actual_outcome INTEGER,
                resolved_at TEXT,
                brier_error REAL,
                baseline_brier_error REAL
            )
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def log_forecast(
        self,
        forecast: ForecastOutput,
        *,
        resolution_due_at: datetime | None = None,
        horizon_days: int = 90,
    ) -> None:
        """Persist a forecast entry before outcome resolution."""
        self._conn.execute(
            """
            INSERT OR REPLACE INTO forecast_ledger (
                forecast_id, asset_id, target, target_period, as_of, resolution_due_at,
                horizon_days, abstained, abstain_reason, probability, base_rate,
                model_used, evidence_span_ids, resolved, actual_outcome, resolved_at,
                brier_error, baseline_brier_error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, NULL, NULL)
            """,
            (
                forecast.forecast_id,
                forecast.asset_id,
                forecast.target,
                forecast.target_period,
                forecast.as_of.isoformat(),
                resolution_due_at.isoformat() if resolution_due_at else None,
                horizon_days,
                int(forecast.abstained),
                forecast.abstain_reason,
                forecast.probability,
                forecast.base_rate,
                forecast.model_used,
                json.dumps(forecast.evidence_span_ids),
            ),
        )
        self._conn.commit()

    def _row_to_entry(self, row: sqlite3.Row) -> LedgerEntry:
        return LedgerEntry(
            forecast_id=row["forecast_id"],
            asset_id=row["asset_id"],
            target=row["target"],
            target_period=row["target_period"],
            as_of=parse_ist_datetime(row["as_of"]),
            resolution_due_at=(
                parse_ist_datetime(row["resolution_due_at"]) if row["resolution_due_at"] else None
            ),
            horizon_days=int(row["horizon_days"]),
            abstained=bool(row["abstained"]),
            abstain_reason=row["abstain_reason"],
            probability=float(row["probability"]) if row["probability"] is not None else None,
            base_rate=float(row["base_rate"]),
            model_used=row["model_used"],
            evidence_span_ids=json.loads(row["evidence_span_ids"]),
            resolved=bool(row["resolved"]),
            actual_outcome=int(row["actual_outcome"]) if row["actual_outcome"] is not None else None,
            resolved_at=parse_ist_datetime(row["resolved_at"]) if row["resolved_at"] else None,
            brier_error=float(row["brier_error"]) if row["brier_error"] is not None else None,
            baseline_brier_error=(
                float(row["baseline_brier_error"])
                if row["baseline_brier_error"] is not None
                else None
            ),
        )

    def list_entries(self) -> list[LedgerEntry]:
        rows = self._conn.execute("SELECT * FROM forecast_ledger ORDER BY as_of, asset_id").fetchall()
        return [self._row_to_entry(r) for r in rows]

    def auto_resolve_from_store(
        self,
        data_store: PointInTimeDataStore,
        *,
        resolve_as_of: datetime | str,
    ) -> int:
        """Auto-resolve pending forecasts whose target_period results are filed <= resolve_as_of."""
        as_of_dt = parse_ist_datetime(resolve_as_of)
        pending = [e for e in self.list_entries() if (not e.resolved) and (not e.abstained)]
        resolved_count = 0

        for entry in pending:
            if entry.probability is None:
                continue
            fund = data_store.get_fundamentals(entry.asset_id, as_of=as_of_dt)
            by_period = {f.period: f for f in fund}
            target_rec = by_period.get(entry.target_period)
            if target_rec is None:
                continue

            fy_part, q_part = entry.target_period.split("_", maxsplit=1)
            prev_yr_period = f"FY{int(fy_part.replace('FY', '')) - 1:02d}_{q_part}"
            base_rec = by_period.get(prev_yr_period)
            if base_rec is None:
                continue

            if entry.target == "REV_YOY_GT_10" and base_rec.revenue_cr > 0:
                yoy = (target_rec.revenue_cr - base_rec.revenue_cr) / base_rec.revenue_cr
                outcome = int(yoy > 0.10)
            elif entry.target == "PAT_YOY_GT_12" and base_rec.pat_cr > 0:
                yoy = (target_rec.pat_cr - base_rec.pat_cr) / base_rec.pat_cr
                outcome = int(yoy > 0.12)
            else:
                continue

            err = round((entry.probability - outcome) ** 2, 6)
            base_err = round((entry.base_rate - outcome) ** 2, 6)
            self._conn.execute(
                """
                UPDATE forecast_ledger
                SET resolved = 1, actual_outcome = ?, resolved_at = ?,
                    brier_error = ?, baseline_brier_error = ?
                WHERE forecast_id = ?
                """,
                (outcome, target_rec.published_at.isoformat(), err, base_err, entry.forecast_id),
            )
            resolved_count += 1

        self._conn.commit()
        return resolved_count

    def populate_walk_forward_history(
        self,
        data_store: PointInTimeDataStore,
        forecaster: CalibratedStatForecaster,
        *,
        as_of: datetime | str,
        target: TargetName = "REV_YOY_GT_10",
    ) -> int:
        """Populate and auto-resolve historical walk-forward forecasts up to as_of."""
        as_of_dt = parse_ist_datetime(as_of)
        examples = build_walk_forward_examples(data_store, as_of=as_of_dt, target=target)
        by_decision: dict[datetime, list[tuple[str, str, datetime]]] = {}
        for ex in examples:
            by_decision.setdefault(ex.decision_as_of, []).append(
                (ex.asset_id, ex.target_period, ex.target_resolution_at)
            )

        logged = 0
        for dec_dt, items in sorted(by_decision.items()):
            aids = [a for a, _, _ in items]
            preds = forecaster.predict_batch(data_store, aids, as_of=dec_dt, target=target)
            for aid, t_period, res_dt in items:
                fc = preds[aid]
                horizon_d = max(1, (res_dt.date() - dec_dt.date()).days)
                self.log_forecast(
                    ForecastOutput(
                        forecast_id=f"HIST_{target}_{aid}_{t_period}",
                        asset_id=aid,
                        target=target,
                        as_of=fc.as_of,
                        target_period=t_period,
                        abstained=fc.abstained,
                        abstain_reason=fc.abstain_reason,
                        probability=fc.probability,
                        raw_probability=fc.raw_probability,
                        base_rate=fc.base_rate,
                        uncertainty_halfwidth=fc.uncertainty_halfwidth,
                        model_used=fc.model_used,
                        calibration_method=fc.calibration_method,
                        blend_kept=fc.blend_kept,
                        backtest_brier_stats=fc.backtest_brier_stats,
                        backtest_brier_baseline=fc.backtest_brier_baseline,
                        backtest_brier_blended=fc.backtest_brier_blended,
                        n_train_examples=fc.n_train_examples,
                        evidence_span_ids=fc.evidence_span_ids,
                    ),
                    resolution_due_at=res_dt,
                    horizon_days=horizon_d,
                )
                logged += 1

        self.auto_resolve_from_store(data_store, resolve_as_of=as_of_dt)
        return logged

    def get_scorecard(self) -> ScorecardSummary:
        """Compute live public scorecard across all logged and resolved forecasts."""
        entries = self.list_entries()
        resolved = [
            e
            for e in entries
            if e.resolved and (e.actual_outcome is not None) and (e.probability is not None)
        ]
        n_abstained = sum(1 for e in entries if e.abstained)
        n_pending = sum(1 for e in entries if (not e.resolved) and (not e.abstained))

        if not resolved:
            return ScorecardSummary(
                total_logged=len(entries),
                n_resolved=0,
                n_abstained=n_abstained,
                n_pending=n_pending,
                brier_model=None,
                brier_baseline=None,
                overall_hit_rate=None,
                by_horizon=[],
                reliability_model=[],
                reliability_baseline=[],
            )

        y_true = [e.actual_outcome for e in resolved if e.actual_outcome is not None]
        p_mod = [e.probability for e in resolved if e.probability is not None]
        p_base = [e.base_rate for e in resolved]
        hits = sum(1 for yt, pm in zip(y_true, p_mod, strict=True) if (pm >= 0.5) == bool(yt))

        buckets = [("<=60d", 0, 60), ("61-105d", 61, 105), (">105d", 106, 9999)]
        by_horizon: list[HorizonHitRate] = []
        for label, lo, hi in buckets:
            sub = [e for e in resolved if lo <= e.horizon_days <= hi]
            if not sub:
                continue
            sub_y = [e.actual_outcome for e in sub if e.actual_outcome is not None]
            sub_p = [e.probability for e in sub if e.probability is not None]
            sub_b = [e.base_rate for e in sub]
            sub_hits = sum(1 for yt, pm in zip(sub_y, sub_p, strict=True) if (pm >= 0.5) == bool(yt))
            by_horizon.append(
                HorizonHitRate(
                    horizon_bucket=label,
                    n_resolved=len(sub),
                    hit_rate=round(sub_hits / len(sub), 4),
                    brier_model=round(brier_score(sub_y, sub_p), 6),
                    brier_baseline=round(brier_score(sub_y, sub_b), 6),
                )
            )

        return ScorecardSummary(
            total_logged=len(entries),
            n_resolved=len(resolved),
            n_abstained=n_abstained,
            n_pending=n_pending,
            brier_model=round(brier_score(y_true, p_mod), 6),
            brier_baseline=round(brier_score(y_true, p_base), 6),
            overall_hit_rate=round(hits / len(resolved), 4),
            by_horizon=by_horizon,
            reliability_model=reliability_diagram(y_true, p_mod, n_bins=5),
            reliability_baseline=reliability_diagram(y_true, p_base, n_bins=5),
        )
