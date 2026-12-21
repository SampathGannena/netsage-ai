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
import sys
from pathlib import Path
from typing import List


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_case_from_csv(case_id: str, csv_path: Path):
    from rag.ingest import CaseIngestor

    if not csv_path.exists():
        raise FileNotFoundError(f"cases.csv not found at {csv_path}")

    for case in CaseIngestor.load_cases(str(csv_path)):
        if case.case_id == case_id:
            return case
    raise ValueError(f"Case {case_id} not found in {csv_path}")


def save_ai_output_single(output: dict, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = []
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                data = []
        except Exception:
            data = []
    data.append(output)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=True), encoding="utf-8")


def append_evaluation_row(row: dict, csv_path: Path):
    import csv

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists()
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def main():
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
    parser.add_argument("--use-openai", action="store_true", help="Use OpenAI LLM client instead of mock (requires OPENAI_API_KEY)")
    parser.add_argument("--auto-accept", action="store_true", help="Automatically accept AI diagnoses (non-interactive)")
    args = parser.parse_args()
    if args.rerank and args.retrieval_mode != "hybrid":
        parser.error("--rerank requires --retrieval-mode hybrid")

    from rag.ingest import CaseIngestor
    from rag.knowledge import KnowledgeIngestor
    from rag.integration import RAGIntegration
    from rag.embedder import get_embedder, MockEmbedder
    from rag.retriever import CaseRetriever
    from rules.rule_engine import RuleEngine, RuleContext
    from ai.diagnoser import StructuredDiagnoser, OpenAILLMClient, MockLLMClient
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
    if args.use_openai:
        llm_client = OpenAILLMClient()
    else:
        llm_client = MockLLMClient()

    diagnoser = StructuredDiagnoser(llm_client=llm_client)
    reconciler = EvidenceReconciler()
    reviewer = HumanReviewer()
    evaluator = Evaluator()
    rule_engine = RuleEngine()

    def process_case(case_obj):
        # rules
        context = RuleContext.from_case(case_obj.to_dict())
        rule_results_local = rule_engine.run_rules_from_context(case_obj.case_id, context)

        # Retrieve from observed case evidence and rule failures, excluding self.
        retrieval = rag_integration.retrieve_for_case(
            case_obj,
            rule_results_local,
            k=5,
            threshold=0.0,
        )

        # diagnose
        diagnosis_local = diagnoser.diagnose(case_obj, retrieval, rule_results_local)

        # reconcile
        reconciliation_local = reconciler.reconcile(diagnosis_local, rule_results_local, retrieval, case_id=case_obj.case_id)

        # persist AI output
        ai_record_local = {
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
        print(json.dumps(diagnosis_local.model_dump(), indent=2))
        print(json.dumps(reconciliation_local.to_dict(), indent=2))

        # human review
        if args.auto_accept:
            review_local = reviewer.accept(diagnosis_local, reconciliation_local, reviewer="auto", notes="Auto-accepted", case_id=case_obj.case_id)
            print(f"{case_obj.case_id}: Auto-accepted.")
        else:
            # interactive per-case
            while True:
                decision = input(f"[{case_obj.case_id}] Enter human decision ([a]ccept / [e]dit / [r]eject): ").strip().lower()
                if decision in {"a", "e", "r"}:
                    break

            if decision == "a":
                review_local = reviewer.accept(diagnosis_local, reconciliation_local, reviewer="cli_user", notes="Accepted via CLI", case_id=case_obj.case_id)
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
        for c in all_cases:
            process_case(c)
    else:
        if not args.case:
            raise ValueError("Provide --case CASE_ID or use --all to process every case.")
        print(f"Loading case {args.case} from {cases_csv}")
        case = load_case_from_csv(args.case, cases_csv)
        process_case(case)


if __name__ == "__main__":
    main()
