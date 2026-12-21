import json
import sys
import warnings
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai.diagnoser import StructuredDiagnoser
from ai.parser import DiagnosisParseError
from rag.diagnosis_logging import (
    DiagnosisRunLogger,
    redact_sensitive_data,
    redact_sensitive_text,
)
from review.reviewer import HumanReviewer


def test_redaction_masks_credentials_hashes_and_snmp_communities():
    text = "\n".join(
        [
            "enable secret 5 $1$salt$hashed-value",
            "username netadmin privilege 15 secret 9 password-hash",
            "snmp-server community private-community RO",
            "password cisco-plaintext",
            "password=plain-text-password",
            "Authorization: Bearer bearer-token-value",
            "show ip route",
        ]
    )

    redacted = redact_sensitive_text(text)

    for sensitive_value in (
        "$1$salt$hashed-value",
        "netadmin",
        "password-hash",
        "private-community",
        "cisco-plaintext",
        "plain-text-password",
        "bearer-token-value",
    ):
        assert sensitive_value not in redacted
    assert "show ip route" in redacted


def test_recursive_redaction_and_jsonl_appends_preserve_prior_records(tmp_path):
    log_path = tmp_path / "logs" / "diagnoses.jsonl"
    logger = DiagnosisRunLogger(log_path)
    first = {
        "request_id": "request-1",
        "queries": ["password=first-secret"],
        "parsed_output": {
            "root_cause": "Bad route",
            "credentials": {"api_key": "do-not-log-this"},
        },
    }

    assert logger.append_safely(first)
    assert logger.append_safely({"request_id": "request-2", "is_mock_llm": True})

    records = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
    ]
    serialized = log_path.read_text(encoding="utf-8")
    assert [record["request_id"] for record in records] == [
        "request-1",
        "request-2",
    ]
    assert records[0]["parsed_output"]["credentials"] == "[REDACTED]"
    assert "first-secret" not in serialized
    assert "do-not-log-this" not in serialized


def test_jsonl_write_failure_warns_and_does_not_raise(tmp_path):
    invalid_path = tmp_path / "is-a-directory"
    invalid_path.mkdir()
    logger = DiagnosisRunLogger(invalid_path)

    with pytest.warns(RuntimeWarning, match="diagnosis will continue"):
        assert not logger.append_safely({"request_id": "request-failure"})


def test_diagnoser_records_mock_status_and_invalid_output():
    diagnoser = StructuredDiagnoser()
    case = {
        "case_id": "C001",
        "symptom": "Host cannot reach gateway",
        "topology_note": "PC to switch to router",
        "show_outputs": "show ip interface brief",
    }

    diagnosis = diagnoser.diagnose(case)
    assert diagnosis.requires_human_review
    assert diagnoser.last_run["is_mock_llm"] is True
    assert diagnoser.last_run["failure_analysis_eligible"] is False
    assert diagnoser.last_run["llm_provider"] == "mock"
    assert diagnoser.last_run["validation_status"] == "valid"
    assert diagnoser.last_run["prompt_hash"]
    assert diagnoser.last_run["prompt_version"]

    class InvalidLLM:
        model = "test-invalid"

        def generate(self, prompt, system_prompt):
            return "not valid JSON"

    invalid_diagnoser = StructuredDiagnoser(InvalidLLM())
    with pytest.raises(DiagnosisParseError):
        invalid_diagnoser.diagnose(case)
    assert invalid_diagnoser.last_run["validation_status"] == "invalid"
    assert invalid_diagnoser.last_run["failure_analysis_eligible"] is True
    assert invalid_diagnoser.last_run["raw_output"] == "not valid JSON"
    assert invalid_diagnoser.last_run["errors"]


def test_review_verdicts_and_corrections_are_linked_and_redacted(tmp_path):
    reviewer = HumanReviewer(
        review_store_path=str(tmp_path / "reviews.jsonl"),
        responsible_ai_log_path=str(tmp_path / "responsible.csv"),
    )
    diagnosis = {
        "case_id": "C001",
        "root_cause": "Evidence showed password=secret-in-diagnosis",
        "confidence": 0.8,
        "evidence": ["snmp-server community private-value RO"],
    }
    reconciliation = {"case_id": "C001"}

    reviewer.accept(
        diagnosis,
        reconciliation,
        case_id="C001",
        request_id="request-accept",
    )
    reviewer.edit(
        diagnosis,
        human_correction="Use the correct route; password=secret-in-correction",
        correction_reason="The evidence did not match the initial conclusion.",
        final_diagnosis="Corrected route diagnosis",
        reconciliation=reconciliation,
        case_id="C001",
        request_id="request-edit",
    )
    reviewer.reject(
        diagnosis,
        correction_reason="The output is unsupported.",
        human_correction="Do not apply this fix.",
        reconciliation=reconciliation,
        case_id="C001",
        request_id="request-reject",
    )

    content = (tmp_path / "reviews.jsonl").read_text(encoding="utf-8")
    records = [json.loads(line) for line in content.splitlines()]
    assert [record["request_id"] for record in records] == [
        "request-accept",
        "request-edit",
        "request-reject",
    ]
    assert [record["human_decision"] for record in records] == [
        "ACCEPT",
        "EDIT",
        "REJECT",
    ]
    assert "secret-in-diagnosis" not in content
    assert "private-value" not in content
    assert "secret-in-correction" not in content
