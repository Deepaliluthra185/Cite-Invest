"""Deterministic generator for the frozen anonymised Indian competition dataset."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

import fitz
import numpy as np

from pramaan.config import IST
from pramaan.data.schema import (
    AssetProfile,
    DatasetManifest,
    DocumentRecord,
    FundamentalRecord,
    MarketEvent,
    PriceBar,
    ShareholdingRecord,
    TextSpan,
    TrustTier,
)

CUTOFF_AT = datetime(2026, 6, 30, 23, 59, 59, tzinfo=IST)
SEALED_AFTER_AT = datetime(2026, 8, 31, 23, 59, 59, tzinfo=IST)

ASSET_SPECS = [
    ("ASSET_01", "Alpha Energy & Refining Ltd", "Energy & Refining", "Large", 42000.0, 0.14, 0.031, 0.0),
    ("ASSET_02", "Beta Digital Systems Ltd", "IT Services", "Large", 16500.0, 0.24, 0.022, 0.0),
    ("ASSET_03", "Gamma Metro Bank Ltd", "Private Banking", "Large", 21000.0, 0.28, 0.028, 0.0),
    ("ASSET_04", "Delta Cloud Consulting Ltd", "IT Services", "Large", 10200.0, 0.21, 0.024, 0.0),
    ("ASSET_05", "Epsilon Consumer Staples Ltd", "Consumer Staples", "Large", 4800.0, 0.31, 0.019, 0.0),
    ("ASSET_06", "Zeta Heavy Infra Ltd", "Engineering & Infra", "Large", 13400.0, 0.12, 0.015, 4.5),
    ("ASSET_07", "Eta Wireless Networks Ltd", "Telecom", "Large", 9800.0, 0.42, 0.036, 1.2),
    ("ASSET_08", "Theta National Bank Ltd", "Public Banking", "Large", 25600.0, 0.22, 0.025, 0.0),
    ("ASSET_09", "Iota Specialty Coatings Ltd", "Specialty Coatings", "Mid", 2300.0, 0.16, 0.011, 24.0),
    ("ASSET_10", "Kappa Mobility Motors Ltd", "Automobiles", "Large", 19500.0, 0.13, 0.029, 3.0),
]

QUARTERS = [
    ("FY24_Q1", date(2023, 6, 30), date(2023, 7, 25)),
    ("FY24_Q2", date(2023, 9, 30), date(2023, 10, 26)),
    ("FY24_Q3", date(2023, 12, 31), date(2024, 1, 24)),
    ("FY24_Q4", date(2024, 3, 31), date(2024, 5, 10)),
    ("FY25_Q1", date(2024, 6, 30), date(2024, 7, 25)),
    ("FY25_Q2", date(2024, 9, 30), date(2024, 10, 25)),
    ("FY25_Q3", date(2024, 12, 31), date(2025, 1, 23)),
    ("FY25_Q4", date(2025, 3, 31), date(2025, 5, 9)),
    ("FY26_Q1", date(2025, 6, 30), date(2025, 7, 24)),
    ("FY26_Q2", date(2025, 9, 30), date(2025, 10, 24)),
    ("FY26_Q3", date(2025, 12, 31), date(2026, 1, 22)),
    ("FY26_Q4", date(2026, 3, 31), date(2026, 5, 8)),
    # Post-cutoff sealed quarter (published July 2026 > 2026-06-30 cutoff)
    ("FY27_Q1", date(2026, 6, 30), date(2026, 7, 24)),
]


def _render_filing_pdf(pdf_path: Path, title: str, lines: list[str]) -> None:
    """Write a clean multi-line PDF document for the span-highlighted viewer."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 52
    page.insert_text((48, y), title, fontsize=13, fontname="helv")
    y += 24
    for line in lines:
        if y > 780:
            page = doc.new_page(width=595, height=842)
            y = 52
        page.insert_text((48, y), line, fontsize=9.5, fontname="cour")
        y += 16
    doc.save(pdf_path)
    doc.close()


def generate_competition_dataset(out_dir: Path, seed: int = 42) -> DatasetManifest:
    """Generate the frozen anonymised Indian competition dataset at out_dir."""
    rng = np.random.default_rng(seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    pdfs_dir = out_dir / "pdfs"
    pdfs_dir.mkdir(parents=True, exist_ok=True)

    manifest = DatasetManifest(
        dataset_version="comp-in-v1.0",
        cutoff_at=CUTOFF_AT,
        sealed_after_at=SEALED_AFTER_AT,
        is_anonymised=True,
        currency="INR",
        unit_scale="Crores",
        seed=seed,
    )

    assets: list[AssetProfile] = []
    fundamentals: list[FundamentalRecord] = []
    prices: list[PriceBar] = []
    shareholdings: list[ShareholdingRecord] = []
    documents: list[DocumentRecord] = []
    spans: list[TextSpan] = []
    events: list[MarketEvent] = []

    for idx, (asset_id, name, sector, cap, base_rev, base_margin, q_growth, base_pledge) in enumerate(
        ASSET_SPECS
    ):
        listed_at = datetime(2015, 4, 1, 9, 15, tzinfo=IST)
        assets.append(
            AssetProfile(
                asset_id=asset_id,
                display_name=name,
                sector=sector,
                market_cap_bucket=cap,  # type: ignore[arg-type]
                fiscal_year_end_month=3,
                listed_at=listed_at,
            )
        )

        shares_cr = round(float(120.0 + idx * 45.0), 2)
        prev_rev = base_rev
        for q_idx, (q_code, period_end, pub_date) in enumerate(QUARTERS):
            pub_dt = datetime.combine(pub_date + timedelta(days=idx % 4), time(17, 30), tzinfo=IST)
            noise = float(rng.normal(0.0, 0.018))
            shock_drag = (
                -0.09
                if (q_code == "FY27_Q1" and asset_id in {"ASSET_01", "ASSET_06", "ASSET_10"})
                else 0.0
            )
            rev = round(prev_rev * (1.0 + q_growth + noise + shock_drag), 2)
            prev_rev = rev

            margin = max(0.06, base_margin + float(rng.normal(0.0, 0.012)) + (0.5 * shock_drag))
            ebitda = round(rev * margin, 2)
            pat = round(ebitda * (0.62 if sector != "Private Banking" else 0.71), 2)
            # Introduce intentional CFO/PAT divergence in ASSET_09 for red-flag detection.
            cfo_ratio = 0.41 if (asset_id == "ASSET_09" and q_idx >= 8) else float(rng.uniform(0.88, 1.15))
            cfo = round(pat * cfo_ratio, 2)
            debt = round(rev * (0.85 if "Banking" not in sector else 3.2), 2)
            equity = round(rev * 1.45, 2)
            eps = round((pat * 10.0) / shares_cr, 2)  # INR Crores / Cr shares -> INR (approx scaled)

            doc_id = f"DOC_{asset_id}_{q_code}_FIN"
            rec_id = f"FUND_{asset_id}_{q_code}"
            span_rev_id = f"SPAN_{asset_id}_{q_code}_REV"
            span_cfo_id = f"SPAN_{asset_id}_{q_code}_CFO"

            line_hdr = (
                f"EXCHANGE FILING | {asset_id} ({name}) | PERIOD {q_code} ENDED {period_end.isoformat()}"
            )
            line_pub = f"PUBLISHED_AT: {pub_dt.isoformat()} | TRUST_TIER: 1 | UNIT: INR Crores"
            line_rev = (
                f"Revenue from operations for {q_code} stood at INR {rev:.2f} Cr; "
                f"EBITDA INR {ebitda:.2f} Cr; PAT INR {pat:.2f} Cr; EPS INR {eps:.2f}."
            )
            line_cfo = (
                f"Net cash flow from operating activities (CFO) was INR {cfo:.2f} Cr; "
                f"Total Debt INR {debt:.2f} Cr; Total Equity INR {equity:.2f} Cr."
            )
            raw_text = "\n".join([line_hdr, line_pub, line_rev, line_cfo])
            pdf_rel = f"pdfs/{doc_id}.pdf"
            _render_filing_pdf(out_dir / pdf_rel, line_hdr, [line_pub, line_rev, line_cfo])

            documents.append(
                DocumentRecord(
                    doc_id=doc_id,
                    asset_id=asset_id,
                    doc_type="filing_xbrl",
                    title=f"{asset_id} {q_code} Unaudited/Audited Financial Results",
                    published_at=pub_dt,
                    trust_tier=TrustTier.REGULATORY_FILING,
                    pdf_rel_path=pdf_rel,
                    raw_text=raw_text,
                )
            )

            rev_start = raw_text.index(line_rev)
            cfo_start = raw_text.index(line_cfo)
            spans.append(
                TextSpan(
                    span_id=span_rev_id,
                    doc_id=doc_id,
                    asset_id=asset_id,
                    page=1,
                    char_start=rev_start,
                    char_end=rev_start + len(line_rev),
                    cell_ref=f"{q_code}!B2:E2",
                    text=line_rev,
                    published_at=pub_dt,
                    trust_tier=TrustTier.REGULATORY_FILING,
                )
            )
            spans.append(
                TextSpan(
                    span_id=span_cfo_id,
                    doc_id=doc_id,
                    asset_id=asset_id,
                    page=1,
                    char_start=cfo_start,
                    char_end=cfo_start + len(line_cfo),
                    cell_ref=f"{q_code}!B5:D5",
                    text=line_cfo,
                    published_at=pub_dt,
                    trust_tier=TrustTier.REGULATORY_FILING,
                )
            )

            fundamentals.append(
                FundamentalRecord(
                    record_id=rec_id,
                    asset_id=asset_id,
                    period=q_code,
                    period_end=period_end,
                    published_at=pub_dt,
                    revenue_cr=rev,
                    ebitda_cr=ebitda,
                    pat_cr=pat,
                    cfo_cr=cfo,
                    total_debt_cr=debt,
                    equity_cr=equity,
                    eps_inr=eps,
                    shares_cr=shares_cr,
                    source_doc_id=doc_id,
                    span_id=span_rev_id,
                    trust_tier=TrustTier.REGULATORY_FILING,
                )
            )

            # Shareholding pattern published shortly after quarter end.
            sh_dt = pub_dt - timedelta(days=5)
            pledge = base_pledge
            if asset_id == "ASSET_09" and q_idx >= 9:
                pledge = round(base_pledge + (q_idx - 8) * 6.5, 2)
            sh_doc_id = f"DOC_{asset_id}_{q_code}_SHP"
            sh_span_id = f"SPAN_{asset_id}_{q_code}_SHP"
            promoter_pct = round(54.0 + (idx % 5) * 3.0, 2)
            fii_pct = round(18.0 + (idx % 4) * 2.0, 2)
            dii_pct = round(16.0 - (idx % 3) * 1.5, 2)
            public_pct = round(100.0 - promoter_pct - fii_pct - dii_pct, 2)
            sh_text = (
                f"SHAREHOLDING {asset_id} {q_code}: Promoter {promoter_pct:.2f}%, "
                f"Pledged {pledge:.2f}% of promoter shares, FII {fii_pct:.2f}%, "
                f"DII {dii_pct:.2f}%, Public {public_pct:.2f}%."
            )
            documents.append(
                DocumentRecord(
                    doc_id=sh_doc_id,
                    asset_id=asset_id,
                    doc_type="filing_pdf",
                    title=f"{asset_id} {q_code} Shareholding & Pledge Disclosure",
                    published_at=sh_dt,
                    trust_tier=TrustTier.REGULATORY_FILING,
                    raw_text=sh_text,
                )
            )
            spans.append(
                TextSpan(
                    span_id=sh_span_id,
                    doc_id=sh_doc_id,
                    asset_id=asset_id,
                    page=1,
                    char_start=0,
                    char_end=len(sh_text),
                    cell_ref=f"{q_code}_SHP!A1",
                    text=sh_text,
                    published_at=sh_dt,
                    trust_tier=TrustTier.REGULATORY_FILING,
                )
            )
            shareholdings.append(
                ShareholdingRecord(
                    record_id=f"SHP_{asset_id}_{q_code}",
                    asset_id=asset_id,
                    quarter=q_code,
                    published_at=sh_dt,
                    promoter_pct=promoter_pct,
                    promoter_pledged_pct=pledge,
                    fii_pct=fii_pct,
                    dii_pct=dii_pct,
                    public_pct=public_pct,
                    source_doc_id=sh_doc_id,
                    span_id=sh_span_id,
                    trust_tier=TrustTier.REGULATORY_FILING,
                )
            )

        # Daily price bars from 2024-01-01 to 2026-08-31 (pre-cutoff + sealed post-cutoff)
        cur_date = date(2024, 1, 1)
        end_date = date(2026, 8, 31)
        px = 850.0 + idx * 240.0
        bench = 21500.0
        while cur_date <= end_date:
            if cur_date.weekday() < 5:
                b_ret = float(rng.normal(0.0004, 0.0085))
                bench = round(bench * (1.0 + b_ret), 2)
                a_ret = float(rng.normal(0.0005, 0.014)) + 0.85 * b_ret
                if cur_date == date(2026, 7, 15) and asset_id in {"ASSET_01", "ASSET_06", "ASSET_10"}:
                    a_ret -= 0.068  # Sealed post-cutoff market shock
                open_px = round(px, 2)
                close_px = round(max(10.0, px * (1.0 + a_ret)), 2)
                high_px = round(max(open_px, close_px) * (1.0 + abs(float(rng.normal(0.0, 0.006)))), 2)
                low_px = round(min(open_px, close_px) * (1.0 - abs(float(rng.normal(0.0, 0.006)))), 2)
                px = close_px
                prices.append(
                    PriceBar(
                        asset_id=asset_id,
                        trade_date=cur_date,
                        published_at=datetime.combine(cur_date, time(16, 0), tzinfo=IST),
                        open=open_px,
                        high=high_px,
                        low=low_px,
                        close=close_px,
                        volume=int(rng.integers(350_000, 4_200_000)),
                        benchmark_close=bench,
                    )
                )
            cur_date += timedelta(days=1)

    # Add curated pre-cutoff governance events and sealed post-cutoff shock events.
    curated_events = [
        (
            "EVT_001",
            "ASSET_09",
            "Specialty Coatings",
            "promoter_pledge_spike",
            "high",
            "ASSET_09 promoter pledged shareholding rose to 37.00% in FY26_Q3 disclosure.",
            datetime(2026, 1, 20, 18, 15, tzinfo=IST),
            TrustTier.REGULATORY_FILING,
        ),
        (
            "EVT_002",
            "ASSET_06",
            "Engineering & Infra",
            "auditor_resignation",
            "critical",
            "ASSET_06 statutory auditor tendered resignation citing delayed subsidiary confirmations.",
            datetime(2026, 2, 14, 19, 0, tzinfo=IST),
            TrustTier.REGULATORY_FILING,
        ),
        (
            "EVT_003",
            "ASSET_09",
            "Specialty Coatings",
            "related_party_flag",
            "high",
            "ASSET_09 disclosed INR 410.00 Cr unsecured loans to promoter-affiliated entities.",
            datetime(2026, 5, 11, 17, 45, tzinfo=IST),
            TrustTier.REGULATORY_FILING,
        ),
        # Sealed post-cutoff shock event (> 2026-06-30)
        (
            "EVT_SHOCK_01",
            None,
            "Energy & Refining",
            "supply_shock",
            "critical",
            "Benchmark imported crude feedstock surged 22% following maritime transit disruption.",
            datetime(2026, 7, 15, 8, 45, tzinfo=IST),
            TrustTier.REPUTED_MEDIA,
        ),
    ]
    for ev_id, aid, sec, etype, sev, headline, ev_dt, tier in curated_events:
        doc_id = f"DOC_{ev_id}"
        span_id = f"SPAN_{ev_id}"
        documents.append(
            DocumentRecord(
                doc_id=doc_id,
                asset_id=aid,
                doc_type="regulatory_notice" if tier == TrustTier.REGULATORY_FILING else "media",
                title=f"Event Notice {ev_id}",
                published_at=ev_dt,
                trust_tier=tier,
                raw_text=headline,
            )
        )
        spans.append(
            TextSpan(
                span_id=span_id,
                doc_id=doc_id,
                asset_id=aid,
                page=1,
                char_start=0,
                char_end=len(headline),
                cell_ref="NOTICE!A1",
                text=headline,
                published_at=ev_dt,
                trust_tier=tier,
            )
        )
        events.append(
            MarketEvent(
                event_id=ev_id,
                asset_id=aid,
                sector=sec,
                event_type=etype,  # type: ignore[arg-type]
                severity=sev,  # type: ignore[arg-type]
                headline=headline,
                published_at=ev_dt,
                source_doc_id=doc_id,
                span_id=span_id,
                trust_tier=tier,
            )
        )

    def _write_jsonl(filename: str, rows: list[object]) -> None:
        lines = [row.model_dump_json() for row in rows]  # type: ignore[attr-defined]
        (out_dir / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")

    (out_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    _write_jsonl("assets.jsonl", assets)
    _write_jsonl("fundamentals.jsonl", fundamentals)
    _write_jsonl("prices.jsonl", prices)
    _write_jsonl("shareholding.jsonl", shareholdings)
    _write_jsonl("documents.jsonl", documents)
    _write_jsonl("spans.jsonl", spans)
    _write_jsonl("events.jsonl", events)
    return manifest


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[3] / "data" / "competition_dataset"
    m = generate_competition_dataset(target)
    print(f"Generated {m.dataset_version} at {target} (cutoff={m.cutoff_at.isoformat()})")
