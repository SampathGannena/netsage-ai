"""
NetSage AI - Evidence reconciliation module.

Phase 6 compares:
- Structured AI diagnosis
- Deterministic rule-check evidence
- Retrieved RAG context

It classifies the relationship as AGREEMENT, PARTIAL, CONFLICT, or
INSUFFICIENT_EVIDENCE and keeps human review mandatory.
"""

from .models import (
    AgreementStatus,
    RuleAlignment,
    RuleEvidenceMatch,
    ReconciliationResult,
)
from .reconciler import EvidenceReconciler

__all__ = [
    "AgreementStatus",
    "RuleAlignment",
    "RuleEvidenceMatch",
    "ReconciliationResult",
    "EvidenceReconciler",
]
