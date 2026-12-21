"""
Phase 7 Validation Script - Human Review

Validates:
1. ACCEPT stores the original AI diagnosis as the final diagnosis
2. EDIT requires correction details and writes responsible_ai_log.csv
3. REJECT requires a reason and does not approve a fix
4. Review statistics support later evaluation/dashboard phases
5. End-to-end Phase 5 -> Phase 6 -> Phase 7 workflow
"""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).parent / "src"))

from ai import DiagnosisResponse, MockLLMClient, StructuredDiagnoser
from rag import CaseIngestor, CaseRetriever
from rag.embedder import MockEmbedder
from reconciliation import EvidenceReconciler
from review import HumanReviewer, ReviewDecision, ReviewValidationError
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def sample_diagnosis(**overrides):
    payload = {
        "root_cause": "Missing route to remote server network",
        "confidence": 0.84,
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "High",
        "evidence": ["show ip route does not include the destination network"],
        "next_command": "show ip route",
        "fix_steps": ["Human reviewer verifies next hop before adding the route"],
        "alternative_causes": ["ACL blocking traffic"],
        "requires_human_review": True,
    }
    payload.update(overrides)
    return DiagnosisResponse.model_validate(payload)


def reviewer_for(temp_dir: str) -> HumanReviewer:
    return HumanReviewer(
        review_store_path=str(Path(temp_dir) / "human_reviews.jsonl"),
        responsible_ai_log_path=str(Path(temp_dir) / "responsible_ai_log.csv"),
    )


def sample_rules(case_id: str) -> AllRulesResult:
    result = RuleResult(
        rule_name="interface_down_check",
        status=RuleCheckStatus.FAIL,
        evidence="Gi0/0 is administratively down",
        severity="Critical",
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


def test_accept():
    print("\nTEST 1: ACCEPT review")
    with TemporaryDirectory() as temp_dir:
        reviewer = reviewer_for(temp_dir)
        diagnosis = sample_diagnosis()
        record = reviewer.accept(diagnosis, case_id="C001", reviewer="instructor")

        assert record.human_decision == ReviewDecision.ACCEPT
        assert record.final_diagnosis_summary == diagnosis.root_cause
        assert record.approved_for_fix is True
        assert reviewer.load_reviews()[0].case_id == "C001"
        assert not (Path(temp_dir) / "responsible_ai_log.csv").exists()
        print("PASS: ACCEPT preserves AI diagnosis and does not log a correction")


def test_edit():
    print("\nTEST 2: EDIT review")
    with TemporaryDirectory() as temp_dir:
        reviewer = reviewer_for(temp_dir)
        record = reviewer.edit(
            diagnosis=sample_diagnosis(root_cause="DNS failure"),
            case_id="C002",
            human_correction="AI blamed DNS, but rule evidence shows routing.",
            correction_reason="show ip route lacks the destination network",
            final_diagnosis={
                "root_cause": "Missing route to remote server network",
                "confidence": 0.9,
            },
            reviewer="instructor",
        )

        log_path = Path(temp_dir) / "responsible_ai_log.csv"
        assert record.human_decision == ReviewDecision.EDIT
        assert record.approved_for_fix is True
        assert log_path.exists()
        assert "AI blamed DNS" in log_path.read_text(encoding="utf-8")

        try:
            reviewer.edit(
                diagnosis=sample_diagnosis(),
                case_id="C003",
                human_correction="",
                correction_reason="missing correction",
                final_diagnosis="Corrected diagnosis",
            )
        except ReviewValidationError:
            print("PASS: EDIT saves correction log and rejects incomplete edit")
            return

        raise AssertionError("Incomplete EDIT should fail")


def test_reject():
    print("\nTEST 3: REJECT review")
    with TemporaryDirectory() as temp_dir:
        reviewer = reviewer_for(temp_dir)
        record = reviewer.reject(
            diagnosis=sample_diagnosis(root_cause="ACL blocks traffic"),
            case_id="C004",
            human_correction="Do not accept until interface status is checked.",
            correction_reason="The diagnosis suggests a fix before enough evidence exists.",
        )

        assert record.human_decision == ReviewDecision.REJECT
        assert record.approved_for_fix is False
        assert record.final_diagnosis["status"] == "REJECTED"
        assert (Path(temp_dir) / "responsible_ai_log.csv").exists()
        print("PASS: REJECT records reason and blocks fix approval")


def test_statistics():
    print("\nTEST 4: Review statistics")
    with TemporaryDirectory() as temp_dir:
        reviewer = reviewer_for(temp_dir)
        reviewer.accept(sample_diagnosis(), case_id="C001")
        reviewer.edit(
            sample_diagnosis(root_cause="DNS failure"),
            case_id="C002",
            human_correction="Corrected to routing.",
            correction_reason="Route is missing.",
            final_diagnosis="Missing route",
        )
        reviewer.reject(
            sample_diagnosis(root_cause="ACL blocks traffic"),
            case_id="C003",
            correction_reason="No ACL output supplied.",
        )

        stats = reviewer.get_statistics()
        assert stats["total_reviews"] == 3
        assert stats["accepted"] == 1
        assert stats["edited"] == 1
        assert stats["rejected"] == 1
        assert stats["human_corrected"] == 2
        assert stats["approved_for_fix"] == 2
        print("PASS: Statistics include accept/edit/reject counts")


def test_end_to_end_phase5_6_7():
    print("\nTEST 5: Phase 5 -> Phase 6 -> Phase 7")
    with TemporaryDirectory() as temp_dir:
        cases = CaseIngestor.load_cases("data/cases.csv")
        case = next(item for item in cases if item.case_id == "C005")
        retriever = CaseRetriever(MockEmbedder(dimension=384), cases)
        retrieval = retriever.retrieve(case.symptom, k=3, threshold=0.0)
        rules = sample_rules(case.case_id)

        diagnosis = StructuredDiagnoser(MockLLMClient()).diagnose(
            current_case=case,
            retrieval_result=retrieval,
            rule_results=rules,
        )
        reconciliation = EvidenceReconciler().reconcile(diagnosis, rules, retrieval)
        review = reviewer_for(temp_dir).accept(
            diagnosis,
            reconciliation,
            reviewer="demo-reviewer",
        )

        assert review.case_id == "C005"
        assert review.original_ai_diagnosis["root_cause"] == diagnosis.root_cause
        assert review.reconciliation["agreement_status"] == reconciliation.agreement_status.value
        assert review.approved_for_fix is True
        print("PASS: Complete reviewed diagnosis is saved separately from AI output")


def main():
    print("=" * 70)
    print("NetSage AI - PHASE 7 VALIDATION")
    print("Human Review")
    print("=" * 70)

    try:
        test_accept()
        test_edit()
        test_reject()
        test_statistics()
        test_end_to_end_phase5_6_7()
    except Exception as exc:
        print(f"\nVALIDATION FAILED: {exc}")
        import traceback

        traceback.print_exc()
        return 1

    print("\n" + "=" * 70)
    print("PHASE 7 VALIDATION SUMMARY")
    print("Tests Passed: 5/5")
    print("Status: COMPLETE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
