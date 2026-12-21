"""
Human review workflow for NetSage AI.

This module is intentionally conservative: it records review decisions and
whether a fix may be considered approved for the demo, but it never applies a
network change.
"""

import csv
import json
import uuid
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from rag.diagnosis_logging import redact_sensitive_data

from .models import HumanReviewRecord, ReviewDecision, ReviewValidationError


class HumanReviewer:
    """Create, validate, save, and load human review decisions."""

    RESPONSIBLE_AI_COLUMNS = [
        "case_id",
        "ai_diagnosis",
        "ai_confidence",
        "human_decision",
        "human_correction",
        "reason",
        "final_diagnosis",
    ]

    def __init__(
        self,
        review_store_path: str = "reviews/human_reviews.jsonl",
        responsible_ai_log_path: str = "reviews/responsible_ai_log.csv",
    ) -> None:
        self.review_store_path = Path(review_store_path)
        self.responsible_ai_log_path = Path(responsible_ai_log_path)
        for path in (self.review_store_path, self.responsible_ai_log_path):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
            except Exception as exc:
                warnings.warn(
                    "Could not initialize human-review log directory "
                    f"({type(exc).__name__}); review decisions will still be returned.",
                    RuntimeWarning,
                    stacklevel=2,
                )

    def accept(
        self,
        diagnosis: Any,
        reconciliation: Optional[Any] = None,
        reviewer: str = "human",
        notes: str = "",
        case_id: Optional[str] = None,
        save: bool = True,
        request_id: Optional[str] = None,
    ) -> HumanReviewRecord:
        """Accept the AI diagnosis as the final human-approved diagnosis."""
        diagnosis_dict = self._to_dict(diagnosis)
        record = self._build_record(
            decision=ReviewDecision.ACCEPT,
            diagnosis=diagnosis_dict,
            reconciliation=self._to_dict(reconciliation),
            reviewer=reviewer,
            notes=notes,
            case_id=case_id,
            human_correction="",
            correction_reason="",
            final_diagnosis=diagnosis_dict,
            approved_for_fix=True,
            request_id=request_id,
        )
        self._validate(record)
        if save:
            self._save_safely(self.save_review, record)
        return record

    def edit(
        self,
        diagnosis: Any,
        human_correction: str,
        correction_reason: str,
        final_diagnosis: Any,
        reconciliation: Optional[Any] = None,
        reviewer: str = "human",
        notes: str = "",
        case_id: Optional[str] = None,
        save: bool = True,
        request_id: Optional[str] = None,
    ) -> HumanReviewRecord:
        """Edit the AI diagnosis and save the corrected final diagnosis."""
        record = self._build_record(
            decision=ReviewDecision.EDIT,
            diagnosis=self._to_dict(diagnosis),
            reconciliation=self._to_dict(reconciliation),
            reviewer=reviewer,
            notes=notes,
            case_id=case_id,
            human_correction=human_correction,
            correction_reason=correction_reason,
            final_diagnosis=self._final_diagnosis_to_dict(final_diagnosis),
            approved_for_fix=True,
            request_id=request_id,
        )
        self._validate(record)
        if save:
            self._save_safely(self.save_review, record)
            self._save_safely(self.save_responsible_ai_log, record)
        return record

    def reject(
        self,
        diagnosis: Any,
        correction_reason: str,
        human_correction: str = "",
        reconciliation: Optional[Any] = None,
        reviewer: str = "human",
        notes: str = "",
        case_id: Optional[str] = None,
        save: bool = True,
        request_id: Optional[str] = None,
    ) -> HumanReviewRecord:
        """Reject the AI diagnosis. Rejected diagnoses do not approve a fix."""
        final_diagnosis = {
            "status": "REJECTED",
            "summary": "AI diagnosis rejected by human reviewer",
            "requires_more_evidence": True,
        }
        record = self._build_record(
            decision=ReviewDecision.REJECT,
            diagnosis=self._to_dict(diagnosis),
            reconciliation=self._to_dict(reconciliation),
            reviewer=reviewer,
            notes=notes,
            case_id=case_id,
            human_correction=human_correction,
            correction_reason=correction_reason,
            final_diagnosis=final_diagnosis,
            approved_for_fix=False,
            request_id=request_id,
        )
        self._validate(record)
        if save:
            self._save_safely(self.save_review, record)
            self._save_safely(self.save_responsible_ai_log, record)
        return record

    def save_review(self, record: HumanReviewRecord) -> None:
        """Append one complete review record to JSONL storage."""
        self.review_store_path.parent.mkdir(parents=True, exist_ok=True)
        with self.review_store_path.open("a", encoding="utf-8") as file:
            file.write(
                json.dumps(
                    redact_sensitive_data(record.to_dict()),
                    ensure_ascii=True,
                )
                + "\n"
            )

    def _save_safely(self, writer: Any, record: HumanReviewRecord) -> None:
        try:
            writer(record)
        except Exception as exc:
            warnings.warn(
                "Could not persist human-review log "
                f"({type(exc).__name__}); the review result is still returned.",
                RuntimeWarning,
                stacklevel=2,
            )

    def save_responsible_ai_log(self, record: HumanReviewRecord) -> None:
        """
        Append corrected AI cases to the responsible AI CSV log.

        This is used for EDIT and REJECT decisions because those are the cases
        where a human corrected the diagnosis, confidence, or acceptance status.
        """
        self.responsible_ai_log_path.parent.mkdir(parents=True, exist_ok=True)
        needs_header = (
            not self.responsible_ai_log_path.exists()
            or self.responsible_ai_log_path.stat().st_size == 0
        )

        with self.responsible_ai_log_path.open("a", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=self.RESPONSIBLE_AI_COLUMNS)
            if needs_header:
                writer.writeheader()
            writer.writerow(
                redact_sensitive_data({
                    "case_id": record.case_id,
                    "ai_diagnosis": record.ai_diagnosis,
                    "ai_confidence": f"{record.ai_confidence:.2f}",
                    "human_decision": record.human_decision.value,
                    "human_correction": record.human_correction,
                    "reason": record.correction_reason,
                    "final_diagnosis": record.final_diagnosis_summary,
                })
            )

    def load_reviews(self) -> List[HumanReviewRecord]:
        """Load all saved human review records from JSONL storage."""
        if not self.review_store_path.exists():
            return []

        records = []
        with self.review_store_path.open("r", encoding="utf-8") as file:
            for line in file:
                if not line.strip():
                    continue
                payload = json.loads(line)
                payload["human_decision"] = ReviewDecision(payload["human_decision"])
                records.append(HumanReviewRecord(**payload))
        return records

    def get_statistics(self) -> Dict[str, Any]:
        """Return counts needed by later evaluation/dashboard phases."""
        reviews = self.load_reviews()
        counts = {decision.value: 0 for decision in ReviewDecision}
        approved = 0
        corrected = 0

        for review in reviews:
            counts[review.human_decision.value] += 1
            if review.approved_for_fix:
                approved += 1
            if review.human_decision in {ReviewDecision.EDIT, ReviewDecision.REJECT}:
                corrected += 1

        total = len(reviews)
        return {
            "total_reviews": total,
            "accepted": counts[ReviewDecision.ACCEPT.value],
            "edited": counts[ReviewDecision.EDIT.value],
            "rejected": counts[ReviewDecision.REJECT.value],
            "approved_for_fix": approved,
            "human_corrected": corrected,
            "ai_human_agreement_rate": (counts[ReviewDecision.ACCEPT.value] / total) if total else 0.0,
        }

    def _build_record(
        self,
        decision: ReviewDecision,
        diagnosis: Dict[str, Any],
        reconciliation: Dict[str, Any],
        reviewer: str,
        notes: str,
        case_id: Optional[str],
        human_correction: str,
        correction_reason: str,
        final_diagnosis: Dict[str, Any],
        approved_for_fix: bool,
        request_id: Optional[str],
    ) -> HumanReviewRecord:
        resolved_case_id = (
            case_id
            or str(reconciliation.get("case_id") or "")
            or str(diagnosis.get("case_id") or "")
            or "ADHOC"
        )
        return HumanReviewRecord(
            review_id=str(uuid.uuid4()),
            case_id=resolved_case_id,
            reviewed_at=datetime.now(timezone.utc).isoformat(),
            reviewer=reviewer,
            human_decision=decision,
            original_ai_diagnosis=diagnosis,
            ai_diagnosis=str(diagnosis.get("root_cause", "")),
            ai_confidence=float(diagnosis.get("confidence", 0.0) or 0.0),
            ai_evidence=self._string_list(diagnosis.get("evidence", [])),
            reconciliation=reconciliation,
            human_correction=human_correction.strip(),
            correction_reason=correction_reason.strip(),
            final_diagnosis=final_diagnosis,
            final_diagnosis_summary=self._diagnosis_summary(final_diagnosis),
            approved_for_fix=approved_for_fix,
            notes=notes.strip(),
            request_id=request_id,
        )

    def _validate(self, record: HumanReviewRecord) -> None:
        if not record.case_id:
            raise ReviewValidationError("case_id is required")
        if not record.ai_diagnosis:
            raise ReviewValidationError("original AI diagnosis root_cause is required")
        if record.human_decision == ReviewDecision.ACCEPT:
            if record.human_correction or record.correction_reason:
                raise ReviewValidationError("ACCEPT cannot include correction fields")
            if not record.approved_for_fix:
                raise ReviewValidationError("ACCEPT should mark the diagnosis approved for fix review")
        elif record.human_decision == ReviewDecision.EDIT:
            if not record.human_correction:
                raise ReviewValidationError("EDIT requires human_correction")
            if not record.correction_reason:
                raise ReviewValidationError("EDIT requires correction_reason")
            if not record.final_diagnosis_summary:
                raise ReviewValidationError("EDIT requires final_diagnosis")
            if not record.approved_for_fix:
                raise ReviewValidationError("EDIT should approve the corrected final diagnosis")
        elif record.human_decision == ReviewDecision.REJECT:
            if not record.correction_reason:
                raise ReviewValidationError("REJECT requires correction_reason")
            if record.approved_for_fix:
                raise ReviewValidationError("REJECT must not approve a fix")
        else:
            raise ReviewValidationError(f"Unsupported decision: {record.human_decision}")

    def _final_diagnosis_to_dict(self, value: Any) -> Dict[str, Any]:
        if isinstance(value, str):
            if not value.strip():
                raise ReviewValidationError("final_diagnosis cannot be blank")
            return {"root_cause": value.strip()}
        return self._to_dict(value)

    def _to_dict(self, value: Any) -> Dict[str, Any]:
        if value is None:
            return {}
        if hasattr(value, "model_dump"):
            return value.model_dump()
        if hasattr(value, "to_dict"):
            return value.to_dict()
        if isinstance(value, dict):
            return dict(value)
        raise TypeError("Expected dict or object with to_dict()/model_dump()")

    def _string_list(self, value: Any) -> List[str]:
        if isinstance(value, list):
            return [str(item) for item in value]
        if value:
            return [str(value)]
        return []

    def _diagnosis_summary(self, diagnosis: Dict[str, Any]) -> str:
        for key in ("root_cause", "summary", "final_diagnosis"):
            value = diagnosis.get(key)
            if value:
                return str(value)
        return json.dumps(diagnosis, ensure_ascii=True)
