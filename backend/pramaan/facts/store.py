"""Typed, versioned, provenance-first Fact Store backed by SQLite and PointInTimeDataStore."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore, PointInTimeViolationError
from pramaan.data.schema import TrustTier

ExtractorKind = Literal["xbrl", "table_parser", "llm_reader"]

EXTRACTOR_PRIORITY: dict[ExtractorKind, int] = {
    "xbrl": 1,
    "table_parser": 2,
    "llm_reader": 3,
}


class FactRecord(BaseModel):
    """Single versioned, provenance-linked quantitative or categorical fact."""

    model_config = ConfigDict(frozen=True)

    fact_id: str
    version: int = Field(default=1, ge=1)
    company_id: str
    metric: str
    period: str
    value: float
    unit: str
    source_doc_id: str
    span_id: str
    page: int = Field(default=1, ge=1)
    bbox_cell_ref: str
    char_start: int = Field(default=0, ge=0)
    char_end: int = Field(default=0, ge=0)
    extracted_by: ExtractorKind
    confidence: float = Field(ge=0.0, le=1.0)
    trust_tier: TrustTier
    published_at: datetime
    fetched_at: datetime


class FactStore:
    """Versioned SQLite + in-memory fact store enforcing point-in-time and XBRL precedence."""

    def __init__(self, db_path: Path | str | None = None, *, cutoff: datetime) -> None:
        self.cutoff = parse_ist_datetime(cutoff)
        self._conn = sqlite3.connect(
            str(db_path) if db_path is not None else ":memory:",
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS facts (
                fact_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                company_id TEXT NOT NULL,
                metric TEXT NOT NULL,
                period TEXT NOT NULL,
                value REAL NOT NULL,
                unit TEXT NOT NULL,
                source_doc_id TEXT NOT NULL,
                span_id TEXT NOT NULL,
                page INTEGER NOT NULL,
                bbox_cell_ref TEXT NOT NULL,
                char_start INTEGER NOT NULL,
                char_end INTEGER NOT NULL,
                extracted_by TEXT NOT NULL,
                confidence REAL NOT NULL,
                trust_tier INTEGER NOT NULL,
                published_at TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                PRIMARY KEY (fact_id, version)
            )
            """
        )
        self._conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_facts_lookup ON facts (company_id, metric, period, published_at)"
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def upsert_fact(self, fact: FactRecord) -> None:
        """Insert a fact version; rejects post-cutoff facts immediately."""
        if fact.published_at > self.cutoff:
            raise PointInTimeViolationError(
                f"Cannot store post-cutoff fact {fact.fact_id} published_at={fact.published_at.isoformat()}"
            )
        self._conn.execute(
            """
            INSERT OR REPLACE INTO facts (
                fact_id, version, company_id, metric, period, value, unit,
                source_doc_id, span_id, page, bbox_cell_ref, char_start, char_end,
                extracted_by, confidence, trust_tier, published_at, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fact.fact_id,
                fact.version,
                fact.company_id,
                fact.metric,
                fact.period,
                fact.value,
                fact.unit,
                fact.source_doc_id,
                fact.span_id,
                fact.page,
                fact.bbox_cell_ref,
                fact.char_start,
                fact.char_end,
                fact.extracted_by,
                fact.confidence,
                int(fact.trust_tier),
                fact.published_at.isoformat(),
                fact.fetched_at.isoformat(),
            ),
        )
        self._conn.commit()

    def _row_to_fact(self, row: sqlite3.Row) -> FactRecord:
        return FactRecord(
            fact_id=row["fact_id"],
            version=int(row["version"]),
            company_id=row["company_id"],
            metric=row["metric"],
            period=row["period"],
            value=float(row["value"]),
            unit=row["unit"],
            source_doc_id=row["source_doc_id"],
            span_id=row["span_id"],
            page=int(row["page"]),
            bbox_cell_ref=row["bbox_cell_ref"],
            char_start=int(row["char_start"]),
            char_end=int(row["char_end"]),
            extracted_by=row["extracted_by"],
            confidence=float(row["confidence"]),
            trust_tier=TrustTier(int(row["trust_tier"])),
            published_at=parse_ist_datetime(row["published_at"]),
            fetched_at=parse_ist_datetime(row["fetched_at"]),
        )

    def _check_as_of(self, as_of: datetime | str) -> datetime:
        as_of_dt = parse_ist_datetime(as_of)
        if as_of_dt > self.cutoff:
            raise PointInTimeViolationError(
                f"FactStore query as_of={as_of_dt.isoformat()} exceeds cutoff={self.cutoff.isoformat()}"
            )
        return as_of_dt

    def get_facts(
        self,
        company_id: str,
        *,
        as_of: datetime | str,
        metric: str | None = None,
        period: str | None = None,
    ) -> list[FactRecord]:
        """Return all fact versions visible at <= as_of."""
        as_of_dt = self._check_as_of(as_of)
        clauses = ["company_id = ?"]
        params: list[object] = [company_id]
        if metric is not None:
            clauses.append("metric = ?")
            params.append(metric)
        if period is not None:
            clauses.append("period = ?")
            params.append(period)
        sql = f"SELECT * FROM facts WHERE {' AND '.join(clauses)}"
        rows = self._conn.execute(sql, params).fetchall()
        results = [
            f for f in (self._row_to_fact(r) for r in rows) if f.published_at <= as_of_dt <= self.cutoff
        ]
        results.sort(key=lambda f: (f.published_at, f.metric, f.version))
        return results

    def resolve_fact(
        self,
        company_id: str,
        metric: str,
        period: str,
        *,
        as_of: datetime | str,
    ) -> FactRecord | None:
        """Resolve canonical fact preferring Tier 1 > Tier 2 > ... and XBRL > table_parser > llm_reader."""
        candidates = self.get_facts(company_id, as_of=as_of, metric=metric, period=period)
        if not candidates:
            return None
        candidates.sort(
            key=lambda f: (
                int(f.trust_tier),
                EXTRACTOR_PRIORITY[f.extracted_by],
                -f.version,
                -f.confidence,
            )
        )
        return candidates[0]

    def get_metric_series(
        self,
        company_id: str,
        metric: str,
        *,
        as_of: datetime | str,
    ) -> list[FactRecord]:
        """Return chronologically ordered canonical facts for a metric across periods <= as_of."""
        all_facts = self.get_facts(company_id, as_of=as_of, metric=metric)
        periods = sorted({f.period for f in all_facts})
        resolved: list[FactRecord] = []
        for p in periods:
            best = self.resolve_fact(company_id, metric, p, as_of=as_of)
            if best is not None:
                resolved.append(best)
        resolved.sort(key=lambda f: f.published_at)
        return resolved

    @classmethod
    def ingest_from_datastore(
        cls,
        data_store: PointInTimeDataStore,
        *,
        as_of: datetime | str,
        db_path: Path | str | None = None,
    ) -> FactStore:
        """Populate a FactStore strictly from records visible in data_store at as_of."""
        as_of_dt = parse_ist_datetime(as_of)
        fact_store = cls(db_path=db_path, cutoff=data_store.cutoff)

        for asset in data_store.list_assets(as_of=as_of_dt):
            for rec in data_store.get_fundamentals(asset.asset_id, as_of=as_of_dt):
                rev_span = data_store.get_span(rec.span_id, as_of=as_of_dt)
                cfo_span_id = f"SPAN_{asset.asset_id}_{rec.period}_CFO"
                try:
                    cfo_span = data_store.get_span(cfo_span_id, as_of=as_of_dt)
                except KeyError:
                    cfo_span = rev_span

                rev_metrics = [
                    ("revenue_cr", rec.revenue_cr, "INR_Cr", rev_span),
                    ("ebitda_cr", rec.ebitda_cr, "INR_Cr", rev_span),
                    ("pat_cr", rec.pat_cr, "INR_Cr", rev_span),
                    ("eps_inr", rec.eps_inr, "INR", rev_span),
                    ("shares_cr", rec.shares_cr, "Cr_Shares", rev_span),
                    ("cfo_cr", rec.cfo_cr, "INR_Cr", cfo_span),
                    ("total_debt_cr", rec.total_debt_cr, "INR_Cr", cfo_span),
                    ("equity_cr", rec.equity_cr, "INR_Cr", cfo_span),
                ]
                for metric_name, val, unit, sp in rev_metrics:
                    fact_store.upsert_fact(
                        FactRecord(
                            fact_id=f"FACT_{asset.asset_id}_{rec.period}_{metric_name}",
                            version=1,
                            company_id=asset.asset_id,
                            metric=metric_name,
                            period=rec.period,
                            value=float(val),
                            unit=unit,
                            source_doc_id=sp.doc_id,
                            span_id=sp.span_id,
                            page=sp.page,
                            bbox_cell_ref=sp.cell_ref or "TABLE!A1",
                            char_start=sp.char_start,
                            char_end=sp.char_end,
                            extracted_by="xbrl",
                            confidence=1.0,
                            trust_tier=rec.trust_tier,
                            published_at=rec.published_at,
                            fetched_at=rec.published_at,
                        )
                    )

            for shp in data_store.get_shareholding(asset.asset_id, as_of=as_of_dt):
                sh_span = data_store.get_span(shp.span_id, as_of=as_of_dt)
                for m_name, val in (
                    ("promoter_pct", shp.promoter_pct),
                    ("promoter_pledged_pct", shp.promoter_pledged_pct),
                    ("fii_pct", shp.fii_pct),
                    ("dii_pct", shp.dii_pct),
                ):
                    fact_store.upsert_fact(
                        FactRecord(
                            fact_id=f"FACT_{asset.asset_id}_{shp.quarter}_{m_name}",
                            version=1,
                            company_id=asset.asset_id,
                            metric=m_name,
                            period=shp.quarter,
                            value=float(val),
                            unit="PCT",
                            source_doc_id=sh_span.doc_id,
                            span_id=sh_span.span_id,
                            page=sh_span.page,
                            bbox_cell_ref=sh_span.cell_ref or "SHP!A1",
                            char_start=sh_span.char_start,
                            char_end=sh_span.char_end,
                            extracted_by="table_parser",
                            confidence=0.98,
                            trust_tier=shp.trust_tier,
                            published_at=shp.published_at,
                            fetched_at=shp.published_at,
                        )
                    )
        return fact_store
