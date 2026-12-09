"""Three-gate claim verification: NLI span entailment, numeric recomputation, and trust-tier check."""

from pramaan.verifier.verifier import (
    ClaimInput,
    ClaimVerifier,
    ReportSentenceCheck,
    VerificationResult,
    VerificationStatus,
    verify_report_sentences,
)

__all__ = [
    "ClaimInput",
    "ClaimVerifier",
    "ReportSentenceCheck",
    "VerificationResult",
    "VerificationStatus",
    "verify_report_sentences",
]
