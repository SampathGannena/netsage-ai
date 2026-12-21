import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import regression_gate
from regression_gate import run_regression_gate


def _run(
    request_id,
    case_id,
    prompt,
    *,
    timestamp="2026-01-01T00:00:00+00:00",
    validation="valid",
    chunks=None,
    latency=20.0,
    confidence=0.7,
    eligible=True,
    mock=False,
    auto_accept=False,
):
    return {
        "request_id": request_id,
        "timestamp": timestamp,
        "case_id": case_id,
        "queries": [f"query-{request_id}"],
        "retrieval_mode": "hybrid",
        "config_flags": {"auto_accept": auto_accept},
        "retrieved_chunk_ids": (
            [{"chunk_id": f"chunk-{request_id}", "rank": 1}]
            if chunks is None
            else chunks
        ),
        "prompt_version": prompt,
        "index_version": "index-v1",
        "llm_model": "model-v1",
        "is_mock_llm": mock,
        "failure_analysis_eligible": eligible,
        "parsed_output": {"confidence": confidence},
        "validation_status": validation,
        "errors": [],
        "retrieval_latency_ms": latency / 2,
        "end_to_end_latency_ms": latency,
    }


def _review(request_id, verdict, *, reviewed_at="2026-01-02T00:00:00+00:00"):
    return {
        "request_id": request_id,
        "reviewed_at": reviewed_at,
        "human_decision": verdict,
        "human_correction": f"correction-{request_id}",
        "correction_reason": f"reason-{request_id}",
        "notes": f"notes-{request_id}",
    }


def _write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


def _write_inputs(tmp_path, runs, reviews):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_jsonl(runs_path, runs)
    _write_jsonl(reviews_path, reviews)
    return runs_path, reviews_path


def test_pairs_latest_evaluated_case_and_buckets_all_transitions(tmp_path):
    runs = [
        _run("base-c1-old", "C1", "baseline", timestamp="2026-01-01T00:00:00Z"),
        _run("base-c1-new", "C1", "baseline", timestamp="2026-01-02T00:00:00Z"),
        _run("base-c2", "C2", "baseline"),
        _run("base-c3", "C3", "baseline"),
        _run("base-c4", "C4", "baseline"),
        _run("base-c6", "C6", "baseline"),
        _run("base-c7", "C7", "baseline"),
        _run("candidate-c1", "C1", "candidate"),
        _run("candidate-c2", "C2", "candidate"),
        _run("candidate-c3", "C3", "candidate"),
        _run("candidate-c5", "C5", "candidate"),
        _run("candidate-c6", "C6", "candidate"),
        _run("candidate-c7", "C7", "candidate"),
    ]
    reviews = [
        _review("base-c1-old", "REJECT"),
        _review("base-c1-new", "ACCEPT"),
        _review("base-c2", "REJECT"),
        _review("base-c3", "EDIT"),
        _review("base-c4", "ACCEPT"),
        _review("base-c6", "ACCEPT"),
        _review("base-c7", "EDIT"),
        _review("candidate-c1", "EDIT"),
        _review("candidate-c2", "EDIT"),
        _review("candidate-c3", "REJECT"),
        _review("candidate-c5", "ACCEPT"),
        _review("candidate-c6", "ACCEPT"),
        _review("candidate-c7", "EDIT"),
    ]
    runs_path, reviews_path = _write_inputs(tmp_path, runs, reviews)

    report = run_regression_gate(
        runs_path,
        reviews_path,
        tmp_path / "reports",
        baseline_prompt="baseline",
        candidate_prompt="candidate",
        min_samples=1,
    )
    transitions = report["paired_case_transitions"]

    assert {item["case_id"] for item in transitions["improvements"]} == {"C2"}
    assert {item["case_id"] for item in transitions["regressions"]} == {"C1", "C3"}
    assert {item["case_id"] for item in transitions["unchanged_pass"]} == {"C6"}
    assert {item["case_id"] for item in transitions["persistent_failures"]} == {"C7"}
    assert {
        item["case_id"] for item in transitions["unpaired_baseline_only"]
    } == {"C4"}
    assert {
        item["case_id"] for item in transitions["unpaired_candidate_only"]
    } == {"C5"}
    assert next(
        item for item in transitions["regressions"] if item["case_id"] == "C1"
    )["baseline"]["request_id"] == "base-c1-new"
    assert report["cohorts"]["baseline"]["funnel"]["evaluated_runs"] == 7


def test_metric_deltas_failure_calibration_and_report_artifacts(tmp_path):
    baseline = [
        _run("b-accept", "C1", "baseline", latency=20, confidence=0.4),
        _run("b-reject", "C2", "baseline", latency=40, confidence=0.9),
    ]
    candidate = [
        _run("c-accept", "C1", "candidate", latency=30, confidence=0.4),
        _run(
            "c-schema",
            "C2",
            "candidate",
            latency=60,
            validation="invalid",
            confidence=0.4,
        ),
    ]
    runs = baseline + candidate
    reviews = [
        _review("b-accept", "ACCEPT"),
        _review("b-reject", "REJECT"),
        _review("c-accept", "ACCEPT"),
        _review("c-schema", "ACCEPT"),
    ]
    runs_path, reviews_path = _write_inputs(tmp_path, runs, reviews)
    out_dir = tmp_path / "reports"

    report = run_regression_gate(
        runs_path,
        reviews_path,
        out_dir,
        baseline_prompt="baseline",
        candidate_prompt="candidate",
        min_samples=1,
    )
    deltas = report["metric_deltas"]

    assert deltas["verdict_rate_percentage_points"]["ACCEPT"] == 50.0
    assert deltas["failure_category_count"]["schema_validation_failure"] == 1
    assert deltas["calibration_mismatch"]["count"] == 0
    assert deltas["latency_ms"]["end_to_end"]["mean"] == 15.0
    assert report["cohorts"]["candidate"]["metrics"]["schema_failure_rate_pct"] == 50.0
    assert {
        gate["name"]
        for gate in report["gates"]
        if gate["status"] == "FAIL"
    } >= {"schema_failure_rate"}
    assert (out_dir / "phase7_regression_report.json").is_file()
    markdown = (out_dir / "phase7_regression_report.md").read_text(encoding="utf-8")
    assert "Regressed cases" in markdown
    assert "correction_reason" in markdown
    saved = json.loads(
        (out_dir / "phase7_regression_report.json").read_text(encoding="utf-8")
    )
    assert saved["overall_verdict"] == report["overall_verdict"]


def test_gate_pass_and_quality_latency_failures_have_deterministic_codes(tmp_path):
    runs_path, reviews_path = _write_inputs(
        tmp_path,
        [
            _run("b1", "C1", "baseline", latency=20),
            _run("b2", "C2", "baseline", latency=20),
            _run("c1", "C1", "candidate", latency=20),
            _run("c2", "C2", "candidate", latency=20),
        ],
        [
            _review("b1", "ACCEPT"),
            _review("b2", "ACCEPT"),
            _review("c1", "ACCEPT"),
            _review("c2", "ACCEPT"),
        ],
    )
    passed = run_regression_gate(
        runs_path,
        reviews_path,
        tmp_path / "pass",
        baseline_prompt="baseline",
        candidate_prompt="candidate",
        min_samples=2,
    )
    assert passed["overall_verdict"] == "PASS"
    assert passed["exit_code"] == 0

    fail_path, fail_reviews = _write_inputs(
        tmp_path / "fail",
        [
            _run("b1", "C1", "baseline", latency=20),
            _run("b2", "C2", "baseline", latency=20),
            _run("c1", "C1", "candidate", latency=100),
            _run("c2", "C2", "candidate", latency=100),
        ],
        [
            _review("b1", "ACCEPT"),
            _review("b2", "ACCEPT"),
            _review("c1", "REJECT"),
            _review("c2", "EDIT"),
        ],
    )
    failed = run_regression_gate(
        fail_path,
        fail_reviews,
        tmp_path / "fail-reports",
        baseline_prompt="baseline",
        candidate_prompt="candidate",
        min_samples=2,
        max_accept_drop=5,
    )
    assert failed["overall_verdict"] == "FAIL"
    assert failed["exit_code"] == 1
    assert {gate["name"] for gate in failed["gates"] if gate["status"] == "FAIL"} >= {
        "acceptance_rate_drop",
        "paired_regressions",
        "end_to_end_p95_latency",
    }


def test_insufficient_sample_warns_by_default_and_fails_in_strict_mode(tmp_path):
    runs_path, reviews_path = _write_inputs(tmp_path, [], [])

    warning = run_regression_gate(
        runs_path,
        reviews_path,
        tmp_path / "warn",
        min_samples=10,
    )
    strict = run_regression_gate(
        runs_path,
        reviews_path,
        tmp_path / "strict",
        min_samples=10,
        strict_insufficient_samples=True,
    )

    assert warning["overall_verdict"] == "WARN"
    assert warning["exit_code"] == 0
    assert strict["overall_verdict"] == "FAIL"
    assert strict["exit_code"] == 1
    assert warning["gates"][0]["status"] == "WARN"
    assert strict["gates"][0]["status"] == "FAIL"


def test_cli_returns_release_gate_exit_codes(tmp_path, monkeypatch, capsys):
    root = tmp_path / "project"
    report_dir = root / "reports"
    monkeypatch.setattr(regression_gate, "PROJECT_ROOT", root)
    monkeypatch.setattr(regression_gate, "DEFAULT_OUT_DIR", report_dir)
    runs_path, reviews_path = _write_inputs(
        tmp_path / "pass-inputs",
        [_run("pass", "C1", "same")],
        [_review("pass", "ACCEPT")],
    )

    passed = regression_gate.main(
        [
            "--runs-path",
            str(runs_path),
            "--reviews-path",
            str(reviews_path),
            "--out-dir",
            str(report_dir),
            "--min-samples",
            "1",
        ]
    )
    assert passed == 0
    assert "gate: PASS" in capsys.readouterr().out

    empty_runs, empty_reviews = _write_inputs(tmp_path / "empty-inputs", [], [])
    failed = regression_gate.main(
        [
            "--runs-path",
            str(empty_runs),
            "--reviews-path",
            str(empty_reviews),
            "--out-dir",
            str(report_dir),
            "--min-samples",
            "1",
            "--strict-insufficient-samples",
        ]
    )
    assert failed == 1
    assert "gate: FAIL" in capsys.readouterr().out


def test_phase6_eligibility_filter_and_duplicate_review_policy_are_reused(tmp_path):
    runs = [
        _run("valid", "C1", "p1"),
        _run("mock", "C2", "p1", mock=True),
        _run("ineligible", "C3", "p1", eligible=False),
        _run("auto", "C4", "p1", auto_accept=True),
    ]
    reviews = [
        _review("valid", "REJECT", reviewed_at="2026-01-02T00:00:00Z"),
        _review("valid", "ACCEPT", reviewed_at="2026-01-03T00:00:00Z"),
        _review("mock", "ACCEPT"),
        _review("ineligible", "ACCEPT"),
        _review("auto", "ACCEPT"),
    ]
    runs_path, reviews_path = _write_inputs(tmp_path, runs, reviews)

    report = run_regression_gate(
        runs_path,
        reviews_path,
        tmp_path / "reports",
        baseline_prompt="p1",
        candidate_prompt="p1",
        min_samples=1,
    )

    cohort = report["cohorts"]["baseline"]
    assert cohort["funnel"] == {
        "matching_runs": 4,
        "filtered_ineligible": 3,
        "eligible_runs": 1,
        "evaluated_runs": 1,
        "unreviewed_runs": 0,
    }
    assert report["records"]["duplicate_review_records"] == 1
    assert cohort["metrics"]["verdict_rates"]["counts"]["ACCEPT"] == 1
