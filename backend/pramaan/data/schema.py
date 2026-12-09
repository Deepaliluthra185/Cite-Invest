"""Canonical Pydantic schemas for the frozen anonymised competition dataset."""

from __future__ import annotations

from datetime import date, datetime
from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pramaan.config import parse_ist_datetime


class TrustTier(IntEnum):
    """Evidence source trust tiers (1 = highest authority, 4 = untrusted)."""

    REGULATORY_FILING = 1
    COMPANY_RELEASE = 2
    REPUTED_MEDIA = 3
    SOCIAL_TIP = 4


class DatasetManifest(BaseModel):
    """Metadata and cutoff boundary for a frozen competition dataset."""

    model_config = ConfigDict(frozen=True)

    dataset_version: str
    cutoff_at: datetime
    sealed_after_at: datetime
    is_anonymised: bool = True
    currency: str = "INR"
    unit_scale: str = "Crores"
    seed: int = 42

    @field_validator("cutoff_at", "sealed_after_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class AssetProfile(BaseModel):
    """Anonymised listed equity profile."""

    model_config = ConfigDict(frozen=True)

    asset_id: str = Field(pattern=r"^ASSET_\d{2,4}$")
    display_name: str
    sector: str
    market_cap_bucket: Literal["Large", "Mid", "Small"]
    fiscal_year_end_month: int = 3
    listed_at: datetime

    @field_validator("listed_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class FundamentalRecord(BaseModel):
    """Point-in-time quarterly financial filing record (values in INR Crores except EPS)."""

    model_config = ConfigDict(frozen=True)

    record_id: str
    asset_id: str
    period: str
    period_end: date
    published_at: datetime
    revenue_cr: float
    ebitda_cr: float
    pat_cr: float
    cfo_cr: float
    total_debt_cr: float
    equity_cr: float
    eps_inr: float
    shares_cr: float
    source_doc_id: str
    span_id: str
    trust_tier: TrustTier = TrustTier.REGULATORY_FILING

    @field_validator("published_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class PriceBar(BaseModel):
    """Daily equity price and benchmark index observation."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    trade_date: date
    published_at: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int
    benchmark_close: float

    @field_validator("published_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class ShareholdingRecord(BaseModel):
    """Quarterly shareholding pattern and promoter pledge disclosure."""

    model_config = ConfigDict(frozen=True)

    record_id: str
    asset_id: str
    quarter: str
    published_at: datetime
    promoter_pct: float
    promoter_pledged_pct: float
    fii_pct: float
    dii_pct: float
    public_pct: float
    source_doc_id: str
    span_id: str
    trust_tier: TrustTier = TrustTier.REGULATORY_FILING

    @field_validator("published_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class DocumentRecord(BaseModel):
    """Source filing, concall, regulatory notice, or media document."""

    model_config = ConfigDict(frozen=True)

    doc_id: str
    asset_id: str | None
    doc_type: Literal["filing_xbrl", "filing_pdf", "concall", "regulatory_notice", "media", "tip"]
    title: str
    published_at: datetime
    trust_tier: TrustTier
    pdf_rel_path: str | None = None
    raw_text: str

    @field_validator("published_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class TextSpan(BaseModel):
    """Addressable exact character/cell span inside a source document."""

    model_config = ConfigDict(frozen=True)

    span_id: str
    doc_id: str
    asset_id: str | None
    page: int = Field(ge=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    cell_ref: str | None = None
    text: str
    published_at: datetime
    trust_tier: TrustTier

    @field_validator("published_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)


class MarketEvent(BaseModel):
    """Structured governance, regulatory, earnings, or macro shock event."""

    model_config = ConfigDict(frozen=True)

    event_id: str
    asset_id: str | None
    sector: str | None
    event_type: Literal[
        "earnings_release",
        "auditor_resignation",
        "promoter_pledge_spike",
        "related_party_flag",
        "regulatory_action",
        "macro_shock",
        "supply_shock",
        "guidance_revision",
    ]
    severity: Literal["low", "medium", "high", "critical"]
    headline: str
    published_at: datetime
    source_doc_id: str
    span_id: str
    trust_tier: TrustTier

    @field_validator("published_at", mode="before")
    @classmethod
    def _norm_dt(cls, v: str | datetime) -> datetime:
        return parse_ist_datetime(v)
