"""Offline cohort comparison and deterministic release gating for Phase 7."""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from failure_analysis import (
    FAILURE_CATEGORIES,
    _calibration_mismatch,
    _deduplicate_reviews,
    _failure_category,
    _ineligibility_reasons,
    _latency_stats,
    _parse_timestamp,
    _read_jsonl,
    _request_id,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNS_PATH = PROJECT_ROOT / "outputs" / "logs" / "diagnosis_runs.jsonl"
DEFAULT_REVIEWS_PATH = PROJECT_ROOT / "reviews" / "human_reviews.jsonl"
DEFAULT_OUT_DIR = PROJECT_ROOT / "reports"
VERDICTS = ("ACCEPT", "EDIT", "REJECT")
TRANSITION_BUCKETS = (
    "improvements",
    "regressions",
    "unchanged_pass",
    "persistent_failures",
    "unclassified_transitions",
    "unpaired_baseline_only",
    "unpaired_candidate_only",
)


def _percentage(count: int, denominator: int) -> Optional[float]:
    return count / denominator * 100.0 if denominator else None


def _metric_delta(candidate: Optional[float], baseline: Optional[float]) -> Optional[float]:
    if candidate is None or baseline is None:
        return None
    return candidate - baseline


def _matches_filters(
    run: Dict[str, Any],
    filters: Dict[str, Optional[str]],
) -> bool:
    return all(
        expected is None or run.get(field) == expected
        for field, expected in filters.items()
    )


def _cohort_filters(
    prompt_version: Optional[str],
    index_version: Optional[str],
    retrieval_mode: Optional[str],
    llm_model: Optional[str],
) -> Dict[str, Optional[str]]:
    return {
        "prompt_version": prompt_version,
        "index_version": index_version,
        "retrieval_mode": retrieval_mode,
        "llm_model": llm_model,
    }


def _select_latest_per_case(rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    selected: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        case_id = row["run"].get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            continue
        case_id = case_id.strip()
        current = selected.get(case_id)
        if current is None:
            selected[case_id] = row
            continue

        candidate_time = _parse_timestamp(row["run"].get("timestamp"))
        current_time = _parse_timestamp(current["run"].get("timestamp"))
        if candidate_time is not None and current_time is not None:
            is_newer = candidate_time > current_time or (
                candidate_time == current_time
                and row["line_number"] > current["line_number"]
            )
        else:
            is_newer = row["line_number"] > current["line_number"]
        if is_newer:
            selected[case_id] = row
    return selected


def _cohort_rows(
    run_records: Sequence[Any],
    reviews_by_id: Dict[str, Dict[str, Any]],
    filters: Dict[str, Optional[str]],
) -> Dict[str, Any]:
    matching = [
        item
        for item in run_records
        if _matches_filters(item.payload, filters)
    ]
    ineligible = [
        item for item in matching if _ineligibility_reasons(item.payload)
    ]
    eligible = [
        item for item in matching if not _ineligibility_reasons(item.payload)
    ]

    evaluated_rows = []
    unreviewed_count = 0
    for item in eligible:
        run = item.payload
        request_id = _request_id(run)
        review = reviews_by_id.get(request_id) if request_id else None
        if review is None:
            unreviewed_count += 1
            continue
        evaluated_rows.append(
            {
                "run": run,
                "review": review,
                "line_number": item.line_number,
                "failure_category": _failure_category(run, review),
                "calibration_mismatch": _calibration_mismatch(run, review),
            }
        )

    return {
        "filters": filters,
        "funnel": {
            "matching_runs": len(matching),
            "filtered_ineligible": len(ineligible),
            "eligible_runs": len(eligible),
            "evaluated_runs": len(evaluated_rows),
            "unreviewed_runs": unreviewed_count,
        },
        "evaluated_rows": evaluated_rows,
        "latest_by_case": _select_latest_per_case(evaluated_rows),
    }


def _cohort_metrics(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    verdict_counts = {verdict: 0 for verdict in VERDICTS}
    failure_counts = {category: 0 for category in FAILURE_CATEGORIES}
    calibration_count = 0

    for row in rows:
        verdict = str(row["review"].get("human_decision", "")).strip().upper()
        if verdict in verdict_counts:
            verdict_counts[verdict] += 1
        category = row["failure_category"]
        if category in failure_counts:
            failure_counts[category] += 1
        calibration_count += bool(row["calibration_mismatch"])

    count = len(rows)
    failure_percentages = {
        category: _percentage(value, count)
        for category, value in failure_counts.items()
    }
    return {
        "evaluated_runs": count,
        "verdict_rates": {
            "counts": verdict_counts,
            "percentages": {
                verdict: _percentage(value, count)
                for verdict, value in verdict_counts.items()
            },
            "denominator": count,
        },
        "failure_category_counts": failure_counts,
        "failure_category_percentages": failure_percentages,
        "schema_failure_rate_pct": failure_percentages.get(
            "schema_validation_failure"
        ),
        "calibration_mismatch": {
            "count": calibration_count,
            "percentage": _percentage(calibration_count, count),
            "denominator": count,
        },
        "latency_ms": {
            "retrieval": _latency_stats(
                [row["run"] for row in rows],
                "retrieval_latency_ms",
            ),
            "end_to_end": _latency_stats(
                [row["run"] for row in rows],
                "end_to_end_latency_ms",
            ),
        },
    }


def _review_summary(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    review = row["review"]
    return {
        "request_id": row["run"].get("request_id"),
        "human_decision": review.get("human_decision"),
        "correction_reason": review.get("correction_reason"),
        "human_correction": review.get("human_correction"),
        "notes": review.get("notes"),
    }


def _transition(
    case_id: str,
    baseline_row: Dict[str, Any],
    candidate_row: Dict[str, Any],
) -> Dict[str, Any]:
    baseline_verdict = str(
        baseline_row["review"].get("human_decision", "")
    ).strip().upper()
    candidate_verdict = str(
        candidate_row["review"].get("human_decision", "")
    ).strip().upper()
    if (
        baseline_verdict in ("EDIT", "REJECT")
        and candidate_verdict == "ACCEPT"
    ) or (baseline_verdict == "REJECT" and candidate_verdict == "EDIT"):
        bucket = "improvements"
    elif (
        baseline_verdict == "ACCEPT"
        and candidate_verdict in ("EDIT", "REJECT")
    ) or (baseline_verdict == "EDIT" and candidate_verdict == "REJECT"):
        bucket = "regressions"
    elif baseline_verdict == candidate_verdict == "ACCEPT":
        bucket = "unchanged_pass"
    elif (
        baseline_verdict == candidate_verdict
        and baseline_verdict in ("EDIT", "REJECT")
    ):
        bucket = "persistent_failures"
    else:
        bucket = "unclassified_transitions"

    return {
        "case_id": case_id,
        "baseline": _review_summary(baseline_row),
        "candidate": _review_summary(candidate_row),
        "baseline_verdict": baseline_verdict or None,
        "candidate_verdict": candidate_verdict or None,
        "bucket": bucket,
    }


def _paired_transitions(
    baseline_cases: Dict[str, Dict[str, Any]],
    candidate_cases: Dict[str, Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    transitions = {bucket: [] for bucket in TRANSITION_BUCKETS}
    for case_id in sorted(set(baseline_cases) | set(candidate_cases)):
        if case_id not in baseline_cases:
            row = candidate_cases[case_id]
            transitions["unpaired_candidate_only"].append(
                {
                    "case_id": case_id,
                    "candidate": _review_summary(row),
                    "candidate_verdict": str(
                        row["review"].get("human_decision", "")
                    ).strip().upper(),
                }
            )
        elif case_id not in candidate_cases:
            row = baseline_cases[case_id]
            transitions["unpaired_baseline_only"].append(
                {
                    "case_id": case_id,
                    "baseline": _review_summary(row),
                    "baseline_verdict": str(
                        row["review"].get("human_decision", "")
                    ).strip().upper(),
                }
            )
        else:
            item = _transition(
                case_id,
                baseline_cases[case_id],
                candidate_cases[case_id],
            )
            transitions[item["bucket"]].append(item)
    return transitions


def _metric_deltas(
    baseline: Dict[str, Any],
    candidate: Dict[str, Any],
) -> Dict[str, Any]:
    baseline_verdicts = baseline["verdict_rates"]["percentages"]
    candidate_verdicts = candidate["verdict_rates"]["percentages"]
    verdict_deltas = {
        verdict: _metric_delta(
            candidate_verdicts[verdict],
            baseline_verdicts[verdict],
        )
        for verdict in VERDICTS
    }
    failure_count_deltas = {
        category: (
            candidate["failure_category_counts"][category]
            - baseline["failure_category_counts"][category]
        )
        for category in FAILURE_CATEGORIES
    }
    failure_rate_deltas = {
        category: _metric_delta(
            candidate["failure_category_percentages"][category],
            baseline["failure_category_percentages"][category],
        )
        for category in FAILURE_CATEGORIES
    }
    latency_deltas = {}
    for key in ("retrieval", "end_to_end"):
        latency_deltas[key] = {
            metric: _metric_delta(
                candidate["latency_ms"][key][metric],
                baseline["latency_ms"][key][metric],
            )
            for metric in ("mean", "p50", "p95")
        }
    return {
        "verdict_rate_percentage_points": verdict_deltas,
        "failure_category_count": failure_count_deltas,
        "failure_category_percentage_points": failure_rate_deltas,
        "calibration_mismatch": {
            "count": (
                candidate["calibration_mismatch"]["count"]
                - baseline["calibration_mismatch"]["count"]
            ),
            "percentage_points": _metric_delta(
                candidate["calibration_mismatch"]["percentage"],
                baseline["calibration_mismatch"]["percentage"],
            ),
        },
        "latency_ms": latency_deltas,
    }


def _gate(
    name: str,
    status: str,
    value: Any,
    threshold: Any,
    message: str,
) -> Dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "value": value,
        "threshold": threshold,
        "message": message,
    }


def _evaluate_gates(
    baseline: Dict[str, Any],
    candidate: Dict[str, Any],
    transitions: Dict[str, List[Dict[str, Any]]],
    thresholds: Dict[str, Any],
) -> List[Dict[str, Any]]:
    baseline_count = baseline["evaluated_runs"]
    candidate_count = candidate["evaluated_runs"]
    minimum = thresholds["min_samples"]
    insufficient = baseline_count < minimum or candidate_count < minimum
    if insufficient:
        status = "FAIL" if thresholds["strict_insufficient_samples"] else "WARN"
        sample_message = (
            f"Need at least {minimum} evaluated runs in both cohorts; "
            f"baseline={baseline_count}, candidate={candidate_count}."
        )
    else:
        status = "PASS"
        sample_message = f"Both cohorts have at least {minimum} evaluated runs."
    gates = [
        _gate(
            "minimum_evaluated_samples",
            status,
            {"baseline": baseline_count, "candidate": candidate_count},
            minimum,
            sample_message,
        )
    ]

    baseline_accept = baseline["verdict_rates"]["percentages"]["ACCEPT"]
    candidate_accept = candidate["verdict_rates"]["percentages"]["ACCEPT"]
    if baseline_accept is None or candidate_accept is None:
        gates.append(
            _gate(
                "acceptance_rate_drop",
                "WARN",
                None,
                thresholds["max_accept_drop"],
                "Acceptance rates cannot be compared without evaluated runs.",
            )
        )
    else:
        allowed_minimum = baseline_accept - thresholds["max_accept_drop"]
        passed = candidate_accept >= allowed_minimum
        gates.append(
            _gate(
                "acceptance_rate_drop",
                "PASS" if passed else "FAIL",
                {
                    "baseline_accept_pct": baseline_accept,
                    "candidate_accept_pct": candidate_accept,
                    "drop_percentage_points": baseline_accept - candidate_accept,
                },
                thresholds["max_accept_drop"],
                "Candidate acceptance rate is within the allowed drop."
                if passed
                else "Candidate acceptance rate dropped beyond the allowed limit.",
            )
        )

    schema_rate = candidate["schema_failure_rate_pct"]
    if schema_rate is None:
        gates.append(
            _gate(
                "schema_failure_rate",
                "WARN",
                None,
                thresholds["max_schema_failure_rate"],
                "Schema failure rate cannot be measured without evaluated runs.",
            )
        )
    else:
        passed = schema_rate <= thresholds["max_schema_failure_rate"]
        gates.append(
            _gate(
                "schema_failure_rate",
                "PASS" if passed else "FAIL",
                schema_rate,
                thresholds["max_schema_failure_rate"],
                "Candidate schema failure rate is within the limit."
                if passed
                else "Candidate schema failure rate exceeds the limit.",
            )
        )

    regression_count = len(transitions["regressions"])
    passed = regression_count <= thresholds["max_paired_regressions"]
    gates.append(
        _gate(
            "paired_regressions",
            "PASS" if passed else "FAIL",
            regression_count,
            thresholds["max_paired_regressions"],
            "Paired regressions are within the limit."
            if passed
            else "Paired regressions exceed the limit.",
        )
    )

    baseline_p95 = baseline["latency_ms"]["end_to_end"]["p95"]
    candidate_p95 = candidate["latency_ms"]["end_to_end"]["p95"]
    if baseline_p95 is None or candidate_p95 is None:
        gates.append(
            _gate(
                "end_to_end_p95_latency",
                "WARN",
                None,
                thresholds["max_p95_latency_multiplier"],
                "p95 latency cannot be compared without measurements in both cohorts.",
            )
        )
    else:
        limit = baseline_p95 * thresholds["max_p95_latency_multiplier"]
        passed = candidate_p95 <= limit
        gates.append(
            _gate(
                "end_to_end_p95_latency",
                "PASS" if passed else "FAIL",
                {
                    "baseline_p95_ms": baseline_p95,
                    "candidate_p95_ms": candidate_p95,
                    "allowed_candidate_p95_ms": limit,
                },
                thresholds["max_p95_latency_multiplier"],
                "Candidate end-to-end p95 latency is within the limit."
                if passed
                else "Candidate end-to-end p95 latency exceeds the limit.",
            )
        )
    return gates


def _overall_verdict(gates: Sequence[Dict[str, Any]]) -> str:
    if any(gate["status"] == "FAIL" for gate in gates):
        return "FAIL"
    if any(gate["status"] == "WARN" for gate in gates):
        return "WARN"
    return "PASS"


def _build_markdown(report: Dict[str, Any]) -> str:
    baseline = report["cohorts"]["baseline"]
    candidate = report["cohorts"]["candidate"]
    lines = [
        "# Phase 7 Regression Gate",
        "",
        f"**Overall verdict: {report['overall_verdict']}**",
        "",
        "## Cohort comparison",
        "",
        "| Metric | Baseline | Candidate | Delta |",
        "| --- | ---: | ---: | ---: |",
    ]
    deltas = report["metric_deltas"]
    for verdict in VERDICTS:
        before = baseline["metrics"]["verdict_rates"]["percentages"][verdict]
        after = candidate["metrics"]["verdict_rates"]["percentages"][verdict]
        delta = deltas["verdict_rate_percentage_points"][verdict]
        lines.append(
            f"| {verdict} (%) | {_format_number(before)} | "
            f"{_format_number(after)} | {_format_number(delta)} pp |"
        )
    for latency_kind in ("retrieval", "end_to_end"):
        for metric in ("mean", "p50", "p95"):
            before = baseline["metrics"]["latency_ms"][latency_kind][metric]
            after = candidate["metrics"]["latency_ms"][latency_kind][metric]
            delta = deltas["latency_ms"][latency_kind][metric]
            lines.append(
                f"| {latency_kind} {metric} (ms) | {_format_number(before)} | "
                f"{_format_number(after)} | {_format_number(delta)} |"
            )

    lines.extend(["", "## Release gates", "", "| Gate | Status | Result |", "| --- | --- | --- |"])
    for gate in report["gates"]:
        lines.append(
            f"| {gate['name']} | **{gate['status']}** | {gate['message']} |"
        )

    transitions = report["paired_case_transitions"]
    for bucket, heading in (("regressions", "Regressed cases"), ("improvements", "Improved cases")):
        lines.extend(["", f"## {heading}", ""])
        cases = transitions[bucket]
        if not cases:
            lines.append("None.")
            continue
        for item in cases:
            lines.extend(
                [
                    f"### Case `{item['case_id']}`",
                    "",
                    f"- Baseline: {item['baseline_verdict']} "
                    f"(request `{item['baseline']['request_id']}`)",
                    f"- Candidate: {item['candidate_verdict']} "
                    f"(request `{item['candidate']['request_id']}`)",
                    "",
                    "Baseline reviewer details:",
                    "",
                    _json_fence(item["baseline"]),
                    "",
                    "Candidate reviewer details:",
                    "",
                    _json_fence(item["candidate"]),
                    "",
                ]
            )

    lines.extend(["", "## Other paired transitions", ""])
    for bucket in ("unchanged_pass", "persistent_failures", "unclassified_transitions"):
        lines.append(f"- {bucket}: {len(transitions[bucket])}")
    lines.extend(
        [
            f"- unpaired_baseline_only: {len(transitions['unpaired_baseline_only'])}",
            f"- unpaired_candidate_only: {len(transitions['unpaired_candidate_only'])}",
            "",
        ]
    )
    return "\n".join(lines)


def _format_number(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def _json_fence(value: Any) -> str:
    text = json.dumps(value, indent=2, ensure_ascii=True)
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}json\n{text}\n{fence}"


def _validate_thresholds(thresholds: Dict[str, Any]) -> None:
    if thresholds["min_samples"] < 1:
        raise ValueError("min_samples must be at least 1")
    for key in ("max_accept_drop", "max_schema_failure_rate"):
        value = thresholds[key]
        if not math.isfinite(value) or not 0 <= value <= 100:
            raise ValueError(f"{key} must be between 0 and 100")
    if thresholds["max_paired_regressions"] < 0:
        raise ValueError("max_paired_regressions must be non-negative")
    multiplier = thresholds["max_p95_latency_multiplier"]
    if not math.isfinite(multiplier) or multiplier <= 0:
        raise ValueError("max_p95_latency_multiplier must be positive and finite")


def run_regression_gate(
    runs_path: Path,
    reviews_path: Path,
    out_dir: Path,
    *,
    baseline_prompt: Optional[str] = None,
    baseline_index: Optional[str] = None,
    candidate_prompt: Optional[str] = None,
    candidate_index: Optional[str] = None,
    retrieval_mode: Optional[str] = None,
    llm_model: Optional[str] = None,
    min_samples: int = 10,
    max_accept_drop: float = 5.0,
    max_schema_failure_rate: float = 2.0,
    max_paired_regressions: int = 0,
    max_p95_latency_multiplier: float = 1.25,
    strict_insufficient_samples: bool = False,
) -> Dict[str, Any]:
    """Compare eligible, reviewed baseline and candidate cohorts and write reports."""
    thresholds = {
        "min_samples": min_samples,
        "max_accept_drop": max_accept_drop,
        "max_schema_failure_rate": max_schema_failure_rate,
        "max_paired_regressions": max_paired_regressions,
        "max_p95_latency_multiplier": max_p95_latency_multiplier,
        "strict_insufficient_samples": strict_insufficient_samples,
    }
    _validate_thresholds(thresholds)
    run_records, malformed_runs = _read_jsonl(Path(runs_path))
    review_records, malformed_reviews = _read_jsonl(Path(reviews_path))
    deduplicated_reviews, duplicate_reviews = _deduplicate_reviews(review_records)
    reviews_by_id = {
        request_id: item.payload
        for item in deduplicated_reviews
        if (request_id := _request_id(item.payload)) is not None
    }

    common = {"retrieval_mode": retrieval_mode, "llm_model": llm_model}
    baseline_filters = _cohort_filters(
        baseline_prompt,
        baseline_index,
        common["retrieval_mode"],
        common["llm_model"],
    )
    candidate_filters = _cohort_filters(
        candidate_prompt,
        candidate_index,
        common["retrieval_mode"],
        common["llm_model"],
    )
    baseline_cohort = _cohort_rows(run_records, reviews_by_id, baseline_filters)
    candidate_cohort = _cohort_rows(run_records, reviews_by_id, candidate_filters)
    baseline_metrics = _cohort_metrics(baseline_cohort["evaluated_rows"])
    candidate_metrics = _cohort_metrics(candidate_cohort["evaluated_rows"])
    transitions = _paired_transitions(
        baseline_cohort["latest_by_case"],
        candidate_cohort["latest_by_case"],
    )
    gates = _evaluate_gates(
        baseline_metrics,
        candidate_metrics,
        transitions,
        thresholds,
    )
    verdict = _overall_verdict(gates)
    report = {
        "schema_version": 1,
        "records": {
            "parsed_run_records": len(run_records),
            "parsed_review_records": len(review_records),
            "malformed_run_lines": malformed_runs,
            "malformed_review_lines": malformed_reviews,
            "malformed_lines": malformed_runs + malformed_reviews,
            "duplicate_review_records": duplicate_reviews,
        },
        "thresholds": thresholds,
        "cohorts": {
            "baseline": {
                "filters": baseline_cohort["filters"],
                "funnel": baseline_cohort["funnel"],
                "metrics": baseline_metrics,
            },
            "candidate": {
                "filters": candidate_cohort["filters"],
                "funnel": candidate_cohort["funnel"],
                "metrics": candidate_metrics,
            },
        },
        "metric_deltas": _metric_deltas(baseline_metrics, candidate_metrics),
        "paired_case_transitions": transitions,
        "gates": gates,
        "overall_verdict": verdict,
        "exit_code": 1 if verdict == "FAIL" else 0,
    }

    output_dir = Path(out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase7_regression_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "phase7_regression_report.md").write_text(
        _build_markdown(report),
        encoding="utf-8",
    )
    return report


def _resolve_report_dir(path: Path) -> Path:
    supplied = Path(path)
    candidate = supplied if supplied.is_absolute() else PROJECT_ROOT / supplied
    resolved = candidate.resolve()
    try:
        resolved.relative_to(DEFAULT_OUT_DIR.resolve())
    except ValueError as exc:
        raise ValueError("Phase 7 reports must be written under the gitignored reports/ directory") from exc
    return resolved


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare reviewed baseline and candidate diagnosis cohorts."
    )
    parser.add_argument("--runs-path", type=Path, default=DEFAULT_RUNS_PATH)
    parser.add_argument("--reviews-path", type=Path, default=DEFAULT_REVIEWS_PATH)
    parser.add_argument("--baseline-prompt")
    parser.add_argument("--baseline-index")
    parser.add_argument("--candidate-prompt")
    parser.add_argument("--candidate-index")
    parser.add_argument("--retrieval-mode")
    parser.add_argument("--llm-model")
    parser.add_argument("--min-samples", type=int, default=10)
    parser.add_argument("--max-accept-drop", type=float, default=5.0)
    parser.add_argument("--max-schema-failure-rate", type=float, default=2.0)
    parser.add_argument("--max-paired-regressions", type=int, default=0)
    parser.add_argument("--max-p95-latency-multiplier", type=float, default=1.25)
    parser.add_argument(
        "--strict-insufficient-samples",
        action="store_true",
        help="Fail rather than warn when either cohort has fewer than --min-samples",
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    try:
        output_dir = _resolve_report_dir(args.out_dir)
        report = run_regression_gate(
            args.runs_path,
            args.reviews_path,
            output_dir,
            baseline_prompt=args.baseline_prompt,
            baseline_index=args.baseline_index,
            candidate_prompt=args.candidate_prompt,
            candidate_index=args.candidate_index,
            retrieval_mode=args.retrieval_mode,
            llm_model=args.llm_model,
            min_samples=args.min_samples,
            max_accept_drop=args.max_accept_drop,
            max_schema_failure_rate=args.max_schema_failure_rate,
            max_paired_regressions=args.max_paired_regressions,
            max_p95_latency_multiplier=args.max_p95_latency_multiplier,
            strict_insufficient_samples=args.strict_insufficient_samples,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(
        f"Phase 7 gate: {report['overall_verdict']}. "
        f"Reports: {output_dir}"
    )
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
