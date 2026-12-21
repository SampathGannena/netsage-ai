"""
Phase 8 Validation Script - Evaluation

Validates:
1. Evaluator compares expected fault vs AI diagnosis
2. Rule-check support is scored against expected rule category
3. Human review agreement metrics are calculated
4. All 30 cases can be evaluated end to end
5. Required output files are written
"""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).parent / "src"))

from ai import DiagnosisResponse
from evaluation import Evaluator
from rag import CaseIngestor
from review import HumanReviewer
from rules.models import RuleCheckStatus, RuleResult, AllRulesResult


def sample_diagnosis(root_cause="Missing default route in routing table", concept="Routing"):
    return DiagnosisResponse(
        root_cause=root_cause,
        confidence=0.84,
        osi_layer="Layer 3",
        concept=concept,
        severity="High",
        evidence=["show ip route has no default route"],
        next_command="show ip route",
        fix_steps=["Human reviewer verifies next hop before adding route"],
        alternative_causes=["ACL blocking traffic"],
        requires_human_review=True,
    )


def sample_rule_results(case_id: str) -> AllRulesResult:
    result = RuleResult(
        rule_name="missing_route_check",
        status=RuleCheckStatus.FAIL,
        evidence="Current evidence says no default route",
        severity="High",
    )
    return AllRulesResult(
        case_id=case_id,
        total_rules=1,
        passed=0,
        failed=1,
        unknown=0,
        results=[result],
        execution_time_ms=1.0,
    )


def test_expected_vs_ai():
    print("\nTEST 1: Expected fault vs AI diagnosis")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(item for item in cases if item.case_id == "C016")
    evaluator = Evaluator()
    result = evaluator.evaluate_case(
        case=case,
        diagnosis=sample_diagnosis(),
        rule_results=sample_rule_results(case.case_id),
    )

    assert result.ai_correct is True
    assert result.ai_match_score > 0
    assert "show ip route" in result.evidence_preserved
    print("PASS: AI diagnosis is scored against expected fault")


def test_rule_support():
    print("\nTEST 2: Rule-check accuracy support")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(item for item in cases if item.case_id == "C016")
    evaluator = Evaluator()
    expected_rule = evaluator.expected_rule_for_case(case)
    status, supports, evidence = evaluator.evaluate_rule_support(
        expected_rule,
        sample_rule_results(case.case_id).to_dict(),
    )

    assert expected_rule == "missing_route_check"
    assert status == "FAIL"
    assert supports is True
    assert "no default route" in evidence
    print("PASS: Rule support is matched to expected rule")


def test_human_review_metrics():
    print("\nTEST 3: Human review metrics")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(item for item in cases if item.case_id == "C016")

    with TemporaryDirectory() as temp_dir:
        review_path = Path(temp_dir) / "human_reviews.jsonl"
        reviewer = HumanReviewer(review_store_path=str(review_path))
        review = reviewer.accept(sample_diagnosis(), case_id=case.case_id)

        evaluator = Evaluator()
        row = evaluator.evaluate_case(
            case=case,
            diagnosis=sample_diagnosis(),
            rule_results=sample_rule_results(case.case_id),
            review=review,
        )
        metrics = evaluator.calculate_metrics([row])

        assert row.ai_human_agreement is True
        assert metrics.reviewed_cases == 1
        assert metrics.accepted_count == 1
        assert metrics.ai_human_agreement_rate == 1.0
        print("PASS: Human review counts and agreement rate are calculated")


def test_all_30_cases_and_outputs():
    print("\nTEST 4: All 30 case evaluation and output files")
    cases = CaseIngestor.load_cases("data/cases.csv")

    with TemporaryDirectory() as temp_dir:
        output_dir = Path(temp_dir) / "outputs"
        results, metrics = Evaluator().run_mock_evaluation(
            cases=cases,
            review_store_path=str(Path(temp_dir) / "human_reviews.jsonl"),
            output_dir=str(output_dir),
        )

        assert len(results) == 30
        assert metrics.total_cases == 30
        assert (output_dir / "ai_diagnoses.json").exists()
        assert (output_dir / "evaluation_results.csv").exists()
        assert (output_dir / "evaluation_summary.json").exists()

        summary = json.loads((output_dir / "evaluation_summary.json").read_text(encoding="utf-8"))
        assert summary["total_cases"] == 30
        print("PASS: Evaluated all 30 cases and wrote outputs")


def test_metrics_required_fields():
    print("\nTEST 5: Required metric fields")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(item for item in cases if item.case_id == "C016")
    evaluator = Evaluator()
    row = evaluator.evaluate_case(
        case=case,
        diagnosis=sample_diagnosis(),
        rule_results=sample_rule_results(case.case_id),
    )
    metrics = evaluator.calculate_metrics([row])
    data = metrics.to_dict()

    required = [
        "total_cases",
        "correct_ai_diagnoses",
        "incorrect_ai_diagnoses",
        "ai_accuracy",
        "rule_check_accuracy",
        "ai_human_agreement_rate",
        "accepted_count",
        "edited_count",
        "rejected_count",
        "average_confidence",
    ]
    for field in required:
        assert field in data, f"Missing metric: {field}"
    print("PASS: Summary contains blueprint-required metrics")


def main():
    print("=" * 70)
    print("NetSage AI - PHASE 8 VALIDATION")
    print("Evaluation")
    print("=" * 70)

    try:
        test_expected_vs_ai()
        test_rule_support()
        test_human_review_metrics()
        test_all_30_cases_and_outputs()
        test_metrics_required_fields()
    except Exception as exc:
        print(f"\nVALIDATION FAILED: {exc}")
        import traceback

        traceback.print_exc()
        return 1

    print("\n" + "=" * 70)
    print("PHASE 8 VALIDATION SUMMARY")
    print("Tests Passed: 5/5")
    print("Status: COMPLETE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
