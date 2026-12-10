"""Strict point-in-time dataset loader for Pramaan."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from pramaan.config import parse_ist_datetime
from pramaan.data.schema import (
    AssetProfile,
    DatasetManifest,
    DocumentRecord,
    FundamentalRecord,
    MarketEvent,
    PriceBar,
    ShareholdingRecord,
    TextSpan,
)
from pramaan.security.leak_guard import assert_text_is_anonymised

T = TypeVar("T", bound=BaseModel)


class PointInTimeViolationError(RuntimeError):
    """Raised whenever a query or access attempts to read past as_of or cutoff."""


class DatasetSchemaError(ValueError):
    """Raised when dataset files fail schema or integrity validation."""


class PointInTimeDataStore:
    """Read-only competition dataset store enforcing strict point-in-time and anonymisation guards."""

    REQUIRED_FILES = (
        "manifest.json",
        "assets.jsonl",
        "fundamentals.jsonl",
        "prices.jsonl",
        "shareholding.jsonl",
        "documents.jsonl",
        "spans.jsonl",
        "events.jsonl",
    )

    def __init__(
        self,
        data_dir: Path | str,
        *,
        cutoff_override: datetime | str | None = None,
        enforce_anonymised: bool = True,
    ) -> None:
        self.data_dir = Path(data_dir)
        if not self.data_dir.exists():
            raise DatasetSchemaError(f"Dataset directory does not exist: {self.data_dir}")

        for rel in self.REQUIRED_FILES:
            if not (self.data_dir / rel).exists():
                raise DatasetSchemaError(f"Missing required dataset file: {self.data_dir / rel}")

        try:
            manifest_raw = json.loads((self.data_dir / "manifest.json").read_text(encoding="utf-8"))
            self.manifest = DatasetManifest.model_validate(manifest_raw)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise DatasetSchemaError(f"Invalid manifest.json: {exc}") from exc

        self.cutoff: datetime = (
            parse_ist_datetime(cutoff_override)
            if cutoff_override is not None
            else self.manifest.cutoff_at
        )
        self.enforce_anonymised = enforce_anonymised

        self._assets: list[AssetProfile] = self._load_jsonl("assets.jsonl", AssetProfile)
        self._fundamentals: list[FundamentalRecord] = self._load_jsonl(
            "fundamentals.jsonl", FundamentalRecord
        )
        self._prices: list[PriceBar] = self._load_jsonl("prices.jsonl", PriceBar)
        self._shareholding: list[ShareholdingRecord] = self._load_jsonl(
            "shareholding.jsonl", ShareholdingRecord
        )
        self._documents: list[DocumentRecord] = self._load_jsonl("documents.jsonl", DocumentRecord)
        self._spans: list[TextSpan] = self._load_jsonl("spans.jsonl", TextSpan)
        self._events: list[MarketEvent] = self._load_jsonl("events.jsonl", MarketEvent)

        self._assets_by_id = {a.asset_id: a for a in self._assets}
        self._docs_by_id = {d.doc_id: d for d in self._documents}
        self._spans_by_id = {s.span_id: s for s in self._spans}
        self._fundamentals_by_id = {f.record_id: f for f in self._fundamentals}
        self._events_by_id = {e.event_id: e for e in self._events}

        if self.enforce_anonymised and self.manifest.is_anonymised:
            self._validate_dataset_anonymisation()

        self.dataset_sha256 = self._compute_dataset_hash()

    def _load_jsonl(self, filename: str, model_cls: type[T]) -> list[T]:
        path = self.data_dir / filename
        items: list[T] = []
        for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                items.append(model_cls.model_validate_json(stripped))
            except ValidationError as exc:
                raise DatasetSchemaError(f"Schema error in {filename}:{idx}: {exc}") from exc
        return items

    def _validate_dataset_anonymisation(self) -> None:
        for asset in self._assets:
            assert_text_is_anonymised(asset.display_name, context=f"asset:{asset.asset_id}")
        for doc in self._documents:
            assert_text_is_anonymised(doc.title, context=f"doc_title:{doc.doc_id}")
            assert_text_is_anonymised(doc.raw_text, context=f"doc_text:{doc.doc_id}")

    def _compute_dataset_hash(self) -> str:
        hasher = hashlib.sha256()
        for rel in sorted(self.REQUIRED_FILES):
            hasher.update(rel.encode("utf-8"))
            hasher.update((self.data_dir / rel).read_bytes())
        return hasher.hexdigest()

    def _check_as_of(self, as_of: datetime | str) -> datetime:
        as_of_dt = parse_ist_datetime(as_of)
        if as_of_dt > self.cutoff:
            raise PointInTimeViolationError(
                f"Point-in-time violation: requested as_of={as_of_dt.isoformat()} "
                f"exceeds cutoff={self.cutoff.isoformat()}"
            )
        return as_of_dt

    def _guard_record_dt(self, published_at: datetime, as_of_dt: datetime, label: str) -> None:
        if published_at > self.cutoff:
            raise PointInTimeViolationError(
                f"Point-in-time violation: {label} published_at={published_at.isoformat()} "
                f"is after sealed cutoff={self.cutoff.isoformat()}"
            )
        if published_at > as_of_dt:
            raise PointInTimeViolationError(
                f"Point-in-time violation: {label} published_at={published_at.isoformat()} "
                f"is after requested as_of={as_of_dt.isoformat()}"
            )

    def _filter_visible(self, records: list[T], as_of_dt: datetime, dt_attr: str = "published_at") -> list[T]:
        visible: list[T] = []
        for rec in records:
            rec_dt = getattr(rec, dt_attr)
            if rec_dt <= as_of_dt and rec_dt <= self.cutoff:
                visible.append(rec)
        # Defensive invariant check to guarantee zero lookahead leakage.
        for rec in visible:
            self._guard_record_dt(getattr(rec, dt_attr), as_of_dt, label=type(rec).__name__)
        return visible

    def list_assets(self, *, as_of: datetime | str) -> list[AssetProfile]:
        as_of_dt = self._check_as_of(as_of)
        return sorted(
            self._filter_visible(self._assets, as_of_dt, dt_attr="listed_at"),
            key=lambda a: a.asset_id,
        )

    def get_asset(self, asset_id: str, *, as_of: datetime | str) -> AssetProfile:
        as_of_dt = self._check_as_of(as_of)
        asset = self._assets_by_id[asset_id]
        self._guard_record_dt(asset.listed_at, as_of_dt, label=f"asset:{asset_id}")
        return asset

    def get_fundamentals(
        self,
        asset_id: str,
        *,
        as_of: datetime | str,
        raise_if_any_future_in_slice: bool = False,
    ) -> list[FundamentalRecord]:
        as_of_dt = self._check_as_of(as_of)
        subset = [r for r in self._fundamentals if r.asset_id == asset_id]
        if raise_if_any_future_in_slice:
            for r in subset:
                self._guard_record_dt(r.published_at, as_of_dt, label=f"fundamental:{r.record_id}")
        return sorted(self._filter_visible(subset, as_of_dt), key=lambda r: r.published_at)

    def get_fundamental_record(self, record_id: str, *, as_of: datetime | str) -> FundamentalRecord:
        as_of_dt = self._check_as_of(as_of)
        rec = self._fundamentals_by_id[record_id]
        self._guard_record_dt(rec.published_at, as_of_dt, label=f"fundamental:{record_id}")
        return rec

    def get_prices(self, asset_id: str, *, as_of: datetime | str) -> list[PriceBar]:
        as_of_dt = self._check_as_of(as_of)
        subset = [p for p in self._prices if p.asset_id == asset_id]
        return sorted(self._filter_visible(subset, as_of_dt), key=lambda p: p.trade_date)

    def get_shareholding(self, asset_id: str, *, as_of: datetime | str) -> list[ShareholdingRecord]:
        as_of_dt = self._check_as_of(as_of)
        subset = [s for s in self._shareholding if s.asset_id == asset_id]
        return sorted(self._filter_visible(subset, as_of_dt), key=lambda s: s.published_at)

    def get_documents(
        self, *, as_of: datetime | str, asset_id: str | None = None
    ) -> list[DocumentRecord]:
        as_of_dt = self._check_as_of(as_of)
        subset = (
            [d for d in self._documents if d.asset_id == asset_id]
            if asset_id is not None
            else list(self._documents)
        )
        return sorted(self._filter_visible(subset, as_of_dt), key=lambda d: d.published_at)

    def get_document(self, doc_id: str, *, as_of: datetime | str) -> DocumentRecord:
        as_of_dt = self._check_as_of(as_of)
        doc = self._docs_by_id[doc_id]
        self._guard_record_dt(doc.published_at, as_of_dt, label=f"document:{doc_id}")
        return doc

    def get_spans(
        self,
        *,
        as_of: datetime | str,
        asset_id: str | None = None,
        doc_id: str | None = None,
    ) -> list[TextSpan]:
        as_of_dt = self._check_as_of(as_of)
        subset = self._spans
        if asset_id is not None:
            subset = [s for s in subset if s.asset_id == asset_id]
        if doc_id is not None:
            subset = [s for s in subset if s.doc_id == doc_id]
        return sorted(self._filter_visible(subset, as_of_dt), key=lambda s: (s.published_at, s.span_id))

    def get_span(self, span_id: str, *, as_of: datetime | str) -> TextSpan:
        as_of_dt = self._check_as_of(as_of)
        span = self._spans_by_id[span_id]
        self._guard_record_dt(span.published_at, as_of_dt, label=f"span:{span_id}")
        return span

    def get_events(
        self,
        *,
        as_of: datetime | str,
        asset_id: str | None = None,
    ) -> list[MarketEvent]:
        as_of_dt = self._check_as_of(as_of)
        subset = (
            [e for e in self._events if e.asset_id == asset_id or e.asset_id is None]
            if asset_id is not None
            else list(self._events)
        )
        return sorted(self._filter_visible(subset, as_of_dt), key=lambda e: e.published_at)

    def get_event(self, event_id: str, *, as_of: datetime | str) -> MarketEvent:
        as_of_dt = self._check_as_of(as_of)
        event = self._events_by_id[event_id]
        self._guard_record_dt(event.published_at, as_of_dt, label=f"event:{event_id}")
        return event


# ---------------------------------------------------------------------------
# Live Market Quote Adapter (strictly isolated from historical PointInTimeDataStore)
# ---------------------------------------------------------------------------

class LiveQuoteResult(BaseModel):
    """Single live NSE/BSE market quote from yfinance. Strictly isolated from backtest store."""

    ticker: str
    display_name: str | None
    last_price: float | None
    currency: str
    source: str
    fetched_at: str
    offline_fallback: bool
    error: str | None


class LiveMarketQuoteAdapter:
    """Isolated live NSE quote adapter using yfinance. Never contaminates PointInTimeDataStore."""

    SOURCE_LABEL = "Yahoo Finance / NSE (.NS)"

    def fetch(self, ticker: str) -> LiveQuoteResult:
        """Fetch a live quote for `ticker` (e.g. 'RELIANCE.NS'). Graceful offline fallback."""
        import datetime as _dt
        fetched_at = _dt.datetime.now(tz=_dt.timezone.utc).isoformat()
        # Normalise: append .NS if no exchange suffix given
        if "." not in ticker:
            ticker = f"{ticker}.NS"
        try:
            import yfinance as yf  # Optional dependency; graceful fallback if absent
            info = yf.Ticker(ticker).fast_info
            # fast_info keys: last_price, currency, exchange, long_name, etc.
            last_price = getattr(info, "last_price", None)
            currency = getattr(info, "currency", "INR") or "INR"
            display_name = getattr(info, "long_name", None) or ticker
            if last_price is None:
                return LiveQuoteResult(
                    ticker=ticker,
                    display_name=display_name,
                    last_price=None,
                    currency=currency,
                    source=self.SOURCE_LABEL,
                    fetched_at=fetched_at,
                    offline_fallback=True,
                    error="yfinance returned no price (market closed or ticker invalid)",
                )
            return LiveQuoteResult(
                ticker=ticker,
                display_name=display_name,
                last_price=float(last_price),
                currency=currency,
                source=self.SOURCE_LABEL,
                fetched_at=fetched_at,
                offline_fallback=False,
                error=None,
            )
        except ImportError:
            return LiveQuoteResult(
                ticker=ticker,
                display_name=None,
                last_price=None,
                currency="INR",
                source=self.SOURCE_LABEL,
                fetched_at=fetched_at,
                offline_fallback=True,
                error="yfinance not installed; install with: pip install yfinance",
            )
        except Exception as exc:  # Network / rate-limit / API errors
            return LiveQuoteResult(
                ticker=ticker,
                display_name=None,
                last_price=None,
                currency="INR",
                source=self.SOURCE_LABEL,
                fetched_at=fetched_at,
                offline_fallback=True,
                error=f"yfinance error: {exc!s}",
            )
