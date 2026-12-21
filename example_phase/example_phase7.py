"""
Phase 7 Example - Human Review

Demonstrates:
case evidence + RAG + rules -> AI diagnosis -> reconciliation -> human review.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ai import MockLLMClient, StructuredDiagnoser
from rag import CaseIngestor, CaseRetriever
from rag.embedder import MockEmbedder
from reconciliation import EvidenceReconciler
from review import HumanReviewer
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def build_rule_results(case_id: str) -> AllRulesResult:
    results = [
        RuleResult(
            rule_name="interface_down_check",
            status=RuleCheckStatus.FAIL,
            evidence="show interfaces Gi0/0 reports administratively down",
            severity="Critical",
        )
    ]
    return AllRulesResult(
        case_id=case_id,
        total_rules=len(results),
        passed=0,
        failed=1,
        unknown=0,
        results=results,
        execution_time_ms=1.0,
    )


def main():
    cases = CaseIngestor.load_cases("data/cases.csv")
    current_case = next(case for case in cases if case.case_id == "C005")

    retriever = CaseRetriever(MockEmbedder(dimension=384), cases)
    retrieval = retriever.retrieve(current_case.symptom, k=3, threshold=0.0)
    rule_results = build_rule_results(current_case.case_id)

    diagnosis = StructuredDiagnoser(MockLLMClient()).diagnose(
        current_case=current_case,
        retrieval_result=retrieval,
        rule_results=rule_results,
    )
    reconciliation = EvidenceReconciler().reconcile(
        diagnosis=diagnosis,
        rule_results=rule_results,
        retrieval_result=retrieval,
    )

    reviewer = HumanReviewer()
    review_record = reviewer.accept(
        diagnosis=diagnosis,
        reconciliation=reconciliation,
        reviewer="demo-reviewer",
        notes="Accepted for demo after checking cited interface evidence.",
    )

    print("\nNetSage AI - Phase 7 Human Review Example")
    print("=" * 70)
    print(f"Case: {review_record.case_id}")
    print(f"AI diagnosis: {review_record.ai_diagnosis}")
    print(f"Human decision: {review_record.human_decision.value}")
    print(f"Approved for fix display: {review_record.approved_for_fix}")
    print(f"Saved review store: {reviewer.review_store_path}")
    print("\nReview JSON:")
    print(json.dumps(review_record.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
