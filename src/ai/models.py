"""
Pydantic models for Phase 5 structured LLM diagnosis.
"""

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


Severity = Literal["Low", "Medium", "High", "Critical"]


class DiagnosisRequest(BaseModel):
    """Input sent to the LLM diagnosis prompt."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(default="ADHOC", min_length=1)
    symptom: str = Field(..., min_length=1)
    topology_note: str = ""
    show_outputs: str = ""
    rule_results: Optional[Dict[str, Any]] = None
    retrieved_context: Optional[Dict[str, Any]] = None


class DiagnosisResponse(BaseModel):
    """Strict JSON contract required from the LLM."""

    model_config = ConfigDict(extra="forbid")

    root_cause: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    osi_layer: str = Field(..., min_length=1)
    concept: str = Field(..., min_length=1)
    severity: Severity
    evidence: List[str] = Field(..., min_length=1)
    next_command: str = Field(..., min_length=1)
    fix_steps: List[str] = Field(..., min_length=1)
    alternative_causes: List[str] = Field(default_factory=list)
    requires_human_review: bool = True

    @field_validator("evidence", "fix_steps", "alternative_causes")
    @classmethod
    def no_blank_items(cls, values: List[str]) -> List[str]:
        """Reject empty strings inside list fields."""
        for value in values:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("list fields cannot contain blank items")
        return values

    @field_validator("requires_human_review")
    @classmethod
    def human_review_must_be_required(cls, value: bool) -> bool:
        """Phase 5 safety rule: every diagnosis needs human review."""
        if value is not True:
            raise ValueError("requires_human_review must be true")
        return value
