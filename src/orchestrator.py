"""End-to-end orchestrator for Phase 9.

Usage:
    python src/orchestrator.py --case CASE_ID

This script runs the full demo flow for one case:
 - Load case from data/cases.csv
 - Build the selected retriever over cases and knowledge documents
 - Run deterministic rule checks
 - Call StructuredDiagnoser (mock LLM)
 - Reconcile AI vs rules/RAG
 - Prompt a human reviewer to Accept/Edit/Reject
 - Save AI outputs and human review logs
 - Append per-case evaluation row to outputs/evaluation_results.csv

The script is safe: it never applies any network configuration.
"""

import argparse
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_dotenv_if_present(dotenv_path: Path = ROOT / ".env") -> None:
    """Load KEY=VALUE entries without overriding variables from the process."""
    path = Path(dotenv_path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _build_llm_client(use_openai: bool, use_live_llm: bool) -> Any:
    """Select the configured live provider or the deterministic mock."""
    from ai.diagnoser import MockLLMClient, create_llm_client

    if use_openai or use_live_llm:
        return create_llm_client()
    return MockLLMClient()


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _process_all_cases(
    cases: List[Any],
    process_case: Callable[[Any], None],
) -> int:
    failed_case_ids = []
    for case in cases:
        try:
            process_case(case)
        except Exception as exc:
            case_id = getattr(case, "case_id", "unknown")
            failed_case_ids.append(str(case_id))
            print(
                f"Case {case_id} failed ({type(exc).__name__}); continuing.",
                file=sys.stderr,
            )

    if failed_case_ids:
        print(
            "Batch completed with failures: " + ", ".join(failed_case_ids),
            file=sys.stderr,
        )
        return 1
    return 0


def _phase5_model_metadata(
    diagnoser: Any,
    embedding_model: str,
    auto_accept: bool,
) -> Dict[str, Any]:
    return {
        "llm_provider": diagnoser.llm_provider,
        "llm_model": diagnoser.llm_model,
        "embedding_model": embedding_model,
        "is_mock_llm": diagnoser.is_mock_llm,
        "failure_analysis_eligible": (
            not diagnoser.is_mock_llm and not auto_accept
        ),
    }


def load_case_from_csv(case_id: str, csv_path: Path):
    from rag.ingest import CaseIngestor

    if not csv_path.exists():
        raise FileNotFoundError(f"cases.csv not found at {csv_path}")

    for case in CaseIngestor.load_cases(str(csv_path)):
        if case.case_id == case_id:
            return case
    raise ValueError(f"Case {case_id} not found in {csv_path}")


def save_ai_output_single(output: dict, path: Path):
    from rag.diagnosis_logging import redact_sensitive_data

    path.parent.mkdir(parents=True, exist_ok=True)
    data = []
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                data = []
        except Exception:
            data = []
    data.append(redact_sensitive_data(output))
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True), encoding="utf-8")


def append_evaluation_row(row: dict, csv_path: Path):
    import csv

    from rag.diagnosis_logging import redact_sensitive_data

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(redact_sensitive_data(row))


def main():
    load_dotenv_if_present()
    parser = argparse.ArgumentParser(description="Run end-to-end NetSage AI workflow for a case or all cases")
    parser.add_argument("--case", help="case_id to run through the workflow (omit with --all)")
    parser.add_argument("--all", action="store_true", help="Run the workflow for all cases in data/cases.csv")
    parser.add_argument("--use-faiss", action="store_true", help="Use FAISS index (requires faiss-cpu installed)")
    parser.add_argument(
        "--retrieval-mode",
        choices=("vector", "bm25", "hybrid"),
        default="hybrid",
        help="Choose vector, BM25, or hybrid retrieval (default: hybrid)",
    )
    parser.add_argument(
        "--retrieval-k",
        type=_positive_int,
        default=5,
        help="Number of similar cases and knowledge chunks to pass to diagnosis (default: 5)",
    )
    parser.add_argument(
        "--query-rewrite",
        action="store_true",
        help="Retrieve with focused evidence and rule-failure queries",
    )
    parser.add_argument(
        "--rerank",
        action="store_true",
        help="Rerank fused hybrid knowledge candidates with a cross-encoder",
    )
    parser.add_argument(
        "--mock-embedder",
        action="store_true",
        help="Use deterministic lexical test embeddings instead of the real model",
    )
    parser.add_argument(
        "--use-embedder",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--use-openai",
        action="store_true",
        help="Use the LLM_PROVIDER-configured live client (legacy flag; defaults to OpenAI)",
    )
    parser.add_argument(
        "--use-live-llm",
        action="store_true",
        help="Use the live provider selected by LLM_PROVIDER",
    )
    parser.add_argument("--auto-accept", action="store_true", help="Automatically accept AI diagnoses (non-interactive)")
    args = parser.parse_args()
    if args.rerank and args.retrieval_mode != "hybrid":
        parser.error("--rerank requires --retrieval-mode hybrid")

    from rag.ingest import CaseIngestor
    from rag.knowledge import KnowledgeIngestor
    from rag.integration import RAGIntegration
    from rag.embedder import get_embedder, MockEmbedder
    from rag.diagnosis_logging import (
        DiagnosisRunLogger,
        build_index_version,
        redact_sensitive_data,
    )
    from rag.retriever import CaseRetriever
    from rules.rule_engine import RuleEngine, RuleContext
    from ai.diagnoser import StructuredDiagnoser, OpenAILLMClient
    from reconciliation.reconciler import EvidenceReconciler
    from review.reviewer import HumanReviewer
    from evaluation.evaluator import Evaluator

    cases_csv = ROOT / "data" / "cases.csv"
    outputs_dir = ROOT / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    ai_out_path = outputs_dir / "ai_diagnoses.json"
    eval_csv = outputs_dir / "evaluation_results.csv"

    # Build common components that can be reused per-case

    # Load all cases to build retriever index
    all_cases = CaseIngestor.load_cases(str(cases_csv))
    knowledge_chunks = KnowledgeIngestor.load_project_chunks(str(ROOT))

    if args.mock_embedder:
        embedder = MockEmbedder(dimension=384)
        print("Using deterministic lexical test embeddings; retrieval is not semantic.")
    else:
        embedder = get_embedder(use_mock=False)
    retriever = CaseRetriever(
        embedder,
        all_cases,
        knowledge_chunks=knowledge_chunks,
        use_faiss=True if args.use_faiss else None,
        search_mode=args.retrieval_mode,
    )
    embedding_model = str(getattr(embedder, "model_name", type(embedder).__name__))
    index_version = build_index_version(retriever, embedding_model)
    diagnosis_logger = DiagnosisRunLogger(
        outputs_dir / "logs" / "diagnosis_runs.jsonl"
    )
    print(
        "Indexed "
        f"{len(all_cases)} cases and {len(knowledge_chunks)} knowledge chunks "
        f"using {retriever.get_stats()['retriever_type']} "
        f"with {retriever.search_mode} search."
    )
    rag_integration = RAGIntegration(
        retriever,
        query_rewrite=args.query_rewrite,
        rerank=args.rerank,
    )

    # Prepare shared components
    # LLM client selection
    llm_client = _build_llm_client(args.use_openai, args.use_live_llm)

    diagnoser = StructuredDiagnoser(llm_client=llm_client)
    reconciler = EvidenceReconciler()
    reviewer = HumanReviewer()
    evaluator = Evaluator()
    rule_engine = RuleEngine()

    def process_case(case_obj):
        request_id = str(uuid.uuid4())
        started = time.perf_counter()
        run_record = {
            "request_id": request_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "case_id": case_obj.case_id,
            "queries": [],
            "retrieval_mode": retriever.search_mode,
            "retrieval_k": args.retrieval_k,
            "config_flags": {
                "query_rewrite": args.query_rewrite,
                "rerank_requested": args.rerank,
                "rerank_enabled": rag_integration.rerank_enabled,
                "mock_embedder": args.mock_embedder,
                "use_faiss": retriever.use_faiss,
                "use_openai": isinstance(llm_client, OpenAILLMClient),
                "use_live_llm": not diagnoser.is_mock_llm,
                "auto_accept": args.auto_accept,
            },
            "retrieved_chunk_ids": [],
            "prompt_version": None,
            "prompt_hash": None,
            "index_version": index_version,
            **_phase5_model_metadata(
                diagnoser,
                embedding_model,
                args.auto_accept,
            ),
            "raw_output": None,
            "parsed_output": None,
            "validation_status": "not_run",
            "errors": [],
            "retrieval_latency_ms": None,
            "end_to_end_latency_ms": None,
        }
        stage = "rule_check"
        diagnosis_called = False
        retrieval_started = None

        def append_run_record():
            if diagnosis_called:
                telemetry = diagnoser.last_run
                for field in (
                    "prompt_version",
                    "prompt_hash",
                    "raw_output",
                    "parsed_output",
                    "validation_status",
                ):
                    run_record[field] = telemetry.get(field)
                run_record["errors"].extend(telemetry.get("errors", []))
                run_record.update(
                    _phase5_model_metadata(
                        diagnoser,
                        embedding_model,
                        args.auto_accept,
                    )
                )
            run_record["end_to_end_latency_ms"] = (
                time.perf_counter() - started
            ) * 1000
            diagnosis_logger.append_safely(run_record)

        try:
            context = RuleContext.from_case(case_obj.to_dict())
            rule_results_local = rule_engine.run_rules_from_context(
                case_obj.case_id,
                context,
            )

            stage = "retrieval"
            run_record["queries"] = rag_integration.build_queries_for_case(
                case_obj,
                rule_results_local,
            )
            retrieval_started = time.perf_counter()
            retrieval = rag_integration.retrieve_for_case(
                case_obj,
                rule_results_local,
                k=args.retrieval_k,
                threshold=0.0,
            )
            run_record["retrieval_latency_ms"] = retrieval.search_time_ms
            run_record["retrieved_chunk_ids"] = [
                {
                    "chunk_id": item.chunk.chunk_id,
                    "rank": item.rank,
                }
                for item in retrieval.retrieved_knowledge
            ]

            stage = "diagnosis"
            diagnosis_called = True
            diagnosis_local = diagnoser.diagnose(
                case_obj,
                retrieval,
                rule_results_local,
            )
        except Exception as exc:
            if retrieval_started is not None and run_record["retrieval_latency_ms"] is None:
                run_record["retrieval_latency_ms"] = (
                    time.perf_counter() - retrieval_started
                ) * 1000
            run_record["errors"].append(
                {
                    "stage": stage,
                    "type": type(exc).__name__,
                    "message": str(exc),
                }
            )
            append_run_record()
            raise

        append_run_record()

        # reconcile
        reconciliation_local = reconciler.reconcile(diagnosis_local, rule_results_local, retrieval, case_id=case_obj.case_id)

        # persist AI output
        ai_record_local = {
            "request_id": request_id,
            "case_id": case_obj.case_id,
            "diagnosis": diagnosis_local.model_dump(),
            "rule_results": rule_results_local.to_dict(),
            "retrieval": retrieval.to_dict(),
            "reconciliation": reconciliation_local.to_dict(),
        }
        save_ai_output_single(ai_record_local, ai_out_path)
        print(f"AI diagnosis saved for {case_obj.case_id} to {ai_out_path}")

        # present summaries
        print(f"\n=== Case {case_obj.case_id} ===")
        print(
            json.dumps(
                redact_sensitive_data(diagnosis_local.model_dump()),
                indent=2,
            )
        )
        print(
            json.dumps(
                redact_sensitive_data(reconciliation_local.to_dict()),
                indent=2,
            )
        )

        # human review
        if args.auto_accept:
            review_local = reviewer.accept(
                diagnosis_local,
                reconciliation_local,
                reviewer="auto",
                notes="Auto-accepted",
                case_id=case_obj.case_id,
                request_id=request_id,
            )
            print(f"{case_obj.case_id}: Auto-accepted.")
        else:
            # interactive per-case
            while True:
                decision = input(f"[{case_obj.case_id}] Enter human decision ([a]ccept / [e]dit / [r]eject): ").strip().lower()
                if decision in {"a", "e", "r"}:
                    break

            if decision == "a":
                review_local = reviewer.accept(
                    diagnosis_local,
                    reconciliation_local,
                    reviewer="cli_user",
                    notes="Accepted via CLI",
                    case_id=case_obj.case_id,
                    request_id=request_id,
                )
                print(f"{case_obj.case_id}: Accepted.")
            elif decision == "e":
                human_correction = input("Enter corrected diagnosis summary: ").strip()
                correction_reason = input("Reason for correction: ").strip()
                final_diagnosis_text = input("Final diagnosis JSON or short summary: ").strip()
                review_local = reviewer.edit(
                    diagnosis_local,
                    human_correction=human_correction,
                    correction_reason=correction_reason,
                    final_diagnosis=final_diagnosis_text,
                    reconciliation=reconciliation_local,
                    reviewer="cli_user",
                    notes="Edited via CLI",
                    case_id=case_obj.case_id,
                    request_id=request_id,
                )
                print(f"{case_obj.case_id}: Edited and recorded.")
            else:
                correction_reason = input("Reason for rejection: ").strip()
                human_correction = input("Optional human correction summary: ").strip()
                review_local = reviewer.reject(
                    diagnosis_local,
                    correction_reason=correction_reason,
                    human_correction=human_correction,
                    reconciliation=reconciliation_local,
                    reviewer="cli_user",
                    notes="Rejected via CLI",
                    case_id=case_obj.case_id,
                    request_id=request_id,
                )
                print(f"{case_obj.case_id}: Rejected and recorded.")

        # evaluation
        eval_row_local = evaluator.evaluate_case(case_obj, diagnosis_local, rule_results_local, reconciliation_local, review_local)
        append_evaluation_row(eval_row_local.to_dict(), eval_csv)
        print(f"Evaluation row appended for {case_obj.case_id} to {eval_csv}")

        # verification note
        print(f"Recommended next command: {diagnosis_local.next_command}")

    # Decide single or batch
    if args.all:
        return _process_all_cases(all_cases, process_case)
    else:
        if not args.case:
            raise ValueError("Provide --case CASE_ID or use --all to process every case.")
        print(f"Loading case {args.case} from {cases_csv}")
        case = load_case_from_csv(args.case, cases_csv)
        process_case(case)
    return 0


if __name__ == "__main__":
    main()
