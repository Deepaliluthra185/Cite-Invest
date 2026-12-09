"""Point-in-time and anonymisation leak tests (must pass in CI)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from pramaan.config import IST, ROOT_DIR
from pramaan.data.loader import PointInTimeDataStore, PointInTimeViolationError
from pramaan.security.leak_guard import (
    OutsideKnowledgeGuard,
    OutsideKnowledgeViolationError,
    find_real_entity_leaks,
)

DATASET_DIR = ROOT_DIR / "data" / "competition_dataset"
CUTOFF = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)


@pytest.fixture(scope="module")
def store() -> PointInTimeDataStore:
    return PointInTimeDataStore(DATASET_DIR)


def test_raw_fixture_contains_sealed_post_cutoff_records() -> None:
    """Sanity check: the dataset actually includes sealed post-cutoff records to guard against."""
    fund_lines = (DATASET_DIR / "fundamentals.jsonl").read_text(encoding="utf-8").splitlines()
    periods = {json.loads(line)["period"] for line in fund_lines if line.strip()}
    assert "FY27_Q1" in periods

    event_lines = (DATASET_DIR / "events.jsonl").read_text(encoding="utf-8").splitlines()
    event_ids = {json.loads(line)["event_id"] for line in event_lines if line.strip()}
    assert "EVT_SHOCK_01" in event_ids


def test_query_after_cutoff_raises_everywhere(store: PointInTimeDataStore) -> None:
    """Every store query must raise PointInTimeViolationError if as_of > cutoff."""
    post_cutoff = datetime(2026, 7, 1, 0, 0, 0, tzinfo=IST)

    with pytest.raises(PointInTimeViolationError):
        store.list_assets(as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_asset("ASSET_01", as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_fundamentals("ASSET_01", as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_prices("ASSET_01", as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_shareholding("ASSET_01", as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_documents(as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_spans(as_of=post_cutoff)
    with pytest.raises(PointInTimeViolationError):
        store.get_events(as_of=post_cutoff)


def test_direct_post_cutoff_record_lookup_raises(store: PointInTimeDataStore) -> None:
    """Direct ID lookups for sealed post-cutoff records must raise even when as_of == cutoff."""
    with pytest.raises(PointInTimeViolationError):
        store.get_fundamental_record("FUND_ASSET_01_FY27_Q1", as_of=CUTOFF)
    with pytest.raises(PointInTimeViolationError):
        store.get_document("DOC_EVT_SHOCK_01", as_of=CUTOFF)
    with pytest.raises(PointInTimeViolationError):
        store.get_span("SPAN_EVT_SHOCK_01", as_of=CUTOFF)
    with pytest.raises(PointInTimeViolationError):
        store.get_event("EVT_SHOCK_01", as_of=CUTOFF)


def test_period_end_vs_published_at_lookahead_blocked(store: PointInTimeDataStore) -> None:
    """FY26_Q4 ended 2026-03-31 but was published in May 2026; querying on 2026-03-31 must block it."""
    march_end = datetime(2026, 3, 31, 23, 59, 59, tzinfo=IST)
    with pytest.raises(PointInTimeViolationError):
        store.get_fundamental_record("FUND_ASSET_01_FY26_Q4", as_of=march_end)

    visible_periods = {r.period for r in store.get_fundamentals("ASSET_01", as_of=march_end)}
    assert "FY26_Q4" not in visible_periods
    assert "FY26_Q3" in visible_periods


def test_strict_slice_raises_when_post_cutoff_exists(store: PointInTimeDataStore) -> None:
    """Strict slice mode must raise on any record dated after the cutoff."""
    with pytest.raises(PointInTimeViolationError):
        store.get_fundamentals("ASSET_01", as_of=CUTOFF, raise_if_any_future_in_slice=True)


@pytest.mark.parametrize(
    "as_of",
    [
        datetime(2024, 6, 30, 18, 0, tzinfo=IST),
        datetime(2025, 6, 30, 18, 0, tzinfo=IST),
        datetime(2026, 1, 31, 18, 0, tzinfo=IST),
        CUTOFF,
    ],
)
def test_collection_queries_never_leak_future_records(
    store: PointInTimeDataStore, as_of: datetime
) -> None:
    """All collection endpoints must return strictly <= as_of records across time slices."""
    assets = store.list_assets(as_of=as_of)
    assert len(assets) == 10

    for asset in assets:
        for f in store.get_fundamentals(asset.asset_id, as_of=as_of):
            assert f.published_at <= as_of
            assert f.published_at <= store.cutoff
        for p in store.get_prices(asset.asset_id, as_of=as_of):
            assert p.published_at <= as_of
            assert p.trade_date <= as_of.date()
        for s in store.get_shareholding(asset.asset_id, as_of=as_of):
            assert s.published_at <= as_of

    for doc in store.get_documents(as_of=as_of):
        assert doc.published_at <= as_of
    for span in store.get_spans(as_of=as_of):
        assert span.published_at <= as_of
    for evt in store.get_events(as_of=as_of):
        assert evt.published_at <= as_of


def test_dataset_is_strictly_anonymised(store: PointInTimeDataStore) -> None:
    """No real-world Indian company names, tickers, or ISINs may appear anywhere in dataset."""
    for asset in store.list_assets(as_of=CUTOFF):
        assert find_real_entity_leaks(asset.display_name) == []
    for doc in store.get_documents(as_of=CUTOFF):
        assert find_real_entity_leaks(doc.title) == []
        assert find_real_entity_leaks(doc.raw_text) == []


def test_contaminated_dataset_rejected_on_load(tmp_path: Path) -> None:
    """Loader must reject an anonymised dataset containing real-world company identifiers."""
    copy_dir = tmp_path / "contaminated"
    shutil.copytree(DATASET_DIR, copy_dir)
    assets_path = copy_dir / "assets.jsonl"
    content = assets_path.read_text(encoding="utf-8")
    assets_path.write_text(
        content.replace("Alpha Energy & Refining Ltd", "Reliance Industries Ltd"),
        encoding="utf-8",
    )
    with pytest.raises(OutsideKnowledgeViolationError):
        PointInTimeDataStore(copy_dir)


def test_outside_knowledge_guard_blocks_identity_uncited_and_future_leaks(
    store: PointInTimeDataStore,
) -> None:
    """Agent outputs using outside company names, missing citations, fake spans, or future spans fail."""
    guard = OutsideKnowledgeGuard(store)

    # 1. Real-world company identity leak
    with pytest.raises(OutsideKnowledgeViolationError, match="Infosys"):
        guard.validate_output(
            "ASSET_02 behaves like Infosys with strong margins [SPAN_ASSET_02_FY26_Q4_REV].",
            as_of=CUTOFF,
        )

    # 2. ISIN leak
    with pytest.raises(OutsideKnowledgeViolationError, match="INE002A01018"):
        guard.validate_output(
            "ISIN INE002A01018 reported revenue growth [SPAN_ASSET_01_FY26_Q4_REV].",
            as_of=CUTOFF,
        )

    # 3. Missing span citation
    with pytest.raises(OutsideKnowledgeViolationError, match="without any"):
        guard.validate_output(
            "ASSET_01 grew revenue by 12% in Q4.",
            as_of=CUTOFF,
        )

    # 4. Fabricated span ID
    with pytest.raises(OutsideKnowledgeViolationError, match="does not exist"):
        guard.validate_output(
            "ASSET_01 grew revenue [SPAN_FABRICATED_999].",
            as_of=CUTOFF,
        )

    # 5. Post-cutoff span cited as evidence
    with pytest.raises(PointInTimeViolationError):
        guard.validate_output(
            "ASSET_01 Q1 FY27 revenue dropped [SPAN_ASSET_01_FY27_Q1_REV].",
            as_of=CUTOFF,
        )

    # 6. Future calendar date reference
    with pytest.raises(OutsideKnowledgeViolationError, match="Future date"):
        guard.validate_output(
            "On 2026-07-15 ASSET_01 faced a shock [SPAN_ASSET_01_FY26_Q4_REV].",
            as_of=CUTOFF,
        )

    # 7. Valid anonymised output passes cleanly
    cited = guard.validate_output(
        "ASSET_01 Q4 revenue was INR 58200.00 Cr per filing [SPAN_ASSET_01_FY26_Q4_REV].",
        as_of=CUTOFF,
    )
    assert cited == ["SPAN_ASSET_01_FY26_Q4_REV"]
