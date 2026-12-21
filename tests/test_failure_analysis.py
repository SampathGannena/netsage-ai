import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from failure_analysis import run_analysis


def _run(
    request_id,
    *,
    eligible=True,
    mock=False,
    auto_accept=False,
    prompt="prompt-v1",
    index="index-v1",
    mode="hybrid",
    model="model-v1",
    validation="valid",
    chunks=None,
    confidence=0.7,
    errors=None,
):
    return {
        "request_id": request_id,
        "timestamp": "2026-01-01T00:00:00+00:00",
        "case_id": f"CASE-{request_id}",
        "queries": [f"query for {request_id}"],
        "retrieval_mode": mode,
        "config_flags": {"auto_accept": auto_accept},
        "retrieved_chunk_ids": (
            [{"chunk_id": f"chunk-{request_id}", "rank": 1}]
            if chunks is None
            else chunks
        ),
        "prompt_version": prompt,
        "prompt_hash": "prompt-hash",
        "index_version": index,
        "embedding_model": "embedder-v1",
        "llm_provider": "test-provider",
        "llm_model": model,
        "is_mock_llm": mock,
        "failure_analysis_eligible": eligible,
        "raw_output": "{}",
        "parsed_output": {"root_cause": "test diagnosis", "confidence": confidence},
        "validation_status": validation,
        "errors": errors or [],
        "retrieval_latency_ms": 10.0,
        "end_to_end_latency_ms": 25.0,
    }


def _review(
    request_id,
    verdict="ACCEPT",
    *,
    reviewed_at="2026-01-02T00:00:00+00:00",
    correction="",
    reason="",
):
    return {
        "review_id": f"review-{request_id}-{verdict}",
        "request_id": request_id,
        "case_id": f"CASE-{request_id}",
        "reviewed_at": reviewed_at,
        "reviewer": "test-reviewer",
        "human_decision": verdict,
        "original_ai_diagnosis": {"root_cause": "test diagnosis"},
        "ai_diagnosis": "test diagnosis",
        "ai_confidence": 0.7,
        "ai_evidence": [],
        "reconciliation": {},
        "human_correction": correction,
        "correction_reason": reason,
        "final_diagnosis": {"root_cause": "reviewed diagnosis"},
        "final_diagnosis_summary": "reviewed diagnosis",
        "approved_for_fix": verdict != "REJECT",
        "notes": "",
    }


def _write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


def test_filters_ineligible_mock_and_auto_accept_runs(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    runs = [
        _run("eligible"),
        _run("flag-false", eligible=False),
        _run("mock", mock=True),
        _run("auto", auto_accept=True),
        _run("overlap", eligible=False, mock=True, auto_accept=True),
    ]
    _write_jsonl(runs_path, runs)
    _write_jsonl(reviews_path, [_review(run["request_id"]) for run in runs])

    summary = run_analysis(runs_path, reviews_path, tmp_path / "reports")

    assert summary["funnel"]["total_runs"] == 5
    assert summary["funnel"]["filtered_ineligible"] == 4
    assert summary["funnel"]["strictly_eligible_runs"] == 1
    assert summary["funnel"]["eligible_runs"] == 1
    assert summary["funnel"]["evaluated_runs"] == 1
    assert summary["ineligible_reason_counts"] == {
        "failure_analysis_eligible_not_true": 2,
        "mock_llm": 2,
        "auto_accept": 2,
    }
    assert summary["excluded_by_reason"] == summary["ineligible_reason_counts"]
    assert summary["funnel"]["orphan_reviews"] == 4
    assert (tmp_path / "reports" / "phase6_summary.json").is_file()
    assert (tmp_path / "reports" / "phase6_actionable_cases.md").is_file()

    override = run_analysis(
        runs_path,
        reviews_path,
        tmp_path / "debug-reports",
        include_ineligible=True,
    )
    assert override["funnel"]["filtered_ineligible"] == 0
    assert override["funnel"]["eligible_runs"] == 5
    assert override["excluded_by_reason"] == {
        "failure_analysis_eligible_not_true": 0,
        "mock_llm": 0,
        "auto_accept": 0,
    }
    assert override["ineligible_reason_counts"] == summary["ineligible_reason_counts"]


def test_missing_eligibility_marker_is_not_treated_as_eligible(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    eligible = _run("eligible")
    missing_marker = _run("missing-marker")
    del missing_marker["failure_analysis_eligible"]
    _write_jsonl(runs_path, [eligible, missing_marker])
    _write_jsonl(
        reviews_path,
        [_review("eligible"), _review("missing-marker")],
    )

    summary = run_analysis(runs_path, reviews_path, tmp_path / "reports")

    assert summary["funnel"]["eligible_runs"] == 1
    assert summary["funnel"]["filtered_ineligible"] == 1
    assert summary["ineligible_reason_counts"][
        "failure_analysis_eligible_not_true"
    ] == 1
    assert summary["funnel"]["orphan_reviews"] == 1


def test_join_coverage_orphans_and_latest_duplicate_review(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_jsonl(
        runs_path,
        [_run("joined"), _run("unreviewed"), _run("ineligible", eligible=False)],
    )
    _write_jsonl(
        reviews_path,
        [
            _review("joined", "ACCEPT", reviewed_at="2026-01-02T00:00:00Z"),
            _review(
                "joined",
                "EDIT",
                reviewed_at="2026-01-03T00:00:00Z",
                correction="corrected detail",
            ),
            _review("ineligible", "REJECT"),
            _review("orphan", "REJECT"),
            {**_review("missing"), "request_id": None},
        ],
    )

    summary = run_analysis(runs_path, reviews_path, tmp_path / "reports")
    markdown = (tmp_path / "reports" / "phase6_actionable_cases.md").read_text(
        encoding="utf-8"
    )

    assert summary["records"]["duplicate_review_records"] == 1
    assert summary["funnel"]["evaluated_runs"] == 1
    assert summary["funnel"]["unreviewed_runs"] == 1
    assert summary["review_coverage"]["unreviewed_request_ids"] == ["unreviewed"]
    assert summary["funnel"]["orphan_reviews"] == 3
    assert {item["request_id"] for item in summary["orphan_review_records"]} == {
        "ineligible",
        "orphan",
        None,
    }
    assert "corrected detail" in markdown
    assert "partial_diagnosis_edit" in markdown


def test_latest_review_falls_back_to_file_order_when_timestamp_invalid(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    _write_jsonl(runs_path, [_run("fallback")])
    _write_jsonl(
        reviews_path,
        [
            _review("fallback", "ACCEPT", reviewed_at="not-a-timestamp"),
            _review("fallback", "REJECT", reviewed_at="also-invalid"),
        ],
    )

    summary = run_analysis(runs_path, reviews_path, tmp_path / "reports")

    assert summary["failure_breakdown"]["counts"]["misdiagnosis_reject"] == 1
    assert summary["records"]["duplicate_review_records"] == 1


def test_failure_categories_and_calibration_flags_are_deterministic(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    cases = [
        (_run("schema", validation="invalid", errors=["parse error"]), "ACCEPT"),
        (_run("empty-edit", chunks=[]), "EDIT"),
        (_run("edit"), "EDIT"),
        (_run("reject-high", confidence=0.8), "REJECT"),
        (_run("accept-low", confidence=0.49), "ACCEPT"),
        (_run("clean-accept", confidence=0.5), "ACCEPT"),
        (_run("unknown"), "UNKNOWN"),
    ]
    _write_jsonl(runs_path, [run for run, _ in cases])
    _write_jsonl(reviews_path, [_review(run["request_id"], verdict) for run, verdict in cases])

    summary = run_analysis(runs_path, reviews_path, tmp_path / "reports")
    failure_breakdown = summary["failure_breakdown"]

    assert failure_breakdown["counts"] == {
        "schema_validation_failure": 1,
        "empty_retrieval": 1,
        "partial_diagnosis_edit": 1,
        "misdiagnosis_reject": 1,
        "unclassified_verdict": 1,
    }
    assert failure_breakdown["calibration_mismatch"] == {
        "count": 2,
        "percentage": (2 / 7 * 100),
        "denominator": 7,
    }
    assert summary["verdict_rates"]["counts"] == {
        "ACCEPT": 3,
        "EDIT": 2,
        "REJECT": 1,
        "OTHER": 1,
    }
    assert summary["failure_breakdown"]["counts"]["empty_retrieval"] == 1


def test_version_stratification_filters_and_latency_statistics(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    first = _run("first", prompt="p1", index="i1")
    second = _run("second", prompt="p1", index="i2")
    third = _run("third", prompt="p2", index="i2")
    fourth = _run("fourth", prompt="p1", index="i1", mode="bm25", model="model-v2")
    second["retrieval_latency_ms"] = 20.0
    second["end_to_end_latency_ms"] = 40.0
    _write_jsonl(runs_path, [first, second, third, fourth])
    _write_jsonl(
        reviews_path,
        [_review(run["request_id"]) for run in (first, second, third, fourth)],
    )

    all_versions = run_analysis(runs_path, reviews_path, tmp_path / "all")
    p1_only = run_analysis(
        runs_path,
        reviews_path,
        tmp_path / "p1",
        prompt_version="p1",
    )
    groups = all_versions["version_stratified_metrics"]

    assert len(groups) == 4
    assert {
        (
            item["group"]["prompt_version"],
            item["group"]["index_version"],
            item["group"]["retrieval_mode"],
            item["group"]["llm_model"],
        )
        for item in groups
    } == {
        ("p1", "i1", "hybrid", "model-v1"),
        ("p1", "i2", "hybrid", "model-v1"),
        ("p2", "i2", "hybrid", "model-v1"),
        ("p1", "i1", "bm25", "model-v2"),
    }
    assert p1_only["funnel"]["total_runs"] == 3
    assert p1_only["records"]["version_filtered_runs"] == 1
    assert all(
        item["group"]["prompt_version"] == "p1"
        for item in p1_only["version_stratified_metrics"]
    )
    index_only = run_analysis(
        runs_path,
        reviews_path,
        tmp_path / "i2",
        index_version="i2",
    )
    assert index_only["funnel"]["total_runs"] == 2
    assert index_only["records"]["version_filtered_runs"] == 2
    assert all_versions["latency_ms"]["retrieval"] == {
        "count": 4,
        "p50": 10.0,
        "p95": 20.0,
        "mean": 12.5,
    }
    assert all_versions["latency_ms"]["end_to_end"]["p95"] == 40.0


def test_malformed_missing_and_empty_jsonl_files_are_resilient(tmp_path):
    missing = run_analysis(
        tmp_path / "missing-runs.jsonl",
        tmp_path / "missing-reviews.jsonl",
        tmp_path / "missing-reports",
    )
    assert missing["funnel"]["total_runs"] == 0
    assert missing["records"]["malformed_lines"] == 0
    assert missing["review_coverage"]["percentage"] == 0.0

    runs_path = tmp_path / "malformed-runs.jsonl"
    reviews_path = tmp_path / "malformed-reviews.jsonl"
    runs_path.write_bytes(
        b"{bad json\n[]\nNaN\n"
        + json.dumps(_run("valid")).encode("utf-8")
        + b"\n\xff\n"
    )
    original_runs = runs_path.read_bytes()
    reviews_path.write_text(
        "null\n" + json.dumps(_review("valid")) + "\n",
        encoding="utf-8",
    )
    malformed = run_analysis(runs_path, reviews_path, tmp_path / "malformed-reports")
    assert malformed["records"]["malformed_runs_lines"] == 4
    assert malformed["records"]["malformed_reviews_lines"] == 1
    assert malformed["records"]["malformed_lines"] == 5
    assert malformed["funnel"]["evaluated_runs"] == 1
    assert runs_path.read_bytes() == original_runs

    empty_runs = tmp_path / "empty-runs.jsonl"
    empty_reviews = tmp_path / "empty-reviews.jsonl"
    empty_runs.write_text("\n  \n", encoding="utf-8")
    empty_reviews.write_text("", encoding="utf-8")
    empty = run_analysis(empty_runs, empty_reviews, tmp_path / "empty-reports")
    assert empty["records"]["malformed_lines"] == 0
    assert empty["funnel"]["total_runs"] == 0


def test_actionable_markdown_lists_edits_rejections_and_schema_failures(tmp_path):
    runs_path = tmp_path / "runs.jsonl"
    reviews_path = tmp_path / "reviews.jsonl"
    runs = [
        _run("edit-case"),
        _run("reject-case"),
        _run("invalid-case", validation="invalid", errors=["schema mismatch"]),
    ]
    _write_jsonl(runs_path, runs)
    _write_jsonl(
        reviews_path,
        [
            _review("edit-case", "EDIT", correction="Correct the interface"),
            _review(
                "reject-case",
                "REJECT",
                correction="Do not apply",
                reason="Evidence is contradictory",
            ),
            _review("invalid-case", "ACCEPT"),
        ],
    )

    run_analysis(runs_path, reviews_path, tmp_path / "reports")
    markdown = (tmp_path / "reports" / "phase6_actionable_cases.md").read_text(
        encoding="utf-8"
    )

    for expected in (
        "edit-case",
        "reject-case",
        "invalid-case",
        "chunk-edit-case",
        "test diagnosis",
        "schema mismatch",
        "Correct the interface",
        "Evidence is contradictory",
        "misdiagnosis_reject",
        "schema_validation_failure",
    ):
        assert expected in markdown
