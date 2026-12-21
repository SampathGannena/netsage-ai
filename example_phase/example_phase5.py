"""
Phase 5 Example - Structured LLM Diagnosis

Runs the diagnosis flow with the offline MockLLMClient:
case evidence + RAG context + rule results -> valid JSON diagnosis.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ai import MockLLMClient, StructuredDiagnoser
from rag import CaseIngestor, CaseRetriever
from rag.embedder import MockEmbedder
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def build_demo_rule_results(case_id: str) -> AllRulesResult:
    results = [
        RuleResult(
            rule_name="interface_down_check",
            status=RuleCheckStatus.FAIL,
            evidence="show interfaces Gi0/0 reports administratively down",
            severity="Critical",
        ),
        RuleResult(
            rule_name="gateway_mismatch_check",
            status=RuleCheckStatus.UNKNOWN,
            evidence="Host gateway configuration was not supplied",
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
        execution_time_ms=1.2,
    )


def main():
    cases = CaseIngestor.load_cases("data/cases.csv")
    current_case = next(case for case in cases if case.case_id == "C005")

    embedder = MockEmbedder(dimension=384)
    retriever = CaseRetriever(embedder, cases)
    retrieval = retriever.retrieve(current_case.symptom, k=3, threshold=0.0)
    rule_results = build_demo_rule_results(current_case.case_id)

    diagnoser = StructuredDiagnoser(llm_client=MockLLMClient())
    diagnosis = diagnoser.diagnose(current_case, retrieval, rule_results)

    print("\nNetSage AI - Phase 5 Diagnosis Example")
    print("=" * 70)
    print(f"Case: {current_case.case_id}")
    print(f"Symptom: {current_case.symptom}")
    print("\nRetrieved context:")
    for item in retrieval.retrieved_cases:
        print(f"  {item.rank}. {item.case.case_id} - {item.case.expected_fault}")

    print("\nValidated diagnosis JSON:")
    print(json.dumps(diagnosis.model_dump(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
