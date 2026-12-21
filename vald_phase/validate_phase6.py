"""
Phase 6 Validation Script - Evidence Reconciliation

Validates:
1. Agreement when AI and failed rule identify the same cause
2. Partial agreement when AI is in a related layer/concept
3. Conflict when AI ignores failed deterministic rule evidence
4. Insufficient evidence when rules are unknown and confidence is low
5. End-to-end Phase 5 diagnosis -> Phase 6 reconciliation
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from ai import DiagnosisResponse, MockLLMClient, StructuredDiagnoser
from rag import CaseIngestor, CaseRetriever
from rag.embedder import MockEmbedder
from reconciliation import AgreementStatus, EvidenceReconciler
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def rules(case_id, rule_statuses):
    results = [
        RuleResult(
            rule_name=name,
            status=status,
            evidence=evidence,
            severity=severity,
        )
        for name, status, evidence, severity in rule_statuses
    ]
    return AllRulesResult(
        case_id=case_id,
        total_rules=len(results),
        passed=sum(1 for result in results if result.status == RuleCheckStatus.PASS),
        failed=sum(1 for result in results if result.status == RuleCheckStatus.FAIL),
        unknown=sum(1 for result in results if result.status == RuleCheckStatus.UNKNOWN),
        results=results,
        execution_time_ms=1.0,
    )


def diagnosis(**overrides):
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


def test_agreement():
    print("\nTEST 1: Agreement")
    rule_results = rules(
        "C001",
        [
            (
                "missing_route_check",
                RuleCheckStatus.FAIL,
                "No route found for 192.168.30.0/24",
                "High",
            )
        ],
    )
    result = EvidenceReconciler().reconcile(diagnosis(), rule_results)
    assert result.agreement_status == AgreementStatus.AGREEMENT
    assert "missing_route_check" in result.supporting_rules
    assert result.reconciled_confidence > result.original_confidence
    assert result.requires_human_review is True
    print("PASS: Missing-route rule supports routing diagnosis")


def test_partial():
    print("\nTEST 2: Partial agreement")
    rule_results = rules(
        "C002",
        [
            (
                "gateway_mismatch_check",
                RuleCheckStatus.FAIL,
                "Default gateway is outside host subnet",
                "High",
            )
        ],
    )
    ai = diagnosis(root_cause="Layer 3 reachability problem", concept="Routing")
    result = EvidenceReconciler().reconcile(ai, rule_results)
    assert result.agreement_status == AgreementStatus.PARTIAL
    assert "gateway_mismatch_check" in result.partial_rules
    assert result.reconciled_confidence <= 0.72
    print("PASS: Related Layer 3 diagnosis is partial, not exact")


def test_conflict():
    print("\nTEST 3: Conflict")
    rule_results = rules(
        "C003",
        [
            (
                "gateway_mismatch_check",
                RuleCheckStatus.FAIL,
                "Default gateway is outside host subnet",
                "High",
            )
        ],
    )
    ai = diagnosis(
        root_cause="DNS server record is missing",
        concept="DNS",
        osi_layer="Layer 7",
        evidence=["nslookup failed"],
        next_command="show running-config | include name-server",
    )
    result = EvidenceReconciler().reconcile(ai, rule_results)
    assert result.agreement_status == AgreementStatus.CONFLICT
    assert "gateway_mismatch_check" in result.conflicting_rules
    assert result.reconciled_confidence <= 0.45
    print("PASS: Failed gateway rule conflicts with DNS diagnosis")


def test_insufficient_evidence():
    print("\nTEST 4: Insufficient evidence")
    rule_results = rules(
        "C004",
        [
            (
                "missing_vlan_check",
                RuleCheckStatus.UNKNOWN,
                "No show vlan brief output supplied",
                "Medium",
            )
        ],
    )
    ai = diagnosis(
        root_cause="Insufficient evidence for a confirmed diagnosis",
        confidence=0.4,
        concept="Unknown",
        osi_layer="Unknown",
        evidence=["No usable show-command output was supplied"],
    )
    result = EvidenceReconciler().reconcile(ai, rule_results)
    assert result.agreement_status == AgreementStatus.INSUFFICIENT_EVIDENCE
    assert "missing_vlan_check" in result.unknown_rules
    assert result.reconciled_confidence <= 0.5
    print("PASS: Unknown rules and low confidence require more evidence")


def test_end_to_end_phase5_to_phase6():
    print("\nTEST 5: Phase 5 -> Phase 6 integration")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(item for item in cases if item.case_id == "C005")
    retriever = CaseRetriever(MockEmbedder(dimension=384), cases)
    retrieval = retriever.retrieve(case.symptom, k=3, threshold=0.0)
    rule_results = rules(
        case.case_id,
        [
            (
                "interface_down_check",
                RuleCheckStatus.FAIL,
                "Gi0/0 is administratively down",
                "Critical",
            )
        ],
    )

    diagnosis_result = StructuredDiagnoser(MockLLMClient()).diagnose(
        current_case=case,
        retrieval_result=retrieval,
        rule_results=rule_results,
    )
    reconciled = EvidenceReconciler().reconcile(
        diagnosis_result,
        rule_results,
        retrieval,
    )

    assert reconciled.case_id == "C005"
    assert reconciled.agreement_status == AgreementStatus.AGREEMENT
    assert reconciled.requires_human_review is True
    assert reconciled.rule_matches
    print(f"PASS: End-to-end reconciliation is {reconciled.agreement_status.value}")


def main():
    print("=" * 70)
    print("NetSage AI - PHASE 6 VALIDATION")
    print("Evidence Reconciliation")
    print("=" * 70)

    try:
        test_agreement()
        test_partial()
        test_conflict()
        test_insufficient_evidence()
        test_end_to_end_phase5_to_phase6()
    except Exception as exc:
        print(f"\nVALIDATION FAILED: {exc}")
        import traceback

        traceback.print_exc()
        return 1

    print("\n" + "=" * 70)
    print("PHASE 6 VALIDATION SUMMARY")
    print("Tests Passed: 5/5")
    print("Status: COMPLETE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
