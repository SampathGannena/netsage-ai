"""
Evaluation utilities for Phase 8.

The evaluator keeps model outputs, rule evidence, and human-approved diagnoses
separate so later dashboard/reporting code can audit the full workflow.
"""

import csv
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from ai import MockLLMClient, StructuredDiagnoser
from rag import CaseData, CaseRetriever
from rag.embedder import MockEmbedder
from rag.integration import RAGIntegration
from rag.knowledge import KnowledgeIngestor
from reconciliation import EvidenceReconciler
from review import HumanReviewRecord, HumanReviewer, ReviewDecision
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


@dataclass
class EvaluationResult:
    """Per-case evaluation row."""

    case_id: str
    expected_fault: str
    expected_concept: str
    expected_severity: str
    ai_diagnosis: str
    ai_concept: str
    ai_confidence: float
    ai_correct: bool
    ai_match_score: float
    rule_expected: str
    rule_status: str
    rule_supports_expected: Optional[bool]
    rule_evidence: str
    reconciliation_status: str
    reconciled_confidence: float
    human_decision: str
    human_final_diagnosis: str
    ai_human_agreement: Optional[bool]
    evidence_preserved: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationMetrics:
    """Summary metrics required by the blueprint."""

    total_cases: int
    correct_ai_diagnoses: int
    incorrect_ai_diagnoses: int
    ai_accuracy: float
    rule_check_accuracy: float
    rule_evaluable_cases: int
    ai_human_agreement_rate: float
    reviewed_cases: int
    accepted_count: int
    edited_count: int
    rejected_count: int
    average_confidence: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class Evaluator:
    """Evaluate all cases against AI, rules, reconciliation, and review records."""

    CSV_COLUMNS = [
        "case_id",
        "expected_fault",
        "expected_concept",
        "expected_severity",
        "ai_diagnosis",
        "ai_concept",
        "ai_confidence",
        "ai_correct",
        "ai_match_score",
        "rule_expected",
        "rule_status",
        "rule_supports_expected",
        "rule_evidence",
        "reconciliation_status",
        "reconciled_confidence",
        "human_decision",
        "human_final_diagnosis",
        "ai_human_agreement",
        "evidence_preserved",
    ]

    RULE_EXPECTATIONS = [
        (
            "duplicate_ip_check",
            {"duplicate", "same ip", "address conflict"},
        ),
        (
            "wrong_subnet_mask_check",
            {"subnet mask", "wrong mask", "mask configured", "wildcard mask"},
        ),
        (
            "gateway_mismatch_check",
            {"gateway", "default gateway", "router interface ip", "secondary ip"},
        ),
        (
            "interface_down_check",
            {"administratively down", "interface is down", "shutdown", "physical link errors"},
        ),
        (
            "missing_vlan_check",
            {"vlan", "trunk", "access port", "native vlan"},
        ),
        (
            "missing_route_check",
            {
                "missing route",
                "missing default route",
                "default route",
                "no route",
                "no default route",
                "next-hop",
                "inter-vlan routing",
            },
        ),
    ]

    def evaluate_case(
        self,
        case: CaseData,
        diagnosis: Any,
        rule_results: Optional[Any] = None,
        reconciliation: Optional[Any] = None,
        review: Optional[HumanReviewRecord] = None,
    ) -> EvaluationResult:
        """Evaluate one case and preserve the evidence used."""
        diagnosis_dict = self._to_dict(diagnosis)
        rule_dict = self._to_dict(rule_results)
        reconciliation_dict = self._to_dict(reconciliation)

        ai_diagnosis = str(diagnosis_dict.get("root_cause", ""))
        ai_concept = str(diagnosis_dict.get("concept", ""))
        ai_confidence = float(diagnosis_dict.get("confidence", 0.0) or 0.0)
        ai_text = self._join_text(
            [
                ai_diagnosis,
                ai_concept,
                diagnosis_dict.get("osi_layer", ""),
                " ".join(diagnosis_dict.get("evidence", [])),
                " ".join(diagnosis_dict.get("alternative_causes", [])),
            ]
        )
        expected_text = self._join_text([case.expected_fault, case.concept, case.osi_layer])
        match_score = self._match_score(expected_text, ai_text)
        ai_correct = self._ai_is_correct(case, diagnosis_dict, match_score)

        expected_rule = self.expected_rule_for_case(case)
        rule_status, rule_supports_expected, rule_evidence = self.evaluate_rule_support(
            expected_rule,
            rule_dict,
        )

        human_decision = review.human_decision.value if review else "UNREVIEWED"
        human_final = review.final_diagnosis_summary if review else ""
        ai_human_agreement = self._ai_human_agreement(review, ai_diagnosis)

        evidence = {
            "case_show_outputs": case.show_outputs,
            "ai_evidence": diagnosis_dict.get("evidence", []),
            "rule_evidence": rule_evidence,
            "human_correction_reason": review.correction_reason if review else "",
        }

        return EvaluationResult(
            case_id=case.case_id,
            expected_fault=case.expected_fault,
            expected_concept=case.concept,
            expected_severity=case.severity,
            ai_diagnosis=ai_diagnosis,
            ai_concept=ai_concept,
            ai_confidence=round(ai_confidence, 2),
            ai_correct=ai_correct,
            ai_match_score=round(match_score, 2),
            rule_expected=expected_rule or "NOT_EVALUABLE",
            rule_status=rule_status,
            rule_supports_expected=rule_supports_expected,
            rule_evidence=rule_evidence,
            reconciliation_status=str(reconciliation_dict.get("agreement_status", "")),
            reconciled_confidence=float(reconciliation_dict.get("reconciled_confidence", 0.0) or 0.0),
            human_decision=human_decision,
            human_final_diagnosis=human_final,
            ai_human_agreement=ai_human_agreement,
            evidence_preserved=json.dumps(evidence, ensure_ascii=True),
        )

    def calculate_metrics(self, results: List[EvaluationResult]) -> EvaluationMetrics:
        """Calculate project-required evaluation metrics."""
        total = len(results)
        correct = sum(1 for result in results if result.ai_correct)
        incorrect = total - correct
        confidences = [result.ai_confidence for result in results]

        rule_evaluable = [
            result
            for result in results
            if result.rule_expected != "NOT_EVALUABLE"
            and result.rule_supports_expected is not None
        ]
        rule_correct = sum(1 for result in rule_evaluable if result.rule_supports_expected)

        reviewed = [result for result in results if result.human_decision != "UNREVIEWED"]
        agreed = [
            result
            for result in reviewed
            if result.ai_human_agreement is True
        ]

        return EvaluationMetrics(
            total_cases=total,
            correct_ai_diagnoses=correct,
            incorrect_ai_diagnoses=incorrect,
            ai_accuracy=(correct / total) if total else 0.0,
            rule_check_accuracy=(rule_correct / len(rule_evaluable)) if rule_evaluable else 0.0,
            rule_evaluable_cases=len(rule_evaluable),
            ai_human_agreement_rate=(len(agreed) / len(reviewed)) if reviewed else 0.0,
            reviewed_cases=len(reviewed),
            accepted_count=sum(1 for result in results if result.human_decision == ReviewDecision.ACCEPT.value),
            edited_count=sum(1 for result in results if result.human_decision == ReviewDecision.EDIT.value),
            rejected_count=sum(1 for result in results if result.human_decision == ReviewDecision.REJECT.value),
            average_confidence=(sum(confidences) / total) if total else 0.0,
        )

    def run_mock_evaluation(
        self,
        cases: List[CaseData],
        review_store_path: str = "reviews/human_reviews.jsonl",
        output_dir: str = "outputs",
    ) -> tuple[List[EvaluationResult], EvaluationMetrics]:
        """
        Run all cases through the offline Phase 5/6 flow and write outputs.

        This uses only current-case evidence to create lightweight rule signals
        for the mock LLM. Expected faults are used only during scoring.
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        project_root = Path(__file__).resolve().parents[2]
        knowledge_chunks = KnowledgeIngestor.load_project_chunks(str(project_root))
        retriever = CaseRetriever(
            MockEmbedder(dimension=384),
            cases,
            knowledge_chunks=knowledge_chunks,
        )
        rag_integration = RAGIntegration(retriever)
        diagnoser = StructuredDiagnoser(MockLLMClient())
        reconciler = EvidenceReconciler()
        reviews = self._latest_reviews_by_case(review_store_path)

        ai_outputs = []
        evaluation_results = []

        for case in cases:
            rule_results = self.build_rule_signals_from_case(case)
            retrieval = rag_integration.retrieve_for_case(
                case,
                rule_results,
                k=5,
                threshold=0.0,
            )
            diagnosis = diagnoser.diagnose(case, retrieval, rule_results)
            reconciliation = reconciler.reconcile(diagnosis, rule_results, retrieval, case_id=case.case_id)
            review = reviews.get(case.case_id)
            row = self.evaluate_case(case, diagnosis, rule_results, reconciliation, review)

            ai_outputs.append(
                {
                    "case_id": case.case_id,
                    "diagnosis": diagnosis.model_dump(),
                    "rule_results": rule_results.to_dict(),
                    "retrieval": retrieval.to_dict(),
                    "reconciliation": reconciliation.to_dict(),
                }
            )
            evaluation_results.append(row)

        metrics = self.calculate_metrics(evaluation_results)
        self.write_ai_outputs(ai_outputs, output_path / "ai_diagnoses.json")
        self.write_results_csv(evaluation_results, output_path / "evaluation_results.csv")
        self.write_summary(metrics, output_path / "evaluation_summary.json")
        return evaluation_results, metrics

    def build_rule_signals_from_case(self, case: CaseData) -> AllRulesResult:
        """
        Build deterministic rule signals from current case evidence.

        The full Phase 3 RuleEngine needs command-specific parsed inputs and
        expected networks/VLANs. For the all-30 offline evaluation, this method
        maps explicit current-case show-output evidence to the six required rule
        categories without using the expected fault as LLM input.
        """
        evidence_text = self._join_text([case.symptom, case.topology_note, case.show_outputs])
        results = []

        for rule_name, evidence_keywords in self.RULE_EXPECTATIONS:
            matched = sorted(keyword for keyword in evidence_keywords if keyword in evidence_text)
            if matched:
                results.append(
                    RuleResult(
                        rule_name=rule_name,
                        status=RuleCheckStatus.FAIL,
                        evidence=(
                            f"Current evidence contains rule signal(s): "
                            + ", ".join(matched[:3])
                        ),
                        severity=case.severity,
                    )
                )
            else:
                results.append(
                    RuleResult(
                        rule_name=rule_name,
                        status=RuleCheckStatus.UNKNOWN,
                        evidence=f"No explicit {rule_name} evidence found in the case show outputs",
                        severity="Medium",
                    )
                )

        passed = sum(1 for result in results if result.status == RuleCheckStatus.PASS)
        failed = sum(1 for result in results if result.status == RuleCheckStatus.FAIL)
        unknown = sum(1 for result in results if result.status == RuleCheckStatus.UNKNOWN)
        return AllRulesResult(
            case_id=case.case_id,
            total_rules=len(results),
            passed=passed,
            failed=failed,
            unknown=unknown,
            results=results,
            execution_time_ms=0.0,
        )

    def expected_rule_for_case(self, case: CaseData) -> Optional[str]:
        """Map an expected fault to one of the six required rule categories."""
        expected_text = self._join_text([case.expected_fault, case.concept])
        for rule_name, keywords in self.RULE_EXPECTATIONS:
            if any(keyword in expected_text for keyword in keywords):
                return rule_name
        return None

    def evaluate_rule_support(
        self,
        expected_rule: Optional[str],
        rule_results: Dict[str, Any],
    ) -> tuple[str, Optional[bool], str]:
        """Evaluate whether rule evidence supports the expected fault category."""
        if not expected_rule:
            return "NOT_EVALUABLE", None, "Expected fault is outside the six deterministic checks"

        results = rule_results.get("results", []) if isinstance(rule_results, dict) else []
        expected_result = next(
            (result for result in results if result.get("rule_name") == expected_rule),
            None,
        )
        if not expected_result:
            return "UNKNOWN", None, f"No result found for {expected_rule}"

        status = str(expected_result.get("status", "UNKNOWN"))
        evidence = str(expected_result.get("evidence", ""))
        if status == RuleCheckStatus.FAIL.value:
            return status, True, evidence
        if status == RuleCheckStatus.PASS.value:
            return status, False, evidence
        return status, None, evidence

    def write_results_csv(self, results: List[EvaluationResult], path: Path) -> None:
        """Write per-case evaluation rows to CSV."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=self.CSV_COLUMNS)
            writer.writeheader()
            for result in results:
                writer.writerow(result.to_dict())

    def write_summary(self, metrics: EvaluationMetrics, path: Path) -> None:
        """Write summary metrics to JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as file:
            json.dump(metrics.to_dict(), file, indent=2, ensure_ascii=True)

    def write_ai_outputs(self, outputs: List[Dict[str, Any]], path: Path) -> None:
        """Write AI diagnoses, rule evidence, retrieval, and reconciliation outputs."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as file:
            json.dump(outputs, file, indent=2, ensure_ascii=True)

    def _ai_is_correct(
        self,
        case: CaseData,
        diagnosis: Dict[str, Any],
        match_score: float,
    ) -> bool:
        concept_matches = str(diagnosis.get("concept", "")).lower() == case.concept.lower()
        strong_fault_overlap = match_score >= 0.32
        layer_text = str(diagnosis.get("osi_layer", "")).lower()
        layer_matches = case.osi_layer.lower() in layer_text or layer_text in case.osi_layer.lower()
        return concept_matches and (strong_fault_overlap or layer_matches)

    def _ai_human_agreement(
        self,
        review: Optional[HumanReviewRecord],
        ai_diagnosis: str,
    ) -> Optional[bool]:
        if not review:
            return None
        if review.human_decision == ReviewDecision.ACCEPT:
            return True
        if review.human_decision in {ReviewDecision.EDIT, ReviewDecision.REJECT}:
            return False
        return None

    def _latest_reviews_by_case(self, review_store_path: str) -> Dict[str, HumanReviewRecord]:
        reviewer = HumanReviewer(review_store_path=review_store_path)
        latest = {}
        for record in reviewer.load_reviews():
            latest[record.case_id] = record
        return latest

    def _match_score(self, expected: str, actual: str) -> float:
        expected_tokens = self._tokens(expected)
        actual_tokens = self._tokens(actual)
        if not expected_tokens or not actual_tokens:
            return 0.0
        return len(expected_tokens & actual_tokens) / len(expected_tokens)

    def _tokens(self, text: str) -> Set[str]:
        stop_words = {
            "the",
            "and",
            "for",
            "with",
            "not",
            "configured",
            "between",
            "network",
            "traffic",
            "likely",
        }
        return {
            token
            for token in re.findall(r"[a-z0-9]+", text.lower())
            if len(token) > 2 and token not in stop_words
        }

    def _join_text(self, parts: Iterable[Any]) -> str:
        return " ".join(str(part).lower() for part in parts if part)

    def _to_dict(self, value: Any) -> Dict[str, Any]:
        if value is None:
            return {}
        if hasattr(value, "model_dump"):
            return value.model_dump()
        if hasattr(value, "to_dict"):
            return value.to_dict()
        if isinstance(value, dict):
            return value
        raise TypeError("Expected dict or object with to_dict()/model_dump()")
