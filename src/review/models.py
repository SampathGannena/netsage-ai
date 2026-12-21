"""
Data models for Phase 7 human review.
"""

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, List, Optional


class ReviewDecision(str, Enum):
    """Supported human-review decisions."""

    ACCEPT = "ACCEPT"
    EDIT = "EDIT"
    REJECT = "REJECT"


class ReviewValidationError(ValueError):
    """Raised when a human-review decision is incomplete or unsafe."""


@dataclass
class HumanReviewRecord:
    """A persisted human review record."""

    review_id: str
    case_id: str
    reviewed_at: str
    reviewer: str
    human_decision: ReviewDecision
    original_ai_diagnosis: Dict[str, Any]
    ai_diagnosis: str
    ai_confidence: float
    ai_evidence: List[str]
    reconciliation: Dict[str, Any]
    human_correction: str
    correction_reason: str
    final_diagnosis: Dict[str, Any]
    final_diagnosis_summary: str
    approved_for_fix: bool
    notes: str = ""
    request_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result["human_decision"] = self.human_decision.value
        return result
