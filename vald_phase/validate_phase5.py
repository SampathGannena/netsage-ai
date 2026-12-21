"""
Phase 5 Validation Script - Structured LLM Diagnosis

Validates:
1. Diagnosis prompt exists and includes required contract fields
2. Pydantic schema accepts valid JSON and rejects unsafe JSON
3. Parser extracts JSON from common LLM response formats
4. StructuredDiagnoser builds prompts without leaking expected answers
5. Mock LLM returns schema-valid diagnosis JSON
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

from ai import DiagnosisResponse, MockLLMClient, StructuredDiagnoser, parse_diagnosis_json
from ai.parser import DiagnosisParseError
from rag import CaseIngestor, CaseRetriever
from rag.embedder import MockEmbedder
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def test_prompt_file():
    print("\nTEST 1: Diagnosis prompt file")
    prompt_path = Path("prompts/diagnose_prompt.md")
    text = prompt_path.read_text(encoding="utf-8")

    required_fields = [
        "root_cause",
        "confidence",
        "evidence",
        "next_command",
        "fix_steps",
        "requires_human_review",
    ]
    for field in required_fields:
        assert field in text, f"Missing prompt field: {field}"

    assert text.count("Worked Example") >= 3, "Prompt should include 2-3 worked examples"
    print("PASS: Prompt contains schema and worked examples")


def test_schema_validation():
    print("\nTEST 2: Diagnosis schema validation")
    valid = DiagnosisResponse(
        root_cause="Missing route",
        confidence=0.82,
        osi_layer="Layer 3",
        concept="Routing",
        severity="High",
        evidence=["show ip route lacks destination network"],
        next_command="show ip route",
        fix_steps=["Human reviewer verifies next hop before route change"],
        alternative_causes=["ACL blocking traffic"],
        requires_human_review=True,
    )
    assert valid.requires_human_review is True

    unsafe = {
        "root_cause": "Missing route",
        "confidence": 1.2,
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "High",
        "evidence": ["evidence"],
        "next_command": "show ip route",
        "fix_steps": ["fix"],
        "alternative_causes": [],
        "requires_human_review": False,
    }

    try:
        DiagnosisResponse.model_validate(unsafe)
    except Exception:
        print("PASS: Invalid confidence and missing human-review requirement rejected")
        return

    raise AssertionError("Unsafe diagnosis should have failed validation")


def test_parser():
    print("\nTEST 3: LLM JSON parser")
    raw = """
    Here is the diagnosis:
    ```json
    {
      "root_cause": "Router interface is down",
      "confidence": 0.76,
      "osi_layer": "Layer 3",
      "concept": "Gateway",
      "severity": "Critical",
      "evidence": ["show interfaces reports administratively down"],
      "next_command": "show interfaces Gi0/0",
      "fix_steps": ["Human reviewer confirms before no shutdown"],
      "alternative_causes": ["Cable or hardware issue"],
      "requires_human_review": true
    }
    ```
    """
    diagnosis = parse_diagnosis_json(raw)
    assert diagnosis.root_cause == "Router interface is down"

    try:
        parse_diagnosis_json("not json")
    except DiagnosisParseError:
        print("PASS: Parser extracts valid JSON and rejects missing JSON")
        return

    raise AssertionError("Parser should reject responses with no JSON object")


def _sample_rule_results() -> AllRulesResult:
    results = [
        RuleResult(
            rule_name="interface_down_check",
            status=RuleCheckStatus.FAIL,
            evidence="Gi0/0 is administratively down",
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
        case_id="C005",
        total_rules=2,
        passed=0,
        failed=1,
        unknown=1,
        results=results,
        execution_time_ms=1.0,
    )


def test_prompt_no_expected_answer_leak():
    print("\nTEST 4: Prompt answer-leak protection")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(c for c in cases if c.case_id == "C005")
    diagnoser = StructuredDiagnoser(llm_client=MockLLMClient())
    prompt = diagnoser.build_prompt(case, rule_results=_sample_rule_results())

    assert case.expected_fault not in prompt, "Current expected fault leaked into prompt"
    assert case.expected_fix not in prompt, "Current expected fix leaked into prompt"
    assert case.symptom in prompt
    assert case.show_outputs in prompt
    print("PASS: Prompt includes current evidence but not expected answer fields")


def test_mock_diagnosis_with_rag_context():
    print("\nTEST 5: Mock LLM diagnosis with RAG context")
    cases = CaseIngestor.load_cases("data/cases.csv")
    case = next(c for c in cases if c.case_id == "C005")

    embedder = MockEmbedder(dimension=384)
    retriever = CaseRetriever(embedder, cases)
    retrieval = retriever.retrieve(case.symptom, k=3, threshold=0.0)

    diagnoser = StructuredDiagnoser(llm_client=MockLLMClient())
    diagnosis = diagnoser.diagnose(
        current_case=case,
        retrieval_result=retrieval,
        rule_results=_sample_rule_results(),
    )

    assert diagnosis.requires_human_review is True
    assert 0.0 <= diagnosis.confidence <= 1.0
    assert diagnosis.evidence
    assert diagnosis.fix_steps
    print(f"PASS: Diagnosis valid ({diagnosis.root_cause}, confidence={diagnosis.confidence})")


def main():
    print("=" * 70)
    print("NetSage AI - PHASE 5 VALIDATION")
    print("Structured LLM Diagnosis")
    print("=" * 70)

    try:
        test_prompt_file()
        test_schema_validation()
        test_parser()
        test_prompt_no_expected_answer_leak()
        test_mock_diagnosis_with_rag_context()
    except Exception as exc:
        print(f"\nVALIDATION FAILED: {exc}")
        import traceback

        traceback.print_exc()
        return 1

    print("\n" + "=" * 70)
    print("PHASE 5 VALIDATION SUMMARY")
    print("Tests Passed: 5/5")
    print("Status: COMPLETE")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
