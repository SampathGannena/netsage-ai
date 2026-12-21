import json
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import dashboard


def _run(
    request_id,
    case_id,
    *,
    prompt="prompt-v1",
    index="index-v1",
    eligible=True,
    mock=False,
    auto_accept=False,
    validation="valid",
    chunks=None,
    parsed_output=None,
    errors=None,
    retrieval_latency=25.0,
    end_to_end_latency=80.0,
):
    return {
        "request_id": request_id,
        "timestamp": "2026-12-21T10:00:00+00:00",
        "case_id": case_id,
        "queries": [f"diagnose {case_id}"],
        "retrieval_mode": "hybrid",
        "config_flags": {"auto_accept": auto_accept},
        "retrieved_chunk_ids": (
            [{"chunk_id": f"chunk-{request_id}", "rank": 1}]
            if chunks is None
            else chunks
        ),
        "prompt_version": prompt,
        "index_version": index,
        "embedding_model": "all-MiniLM-L6-v2",
        "llm_provider": "groq" if not mock else "mock",
        "llm_model": "test-model" if not mock else "deterministic-mock",
        "is_mock_llm": mock,
        "failure_analysis_eligible": eligible,
        "parsed_output": parsed_output or {"root_cause": "test cause", "confidence": 0.6},
        "validation_status": validation,
        "errors": errors or [],
        "retrieval_latency_ms": retrieval_latency,
        "end_to_end_latency_ms": end_to_end_latency,
    }


def _review(request_id, decision, **updates):
    return {
        "request_id": request_id,
        "reviewed_at": "2026-12-21T10:01:00+00:00",
        "human_decision": decision,
        "human_correction": "",
        "correction_reason": "",
        "final_diagnosis": {"root_cause": "reviewed cause"},
        "notes": "",
        **updates,
    }


def _write_jsonl(path, records, trailing_text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "".join(json.dumps(record) + "\n" for record in records)
    path.write_text(content + trailing_text, encoding="utf-8")


@contextmanager
def _serve(runs_path, reviews_path):
    server = dashboard.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        dashboard.make_handler(runs_path, reviews_path),
    )
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _overview_inputs(tmp_path, secret):
    runs_path = tmp_path / "logs" / "diagnosis_runs.jsonl"
    reviews_path = tmp_path / "reviews" / "human_reviews.jsonl"
    runs = [
        _run(
            "live-edit",
            "C001",
            parsed_output={
                "root_cause": "test cause",
                "api_key": secret,
                "confidence": 0.7,
            },
        ),
        _run(
            "mock-accept",
            "C002",
            eligible=False,
            mock=True,
            auto_accept=True,
        ),
        _run(
            "live-pending",
            "C003",
            validation="invalid",
            chunks=[],
            errors=[{"message": "invalid output"}],
        ),
    ]
    reviews = [
        _review(
            "live-edit",
            "EDIT",
            correction_reason=f"review contains {secret}",
        ),
        _review("mock-accept", "ACCEPT"),
        _review("orphan-review", "REJECT"),
    ]
    _write_jsonl(runs_path, runs, trailing_text="{broken json\n")
    _write_jsonl(reviews_path, reviews)
    return runs_path, reviews_path


def test_root_serves_static_html_without_environment_secrets(
    tmp_path, monkeypatch
):
    secret = "dashboard-secret-sentinel"
    monkeypatch.setenv("GROQ_API_KEY", secret)
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_jsonl(runs_path, [])
    _write_jsonl(reviews_path, [])

    with _serve(runs_path, reviews_path) as base_url:
        with urlopen(base_url + "/") as response:
            page = response.read().decode("utf-8")

    assert "NetSage AI · Local Monitor" in page
    assert "/api/overview" in page
    assert secret not in page


def test_overview_uses_phase6_metrics_scanner_and_include_filter(
    tmp_path, monkeypatch
):
    secret = "dashboard-secret-sentinel"
    monkeypatch.setenv("GROQ_API_KEY", secret)
    runs_path, reviews_path = _overview_inputs(tmp_path, secret)
    scan_root = tmp_path / "scan"
    scan_root.mkdir()
    (scan_root / "case.txt").write_text(
        f"api_key={secret}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard, "SECRET_SCAN_TARGETS", (scan_root,))

    with _serve(runs_path, reviews_path) as base_url:
        with urlopen(base_url + "/api/overview") as response:
            default_payload = json.loads(response.read())
        query = urlencode({"include_ineligible": "true"})
        with urlopen(base_url + "/api/overview?" + query) as response:
            included_payload = json.loads(response.read())

    assert default_payload["funnel"]["total_runs"] == 3
    assert default_payload["funnel"]["filtered_ineligible"] == 1
    assert default_payload["funnel"]["eligible_runs"] == 2
    assert default_payload["funnel"]["evaluated_runs"] == 1
    assert default_payload["funnel"]["unreviewed_runs"] == 1
    assert default_payload["funnel"]["orphan_reviews"] == 2
    assert default_payload["verdict_rates"]["counts"]["EDIT"] == 1
    assert default_payload["failure_breakdown"]["counts"][
        "partial_diagnosis_edit"
    ] == 1
    assert default_payload["ingestion"]["valid_records"] == 6
    assert default_payload["ingestion"]["malformed_lines"] == 1
    assert (
        default_payload["latency_ms"]["estimated_non_retrieval_overhead"]["count"]
        == 2
    )
    assert default_payload["security_scan"] == {
        "status": "BLOCKED",
        "files_scanned": 1,
        "findings_count": 1,
        "scan_errors_count": 0,
    }
    assert len(default_payload["triage_cases"]) == 2
    assert included_payload["funnel"]["filtered_ineligible"] == 0
    assert included_payload["funnel"]["eligible_runs"] == 3
    assert included_payload["funnel"]["evaluated_runs"] == 2
    assert any(run["run_type"] == "MOCK" for run in default_payload["recent_runs"])
    assert any(run["run_type"] == "LIVE" for run in default_payload["recent_runs"])

    serialized = json.dumps([default_payload, included_payload])
    assert secret not in serialized
    assert "api_key" not in json.dumps(
        default_payload["triage_cases"][0]["parsed_output"]
    )


def test_regression_endpoint_returns_phase7_gate_and_case_transitions(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_jsonl(
        runs_path,
        [
            _run("base", "C001", prompt="baseline", index="idx-base"),
            _run("candidate", "C001", prompt="candidate", index="idx-candidate"),
        ],
    )
    _write_jsonl(
        reviews_path,
        [
            _review("base", "ACCEPT"),
            _review("candidate", "EDIT"),
        ],
    )
    query = urlencode(
        {
            "baseline_prompt": "baseline",
            "baseline_index": "idx-base",
            "candidate_prompt": "candidate",
            "candidate_index": "idx-candidate",
        }
    )

    with _serve(runs_path, reviews_path) as base_url:
        with urlopen(base_url + "/api/regression?" + query) as response:
            report = json.loads(response.read())

    assert report["overall_verdict"] in {"PASS", "WARN", "FAIL"}
    assert report["paired_case_transitions"]["regressions"][0]["case_id"] == "C001"
    assert any(gate["name"] == "acceptance_rate_drop" for gate in report["gates"])


def test_once_mode_validates_payload_and_exits_without_server(
    tmp_path, monkeypatch, capsys
):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_jsonl(runs_path, [])
    _write_jsonl(reviews_path, [])
    monkeypatch.setattr(dashboard, "SECRET_SCAN_TARGETS", ())

    result = dashboard.main(
        [
            "--once",
            "--runs-path",
            str(runs_path),
            "--reviews-path",
            str(reviews_path),
        ]
    )

    assert result == 0
    assert "Dashboard payload valid" in capsys.readouterr().out
