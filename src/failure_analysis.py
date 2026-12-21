"""Offline analysis of diagnosis runs and linked human reviews."""

import argparse
import json
import math
import re
import statistics
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RUNS_PATH = PROJECT_ROOT / "outputs" / "logs" / "diagnosis_runs.jsonl"
DEFAULT_REVIEWS_PATH = PROJECT_ROOT / "reviews" / "human_reviews.jsonl"
DEFAULT_OUT_DIR = PROJECT_ROOT / "reports"

FAILURE_CATEGORIES = (
    "schema_validation_failure",
    "empty_retrieval",
    "partial_diagnosis_edit",
    "misdiagnosis_reject",
    "unclassified_verdict",
)
VERDICTS = ("ACCEPT", "EDIT", "REJECT", "OTHER")


@dataclass(frozen=True)
class _JsonlRecord:
    line_number: int
    payload: Dict[str, Any]


def _reject_nonfinite_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def _read_jsonl(path: Path) -> Tuple[List[_JsonlRecord], int]:
    """Read dict records, skipping malformed lines and missing files."""
    if not path.exists():
        return [], 0

    records = []
    malformed_lines = 0
    with path.open("r", encoding="utf-8", errors="replace") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            if "\ufffd" in line:
                malformed_lines += 1
                continue
            try:
                payload = json.loads(
                    line,
                    parse_constant=_reject_nonfinite_constant,
                )
            except (json.JSONDecodeError, ValueError):
                malformed_lines += 1
                continue
            if not isinstance(payload, dict):
                malformed_lines += 1
                continue
            records.append(_JsonlRecord(line_number, payload))
    return records, malformed_lines


def _request_id(record: Dict[str, Any]) -> Optional[str]:
    value = record.get("request_id")
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _deduplicate_reviews(
    reviews: Sequence[_JsonlRecord],
) -> Tuple[List[_JsonlRecord], int]:
    """Keep the latest timestamp per request ID, falling back to file order."""
    selected: Dict[str, _JsonlRecord] = {}
    unkeyed: List[_JsonlRecord] = []
    duplicate_count = 0

    for candidate in reviews:
        request_id = _request_id(candidate.payload)
        if request_id is None:
            unkeyed.append(candidate)
            continue
        current = selected.get(request_id)
        if current is None:
            selected[request_id] = candidate
            continue

        duplicate_count += 1
        candidate_time = _parse_timestamp(candidate.payload.get("reviewed_at"))
        current_time = _parse_timestamp(current.payload.get("reviewed_at"))
        if candidate_time is not None and current_time is not None:
            is_newer = candidate_time > current_time or (
                candidate_time == current_time
                and candidate.line_number > current.line_number
            )
        else:
            is_newer = candidate.line_number > current.line_number
        if is_newer:
            selected[request_id] = candidate

    deduplicated = list(selected.values()) + unkeyed
    deduplicated.sort(key=lambda item: item.line_number)
    return deduplicated, duplicate_count


def _ineligibility_reasons(record: Dict[str, Any]) -> List[str]:
    reasons = []
    if record.get("failure_analysis_eligible") is not True:
        reasons.append("failure_analysis_eligible_not_true")
    if record.get("is_mock_llm") is True:
        reasons.append("mock_llm")
    config_flags = record.get("config_flags")
    if isinstance(config_flags, dict) and config_flags.get("auto_accept") is True:
        reasons.append("auto_accept")
    return reasons


def _has_errors(value: Any) -> bool:
    if value is None:
        return False
    try:
        return len(value) > 0
    except TypeError:
        return bool(value)


def _failure_category(
    run: Dict[str, Any],
    review: Optional[Dict[str, Any]],
) -> Optional[str]:
    if run.get("validation_status") != "valid" or _has_errors(run.get("errors")):
        return "schema_validation_failure"
    if not run.get("retrieved_chunk_ids"):
        return "empty_retrieval"
    if review is None:
        return None

    verdict = str(review.get("human_decision", "")).strip().upper()
    if verdict == "EDIT":
        return "partial_diagnosis_edit"
    if verdict == "REJECT":
        return "misdiagnosis_reject"
    if verdict == "ACCEPT":
        return None
    return "unclassified_verdict"


def _calibration_mismatch(
    run: Dict[str, Any],
    review: Optional[Dict[str, Any]],
) -> bool:
    if review is None:
        return False
    verdict = str(review.get("human_decision", "")).strip().upper()
    parsed_output = run.get("parsed_output")
    if not isinstance(parsed_output, dict):
        return False
    confidence = parsed_output.get("confidence")
    if (
        isinstance(confidence, bool)
        or not isinstance(confidence, (int, float))
        or not math.isfinite(float(confidence))
    ):
        return False
    if verdict == "REJECT":
        return confidence >= 0.80
    if verdict == "ACCEPT":
        return confidence < 0.50
    return False


def _latency_stats(records: Sequence[Dict[str, Any]], field: str) -> Dict[str, Any]:
    values = []
    for record in records:
        value = record.get(field)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(float(value))
        ):
            continue
        values.append(float(value))

    if not values:
        return {"count": 0, "p50": None, "p95": None, "mean": None}

    ordered = sorted(values)
    p95_rank = max(1, math.ceil(0.95 * len(ordered)))
    return {
        "count": len(ordered),
        "p50": statistics.median(ordered),
        "p95": ordered[p95_rank - 1],
        "mean": statistics.mean(ordered),
    }


def _percentage(count: int, denominator: int) -> float:
    return (count / denominator * 100.0) if denominator else 0.0


def _metrics_for_group(
    all_rows: Sequence[Dict[str, Any]],
    included_rows: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    evaluated = [row for row in included_rows if row["review"] is not None]
    unreviewed = [row for row in included_rows if row["review"] is None]
    verdict_counts = {verdict: 0 for verdict in VERDICTS}
    failure_counts = {category: 0 for category in FAILURE_CATEGORIES}
    calibration_count = 0

    for row in evaluated:
        verdict = str(row["review"].get("human_decision", "")).strip().upper()
        verdict_counts[verdict if verdict in VERDICTS[:-1] else "OTHER"] += 1
        if row["failure_category"] is not None:
            failure_counts[row["failure_category"]] += 1
        calibration_count += bool(row["calibration_mismatch"])

    evaluated_count = len(evaluated)
    strict_eligible_count = sum(not row["ineligibility_reasons"] for row in all_rows)
    return {
        "funnel": {
            "total_runs": len(all_rows),
            "filtered_ineligible": len(all_rows) - len(included_rows),
            "strictly_eligible_runs": strict_eligible_count,
            "eligible_runs": len(included_rows),
            "evaluated_runs": evaluated_count,
            "unreviewed_runs": len(unreviewed),
        },
        "verdict_rates": {
            "counts": verdict_counts,
            "percentages": {
                verdict: _percentage(count, evaluated_count)
                for verdict, count in verdict_counts.items()
            },
            "denominator": evaluated_count,
        },
        "failure_category_counts": failure_counts,
        "failure_category_percentages": {
            category: _percentage(count, evaluated_count)
            for category, count in failure_counts.items()
        },
        "calibration_mismatch": {
            "count": calibration_count,
            "percentage": _percentage(calibration_count, evaluated_count),
            "denominator": evaluated_count,
        },
        "latency_ms": {
            "retrieval": _latency_stats(
                [row["run"] for row in included_rows],
                "retrieval_latency_ms",
            ),
            "end_to_end": _latency_stats(
                [row["run"] for row in included_rows],
                "end_to_end_latency_ms",
            ),
            "p50_method": "statistics.median",
            "p95_method": "nearest rank",
        },
    }


def _group_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def _version_key(record: Dict[str, Any]) -> Tuple[Any, Any, Any, Any]:
    return (
        _group_value(record.get("prompt_version")),
        _group_value(record.get("index_version")),
        _group_value(record.get("retrieval_mode")),
        _group_value(record.get("llm_model")),
    )


def _build_markdown(actionable_rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Phase 6 Actionable Cases",
        "",
        "This report contains reviewed edits/rejections and retrieval or validation failures.",
        "",
    ]
    if not actionable_rows:
        lines.append("No actionable cases were found in the selected records.")
        return "\n".join(lines) + "\n"

    for row in actionable_rows:
        run = row["run"]
        review = row["review"]
        lines.extend(
            [
                f"## Request {_inline_code(run.get('request_id'))}",
                "",
                f"- Case ID: {_inline_code(run.get('case_id'))}",
                f"- Primary category: {_inline_code(row['failure_category'])}",
                f"- Validation status: {_inline_code(run.get('validation_status'))}",
                f"- Calibration mismatch: `{str(row['calibration_mismatch']).lower()}`",
                "",
                "### Queries",
                "",
                _json_fence(run.get("queries", [])),
                "",
                "### Top retrieved chunk IDs",
                "",
                _json_fence((run.get("retrieved_chunk_ids") or [])[:5]),
                "",
                "### Parsed output",
                "",
                _json_fence(run.get("parsed_output")),
                "",
                "### Errors",
                "",
                _json_fence(run.get("errors", [])),
                "",
                "### Reviewer verdict and correction",
                "",
            ]
        )
        if review is None:
            lines.extend(["Unreviewed; this is a review-coverage gap.", ""])
        else:
            review_details = {
                "request_id": review.get("request_id"),
                "reviewed_at": review.get("reviewed_at"),
                "reviewer": review.get("reviewer"),
                "human_decision": review.get("human_decision"),
                "human_correction": review.get("human_correction"),
                "correction_reason": review.get("correction_reason"),
                "final_diagnosis": review.get("final_diagnosis"),
                "final_diagnosis_summary": review.get("final_diagnosis_summary"),
                "notes": review.get("notes"),
            }
            lines.extend([_json_fence(review_details), ""])
    return "\n".join(lines)


def _inline_code(value: Any) -> str:
    text = str(value if value is not None else "null")
    text = text.replace("\r", "\\r").replace("\n", "\\n")
    fence = "`" * (max((len(match) for match in re.findall(r"`+", text)), default=0) + 1)
    return f"{fence}{text}{fence}"


def _json_fence(value: Any) -> str:
    text = json.dumps(value, indent=2, ensure_ascii=True)
    fence = "`" * (max((len(match) for match in re.findall(r"`+", text)), default=2) + 1)
    return f"{fence}json\n{text}\n{fence}"


def run_analysis(
    runs_path: Path,
    reviews_path: Path,
    out_dir: Path,
    prompt_version: Optional[str] = None,
    index_version: Optional[str] = None,
    include_ineligible: bool = False,
) -> Dict[str, Any]:
    """Analyze the selected JSONL records and write two read-only reports."""
    run_records, malformed_runs = _read_jsonl(Path(runs_path))
    review_records, malformed_reviews = _read_jsonl(Path(reviews_path))
    deduplicated_reviews, duplicate_review_count = _deduplicate_reviews(
        review_records
    )
    reviews_by_id = {
        _request_id(item.payload): item.payload
        for item in deduplicated_reviews
        if _request_id(item.payload) is not None
    }

    version_selected = []
    for item in run_records:
        run = item.payload
        if prompt_version is not None and run.get("prompt_version") != prompt_version:
            continue
        if index_version is not None and run.get("index_version") != index_version:
            continue
        reasons = _ineligibility_reasons(run)
        version_selected.append(
            {
                "run": run,
                "line_number": item.line_number,
                "ineligibility_reasons": reasons,
                "included": include_ineligible or not reasons,
            }
        )

    included_rows = []
    for row in version_selected:
        if not row["included"]:
            continue
        run = row["run"]
        request_id = _request_id(run)
        review = reviews_by_id.get(request_id) if request_id is not None else None
        row["review"] = review
        row["failure_category"] = _failure_category(run, review)
        row["calibration_mismatch"] = _calibration_mismatch(run, review)
        included_rows.append(row)

    included_request_ids = {
        request_id
        for row in included_rows
        if (request_id := _request_id(row["run"])) is not None
    }
    orphan_reviews = [
        item.payload
        for item in deduplicated_reviews
        if _request_id(item.payload) not in included_request_ids
    ]
    evaluated_rows = [row for row in included_rows if row["review"] is not None]
    unreviewed_rows = [row for row in included_rows if row["review"] is None]

    ineligible_reason_counts = {
        reason: sum(reason in row["ineligibility_reasons"] for row in version_selected)
        for reason in (
            "failure_analysis_eligible_not_true",
            "mock_llm",
            "auto_accept",
        )
    }
    excluded_by_reason = {
        reason: (
            0
            if include_ineligible
            else count
        )
        for reason, count in ineligible_reason_counts.items()
    }

    metrics = _metrics_for_group(version_selected, included_rows)
    groups: Dict[Tuple[Any, Any, Any, Any], List[Dict[str, Any]]] = {}
    for row in version_selected:
        groups.setdefault(_version_key(row["run"]), []).append(row)
    version_metrics = []
    for key, all_group_rows in sorted(
        groups.items(),
        key=lambda item: tuple("" if value is None else str(value) for value in item[0]),
    ):
        group_included = [row for row in all_group_rows if row["included"]]
        group_metrics = _metrics_for_group(all_group_rows, group_included)
        version_metrics.append(
            {
                "group": {
                    "prompt_version": key[0],
                    "index_version": key[1],
                    "retrieval_mode": key[2],
                    "llm_model": key[3],
                },
                **group_metrics,
            }
        )

    actionable_rows = [
        row
        for row in included_rows
        if str(
            row["review"].get("human_decision", "")
            if row["review"] is not None
            else ""
        ).strip().upper()
        in {"EDIT", "REJECT"}
        or row["failure_category"]
        in {"schema_validation_failure", "empty_retrieval"}
    ]
    summary = {
        "filters": {
            "prompt_version": prompt_version,
            "index_version": index_version,
            "include_ineligible": include_ineligible,
        },
        "input_paths": {
            "runs": str(runs_path),
            "reviews": str(reviews_path),
        },
        "records": {
            "runs_loaded": len(run_records),
            "reviews_loaded": len(review_records),
            "reviews_after_deduplication": len(deduplicated_reviews),
            "duplicate_review_records": duplicate_review_count,
            "malformed_runs_lines": malformed_runs,
            "malformed_reviews_lines": malformed_reviews,
            "malformed_lines": malformed_runs + malformed_reviews,
            "version_filtered_runs": len(run_records) - len(version_selected),
        },
        "funnel": {
            **metrics["funnel"],
            "orphan_reviews": len(orphan_reviews),
        },
        "ineligible_reason_counts": ineligible_reason_counts,
        "excluded_by_reason": excluded_by_reason,
        "verdict_rates": metrics["verdict_rates"],
        "failure_breakdown": {
            "counts": metrics["failure_category_counts"],
            "percentages_of_evaluated_runs": metrics[
                "failure_category_percentages"
            ],
            "calibration_mismatch": metrics["calibration_mismatch"],
            "percentage_denominator": metrics["funnel"]["evaluated_runs"],
        },
        "latency_ms": metrics["latency_ms"],
        "review_coverage": {
            "evaluated_runs": len(evaluated_rows),
            "unreviewed_runs": len(unreviewed_rows),
            "percentage": _percentage(
                len(evaluated_rows),
                len(included_rows),
            ),
            "unreviewed_request_ids": [
                _request_id(row["run"]) for row in unreviewed_rows
            ],
        },
        "orphan_review_records": [
            {
                "request_id": _request_id(review),
                "case_id": review.get("case_id"),
                "human_decision": review.get("human_decision"),
                "reviewed_at": review.get("reviewed_at"),
            }
            for review in orphan_reviews
        ],
        "version_stratified_metrics": version_metrics,
    }

    output_dir = Path(out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "phase6_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    (output_dir / "phase6_actionable_cases.md").write_text(
        _build_markdown(actionable_rows),
        encoding="utf-8",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build offline failure-analysis reports from diagnosis and review JSONL logs."
    )
    parser.add_argument(
        "--runs-path",
        type=Path,
        default=DEFAULT_RUNS_PATH,
        help="Diagnosis-run JSONL path",
    )
    parser.add_argument(
        "--reviews-path",
        type=Path,
        default=DEFAULT_REVIEWS_PATH,
        help="Human-review JSONL path",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Directory for Phase 6 reports (default: reports/)",
    )
    parser.add_argument("--prompt-version", help="Only analyze this prompt version")
    parser.add_argument("--index-version", help="Only analyze this index version")
    parser.add_argument(
        "--include-ineligible",
        action="store_true",
        help="Include mock, auto-accepted, or otherwise ineligible records for debugging",
    )
    args = parser.parse_args()

    summary = run_analysis(
        args.runs_path,
        args.reviews_path,
        args.out_dir,
        prompt_version=args.prompt_version,
        index_version=args.index_version,
        include_ineligible=args.include_ineligible,
    )
    print(
        json.dumps(
            {
                "summary": str(args.out_dir / "phase6_summary.json"),
                "actionable_cases": str(
                    args.out_dir / "phase6_actionable_cases.md"
                ),
                "funnel": summary["funnel"],
                "malformed_lines": summary["records"]["malformed_lines"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
