"""
Phase 6 Example - Evidence Reconciliation

Demonstrates:
case evidence + RAG context + rule results -> AI diagnosis -> reconciliation.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ai import MockLLMClient, StructuredDiagnoser
from rag import CaseIngestor, CaseRetriever
from rag.embedder import MockEmbedder
from reconciliation import EvidenceReconciler
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def build_rule_results(case_id: str) -> AllRulesResult:
    results = [
        RuleResult(
            rule_name="interface_down_check",
            status=RuleCheckStatus.FAIL,
            evidence="show interfaces Gi0/0 reports administratively down",
            severity="Critical",
        ),
        RuleResult(
            rule_name="missing_route_check",
            status=RuleCheckStatus.UNKNOWN,
            evidence="No destination network was supplied for route validation",
            severity="Medium",
        ),
    ]
    return AllRulesResult(
        case_id=case_id,
        total_rules=len(results),
        passed=0,
        failed=1,
        unknown=1,
        results=results,
        execution_time_ms=1.3,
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

    print("\nNetSage AI - Phase 6 Reconciliation Example")
    print("=" * 70)
    print(f"Case: {current_case.case_id}")
    print(f"AI root cause: {diagnosis.root_cause}")
    print(f"Original confidence: {diagnosis.confidence}")
    print(f"Reconciled status: {reconciliation.agreement_status.value}")
    print(f"Reconciled confidence: {reconciliation.reconciled_confidence}")
    print(f"Review reason: {reconciliation.review_reason}")

    print("\nReconciliation JSON:")
    print(json.dumps(reconciliation.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
