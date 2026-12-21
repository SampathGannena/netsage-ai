"""
Data models for Phase 6 evidence reconciliation.
"""

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, List, Optional


class AgreementStatus(str, Enum):
    """Overall AI/rule/RAG relationship."""

    AGREEMENT = "AGREEMENT"
    PARTIAL = "PARTIAL"
    CONFLICT = "CONFLICT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class RuleAlignment(str, Enum):
    """How one failed rule aligns with the AI diagnosis."""

    SUPPORTS = "SUPPORTS"
    PARTIAL = "PARTIAL"
    CONFLICTS = "CONFLICTS"
    UNKNOWN = "UNKNOWN"


@dataclass
class RuleEvidenceMatch:
    """Comparison between one deterministic rule and the AI diagnosis."""

    rule_name: str
    rule_status: str
    alignment: RuleAlignment
    evidence: str
    reason: str
    expected_concept: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result["alignment"] = self.alignment.value
        return result


@dataclass
class ReconciliationResult:
    """Final reconciliation output for a case."""

    case_id: str
    agreement_status: AgreementStatus
    original_confidence: float
    reconciled_confidence: float
    requires_human_review: bool
    review_reason: str
    rule_matches: List[RuleEvidenceMatch]
    supporting_rules: List[str]
    conflicting_rules: List[str]
    partial_rules: List[str]
    unknown_rules: List[str]
    rag_supporting_cases: List[str]
    rag_conflicting_cases: List[str]
    notes: List[str]
    recommended_action: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "agreement_status": self.agreement_status.value,
            "original_confidence": self.original_confidence,
            "reconciled_confidence": self.reconciled_confidence,
            "requires_human_review": self.requires_human_review,
            "review_reason": self.review_reason,
            "supporting_rules": self.supporting_rules,
            "conflicting_rules": self.conflicting_rules,
            "partial_rules": self.partial_rules,
            "unknown_rules": self.unknown_rules,
            "rag_supporting_cases": self.rag_supporting_cases,
            "rag_conflicting_cases": self.rag_conflicting_cases,
            "notes": self.notes,
            "recommended_action": self.recommended_action,
            "rule_matches": [match.to_dict() for match in self.rule_matches],
        }
