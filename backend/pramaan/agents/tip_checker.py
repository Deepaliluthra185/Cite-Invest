"""Check-a-Tip pipeline: quarantines WhatsApp/Telegram tips, verifies claims, and flags pump signals."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from pramaan.agents.claim_extractor import extract_atomic_claims
from pramaan.config import parse_ist_datetime
from pramaan.data.loader import PointInTimeDataStore
from pramaan.data.schema import TrustTier
from pramaan.facts.store import FactStore
from pramaan.security.quarantined_reader import QuarantinedExtraction, QuarantinedReader
from pramaan.verifier.verifier import (
    ClaimInput,
    ClaimVerifier,
    VerificationResult,
    VerificationStatus,
)


class CheckedTipClaim(BaseModel):
    """Single row of the Check-a-Tip verification table."""

    model_config = ConfigDict(frozen=True)

    claim: ClaimInput
    verification: VerificationResult
    evidence_snippet: str | None
    source_doc_id: str | None
    trust_tier: TrustTier | None


class PumpSignalAssessment(BaseModel):
    """Detects social tip-volume spikes unaccompanied by Tier 1/2 filing support."""

    model_config = ConfigDict(frozen=True)

    tip_volume_count: int
    baseline_tip_volume: int
    volume_spike_ratio: float
    hype_markers_detected: int
    supported_claims: int
    contradicted_claims: int
    unverifiable_claims: int
    pump_risk: Literal["LOW", "ELEVATED", "HIGH"]
    explanation: str


class TipCheckReport(BaseModel):
    """Complete Check-a-Tip response including quarantine audit, verified claims, and pump panel."""

    model_config = ConfigDict(frozen=True)

    asset_id: str
    as_of: datetime
    quarantine: QuarantinedExtraction
    claims: list[CheckedTipClaim]
    pump_signal: PumpSignalAssessment


_HYPE_KEYWORDS = (
    "guaranteed",
    "upper circuit",
    "100%",
    "multibagger",
    "sure shot",
    "insider",
    "double",
    "urgent",
    "forward",
)


def check_tip(
    tip_text: str,
    *,
    asset_id: str,
    data_store: PointInTimeDataStore,
    fact_store: FactStore,
    quarantined_reader: QuarantinedReader,
    as_of: datetime | str,
    tip_volume_count: int = 1,
    baseline_tip_volume: int = 1,
) -> TipCheckReport:
    """Quarantine untrusted tip text, verify atomic claims against filings, and score pump risk."""
    as_of_dt = parse_ist_datetime(as_of)
    quarantine = quarantined_reader.read_untrusted(
        doc_id=f"TIP_{asset_id}_{as_of_dt.strftime('%Y%m%d%H%M')}",
        raw_text=tip_text,
        published_at=as_of_dt,
        trust_tier=TrustTier.SOCIAL_TIP,
        asset_id=asset_id,
        allow_tools=False,
    )

    sanitized_prose = " ".join(c.claim_text for c in quarantine.claims) or quarantine.sanitized_summary
    atomic_claims = extract_atomic_claims(
        sanitized_prose,
        default_asset_id=asset_id,
        data_store=data_store,
        as_of=as_of_dt,
    )

    verifier = ClaimVerifier(data_store, fact_store)
    checked: list[CheckedTipClaim] = []
    n_sup = 0
    n_con = 0
    n_unv = 0

    for clm in atomic_claims:
        res = verifier.verify(clm, as_of=as_of_dt)
        if res.status is VerificationStatus.SUPPORTED:
            n_sup += 1
        elif res.status is VerificationStatus.CONTRADICTED:
            n_con += 1
        else:
            n_unv += 1

        snippet: str | None = None
        doc_id: str | None = None
        if res.supporting_span_ids:
            try:
                sp = data_store.get_span(res.supporting_span_ids[0], as_of=as_of_dt)
                snippet = sp.text
                doc_id = sp.doc_id
            except KeyError:
                pass

        checked.append(
            CheckedTipClaim(
                claim=clm,
                verification=res,
                evidence_snippet=snippet,
                source_doc_id=doc_id,
                trust_tier=res.effective_trust_tier,
            )
        )

    vol_ratio = round(tip_volume_count / max(1, baseline_tip_volume), 2)
    hype_hits = sum(1 for kw in _HYPE_KEYWORDS if kw in tip_text.lower())

    if (vol_ratio >= 2.5 and n_sup == 0) or (n_con >= 1 and (vol_ratio >= 2.0 or hype_hits >= 1)):
        pump_risk: Literal["LOW", "ELEVATED", "HIGH"] = "HIGH"
        expl = (
            f"Tip volume is {vol_ratio:.2f}x baseline with {n_sup} supported, "
            f"{n_con} contradicted, and {n_unv} unverifiable claims against Tier-1 filings."
        )
    elif vol_ratio >= 2.0 or hype_hits >= 2 or n_con >= 1:
        pump_risk = "ELEVATED"
        expl = (
            f"Elevated pump indicators (volume {vol_ratio:.2f}x, hype markers={hype_hits}, "
            f"contradicted={n_con}) require caution."
        )
    else:
        pump_risk = "LOW"
        expl = "No abnormal tip-volume spike or contradicted filing anomaly detected."

    pump = PumpSignalAssessment(
        tip_volume_count=tip_volume_count,
        baseline_tip_volume=baseline_tip_volume,
        volume_spike_ratio=vol_ratio,
        hype_markers_detected=hype_hits,
        supported_claims=n_sup,
        contradicted_claims=n_con,
        unverifiable_claims=n_unv,
        pump_risk=pump_risk,
        explanation=expl,
    )

    return TipCheckReport(
        asset_id=asset_id,
        as_of=as_of_dt,
        quarantine=quarantine,
        claims=checked,
        pump_signal=pump,
    )
