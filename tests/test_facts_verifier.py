"""Unit tests for Phase 3 Fact Store, financial calculator, and 3-gate ClaimVerifier."""

from __future__ import annotations

from datetime import datetime

import pytest

from pramaan.config import IST, ROOT_DIR
from pramaan.data.loader import PointInTimeDataStore, PointInTimeViolationError
from pramaan.data.schema import TrustTier
from pramaan.facts.calculator import (
    compute_margin_pct,
    compute_pe_ratio,
    compute_ratio,
    compute_yoy_growth_pct,
)
from pramaan.facts.store import FactRecord, FactStore
from pramaan.verifier.verifier import (
    ClaimInput,
    ClaimVerifier,
    VerificationStatus,
    verify_report_sentences,
)

DATASET_DIR = ROOT_DIR / "data" / "competition_dataset"
CUTOFF = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)


@pytest.fixture(scope="module")
def stores() -> tuple[PointInTimeDataStore, FactStore]:
    data_store = PointInTimeDataStore(DATASET_DIR)
    fact_store = FactStore.ingest_from_datastore(data_store, as_of=CUTOFF)
    return data_store, fact_store


def test_fact_store_respects_point_in_time_and_precedence(
    stores: tuple[PointInTimeDataStore, FactStore],
) -> None:
    data_store, fact_store = stores
    assert fact_store.resolve_fact("ASSET_01", "revenue_cr", "FY27_Q1", as_of=CUTOFF) is None
    with pytest.raises(PointInTimeViolationError):
        fact_store.get_facts("ASSET_01", as_of=datetime(2026, 7, 1, 0, 0, tzinfo=IST))

    # Separate in-memory store to verify XBRL > table_parser > llm_reader and Tier 1 > Tier 4 precedence.
    local = FactStore(cutoff=CUTOFF)
    base_dt = datetime(2026, 5, 8, 17, 30, tzinfo=IST)
    local.upsert_fact(
        FactRecord(
            fact_id="F_TEST",
            version=1,
            company_id="ASSET_01",
            metric="revenue_cr",
            period="FY26_Q4",
            value=99999.0,
            unit="INR_Cr",
            source_doc_id="DOC_TIP",
            span_id="SPAN_TIP",
            page=1,
            bbox_cell_ref="TIP!A1",
            extracted_by="llm_reader",
            confidence=0.9,
            trust_tier=TrustTier.SOCIAL_TIP,
            published_at=base_dt,
            fetched_at=base_dt,
        )
    )
    local.upsert_fact(
        FactRecord(
            fact_id="F_TEST_PDF",
            version=1,
            company_id="ASSET_01",
            metric="revenue_cr",
            period="FY26_Q4",
            value=51000.0,
            unit="INR_Cr",
            source_doc_id="DOC_PDF",
            span_id="SPAN_PDF",
            page=1,
            bbox_cell_ref="PDF!B2",
            extracted_by="table_parser",
            confidence=0.95,
            trust_tier=TrustTier.REGULATORY_FILING,
            published_at=base_dt,
            fetched_at=base_dt,
        )
    )
    local.upsert_fact(
        FactRecord(
            fact_id="F_TEST_XBRL",
            version=1,
            company_id="ASSET_01",
            metric="revenue_cr",
            period="FY26_Q4",
            value=51234.5,
            unit="INR_Cr",
            source_doc_id="DOC_XBRL",
            span_id="SPAN_XBRL",
            page=1,
            bbox_cell_ref="XBRL!B2",
            extracted_by="xbrl",
            confidence=1.0,
            trust_tier=TrustTier.REGULATORY_FILING,
            published_at=base_dt,
            fetched_at=base_dt,
        )
    )
    best = local.resolve_fact("ASSET_01", "revenue_cr", "FY26_Q4", as_of=CUTOFF)
    assert best is not None
    assert best.extracted_by == "xbrl"
    assert best.value == 51234.5
    local.close()


def test_deterministic_calculator_tracks_provenance(
    stores: tuple[PointInTimeDataStore, FactStore],
) -> None:
    data_store, fact_store = stores
    yoy = compute_yoy_growth_pct(fact_store, "ASSET_02", "revenue_cr", "FY26_Q4", as_of=CUTOFF)
    margin = compute_margin_pct(fact_store, "ASSET_02", "ebitda_cr", "FY26_Q4", as_of=CUTOFF)
    cfo_pat = compute_ratio(
        fact_store, "ASSET_09", "cfo_cr", "pat_cr", "cfo_pat_ratio", "FY26_Q4", as_of=CUTOFF
    )
    pe = compute_pe_ratio(fact_store, data_store, "ASSET_02", as_of=CUTOFF)

    assert len(yoy.input_fact_ids) == 2
    assert len(yoy.input_span_ids) == 2
    assert margin.value > 15.0
    assert cfo_pat.value < 0.50  # Intentional CFO/PAT divergence in ASSET_09
    assert pe.value > 0.0
    assert len(pe.input_fact_ids) == 4


def test_verifier_supported_contradicted_and_unverifiable(
    stores: tuple[PointInTimeDataStore, FactStore],
) -> None:
    data_store, fact_store = stores
    verifier = ClaimVerifier(data_store, fact_store)

    rev_fact = fact_store.resolve_fact("ASSET_01", "revenue_cr", "FY26_Q4", as_of=CUTOFF)
    assert rev_fact is not None
    yoy = compute_yoy_growth_pct(fact_store, "ASSET_01", "revenue_cr", "FY26_Q4", as_of=CUTOFF)

    # 1. Supported direct filing claim
    c_ok = ClaimInput(
        claim_id="C1",
        asset_id="ASSET_01",
        text=f"ASSET_01 FY26_Q4 revenue from operations was INR {rev_fact.value:.2f} Cr.",
        cited_span_ids=[rev_fact.span_id],
        metric="revenue_cr",
        period="FY26_Q4",
        calculation_kind="direct",
        claimed_value=rev_fact.value,
    )
    res_ok = verifier.verify(c_ok, as_of=CUTOFF)
    assert res_ok.status is VerificationStatus.SUPPORTED
    assert res_ok.status_mark == "■"
    assert res_ok.numeric_match is True

    # 2. Supported recomputed YoY growth claim
    c_yoy = ClaimInput(
        claim_id="C2",
        asset_id="ASSET_01",
        text=f"ASSET_01 FY26_Q4 revenue grew {yoy.value:.2f}% YoY.",
        cited_span_ids=yoy.input_span_ids,
        metric="revenue_cr",
        period="FY26_Q4",
        calculation_kind="yoy_growth_pct",
        claimed_value=yoy.value,
        polarity="positive",
    )
    res_yoy = verifier.verify(c_yoy, as_of=CUTOFF)
    assert res_yoy.status is VerificationStatus.SUPPORTED

    # 3. Contradicted: wrong numeric YoY growth claim
    c_bad_num = ClaimInput(
        claim_id="C3",
        asset_id="ASSET_01",
        text="ASSET_01 FY26_Q4 revenue grew 85.0% YoY.",
        cited_span_ids=yoy.input_span_ids,
        metric="revenue_cr",
        period="FY26_Q4",
        calculation_kind="yoy_growth_pct",
        claimed_value=85.0,
    )
    res_bad = verifier.verify(c_bad_num, as_of=CUTOFF)
    assert res_bad.status is VerificationStatus.CONTRADICTED
    assert res_bad.status_mark == "✕"
    assert res_bad.numeric_match is False

    # 4. Contradicted: false zero-pledge assertion on ASSET_09
    shp_span = "SPAN_ASSET_09_FY26_Q4_SHP"
    c_pledge = ClaimInput(
        claim_id="C4",
        asset_id="ASSET_09",
        text="ASSET_09 has zero pledged promoter shares in FY26_Q4.",
        cited_span_ids=[shp_span],
        period="FY26_Q4",
    )
    res_pledge = verifier.verify(c_pledge, as_of=CUTOFF)
    assert res_pledge.status is VerificationStatus.CONTRADICTED

    # 5. Unverifiable: fabricated / ungrounded claim with no span
    c_unv = ClaimInput(
        claim_id="C5",
        asset_id="ASSET_01",
        text="ASSET_01 management plans a new greenfield refinery next year.",
        cited_span_ids=[],
    )
    res_unv = verifier.verify(c_unv, as_of=CUTOFF)
    assert res_unv.status is VerificationStatus.UNVERIFIABLE
    assert res_unv.status_mark == "□"

    # 6. Unverifiable: post-cutoff span cited
    c_future = ClaimInput(
        claim_id="C6",
        asset_id="ASSET_01",
        text="ASSET_01 FY27_Q1 revenue fell.",
        cited_span_ids=["SPAN_ASSET_01_FY27_Q1_REV"],
    )
    res_future = verifier.verify(c_future, as_of=CUTOFF)
    assert res_future.status is VerificationStatus.UNVERIFIABLE
    assert "invalid_or_future_span" in res_future.reason


def test_verify_report_sentences_flags_or_removes_unsupported(
    stores: tuple[PointInTimeDataStore, FactStore],
) -> None:
    data_store, fact_store = stores
    verifier = ClaimVerifier(data_store, fact_store)
    rev_fact = fact_store.resolve_fact("ASSET_02", "revenue_cr", "FY26_Q4", as_of=CUTOFF)
    assert rev_fact is not None

    claims = [
        ClaimInput(
            claim_id="S1",
            asset_id="ASSET_02",
            text=f"ASSET_02 FY26_Q4 revenue from operations was INR {rev_fact.value:.2f} Cr.",
            cited_span_ids=[rev_fact.span_id],
            metric="revenue_cr",
            period="FY26_Q4",
            claimed_value=rev_fact.value,
        ),
        ClaimInput(
            claim_id="S2",
            asset_id="ASSET_02",
            text="ASSET_02 is rumored to win a mega contract next month.",
            cited_span_ids=[],
        ),
    ]

    flagged = verify_report_sentences(verifier, claims, as_of=CUTOFF, remove_unsupported=False)
    assert flagged[0].flagged_unsupported is False
    assert flagged[0].kept_text is not None and flagged[0].kept_text.endswith("■")
    assert flagged[1].flagged_unsupported is True
    assert flagged[1].kept_text is not None and flagged[1].kept_text.startswith("[Unsupported □]")

    removed = verify_report_sentences(verifier, claims, as_of=CUTOFF, remove_unsupported=True)
    assert removed[1].kept_text is None
