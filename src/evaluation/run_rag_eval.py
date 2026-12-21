"""Run the approved dev retrieval set against the current RAG implementation."""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from ai.diagnoser import MockLLMClient, StructuredDiagnoser
from evaluation.evaluator import Evaluator
from rag.embedder import get_embedder
from rag.evaluation import RetrievalEvaluationQuery, evaluate_retrieval
from rag.ingest import CaseIngestor
from rag.integration import RAGIntegration
from rag.knowledge import KnowledgeIngestor
from rag.retriever import CaseRetriever
from rules.rule_engine import RuleContext, RuleEngine


def run_dev_evaluation(
    output_path: Path,
    use_faiss: Optional[bool] = None,
) -> Dict[str, Any]:
    dataset_path = PROJECT_ROOT / "data" / "retrieval_eval.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    dev_queries = dataset["dev"]
    cases = CaseIngestor.load_cases(str(PROJECT_ROOT / "data" / "cases.csv"))
    cases_by_id = {case.case_id: case for case in cases}

    model_started = time.perf_counter()
    embedder = get_embedder(use_mock=False)
    model_load_ms = (time.perf_counter() - model_started) * 1000

    knowledge_chunks = KnowledgeIngestor.load_project_chunks(str(PROJECT_ROOT))
    index_started = time.perf_counter()
    retriever = CaseRetriever(
        embedder,
        cases,
        knowledge_chunks=knowledge_chunks,
        use_faiss=use_faiss,
    )
    index_build_ms = (time.perf_counter() - index_started) * 1000

    retrieval_queries = [
        RetrievalEvaluationQuery(
            query_text=item["query_text"],
            relevant_chunk_ids=set(item["relevant_chunk_ids"]),
            exclude_case_ids=(
                {item["case_id"]} if item.get("case_id") is not None else set()
            ),
        )
        for item in dev_queries
    ]
    retrieval_metrics = evaluate_retrieval(retriever, retrieval_queries, k=5)
    first_relevant_ranks = []
    for item in dev_queries:
        exclude_ids = (
            {item["case_id"]} if item.get("case_id") is not None else set()
        )
        result = retriever.retrieve(
            item["query_text"],
            k=5,
            threshold=0.0,
            exclude_ids=exclude_ids,
        )
        relevant_ids = set(item["relevant_chunk_ids"])
        relevant_matches = [
            match
            for match in result.retrieved_knowledge
            if match.chunk.chunk_id in relevant_ids
        ]
        first_match = relevant_matches[0] if relevant_matches else None
        first_relevant_ranks.append(
            {
                "query_id": item["query_id"],
                "first_relevant_rank": first_match.rank if first_match else None,
                "first_relevant_chunk_id": (
                    first_match.chunk.chunk_id if first_match else None
                ),
                "first_relevant_source": (
                    first_match.chunk.source_path if first_match else None
                ),
            }
        )

    source_first_relevant_ranks: Dict[str, List[Dict[str, Any]]] = {}
    for item in first_relevant_ranks:
        source = item["first_relevant_source"]
        if source is None:
            continue
        source_first_relevant_ranks.setdefault(source, []).append(
            {
                "query_id": item["query_id"],
                "rank": item["first_relevant_rank"],
                "chunk_id": item["first_relevant_chunk_id"],
            }
        )

    integration = RAGIntegration(retriever)
    diagnoser = StructuredDiagnoser(llm_client=MockLLMClient())
    rule_engine = RuleEngine()
    evaluator = Evaluator()
    latencies_ms: List[float] = []
    diagnosis_results = []

    diagnosis_queries = [
        item for item in dev_queries if item.get("case_id") is not None
    ]
    for item in diagnosis_queries:
        case = cases_by_id[item["case_id"]]
        started = time.perf_counter()
        rules = rule_engine.run_rules_from_context(
            case.case_id,
            RuleContext.from_case(case.to_dict()),
        )
        retrieval = integration.retrieve_for_case(case, rules, k=5, threshold=0.0)
        diagnosis = diagnoser.diagnose(case, retrieval, rules)
        evaluated = evaluator.evaluate_case(case, diagnosis, rules)
        latencies_ms.append((time.perf_counter() - started) * 1000)
        diagnosis_results.append(
            {
                "query_id": item["query_id"],
                "case_id": item["case_id"],
                "correct_by_existing_heuristic": evaluated.ai_correct,
                "match_score": evaluated.ai_match_score,
            }
        )

    report = {
        "dataset_version": dataset["dataset_version"],
        "split_evaluated": "dev",
        "frozen_test_evaluated": False,
        "embedder_model": embedder.model_name,
        "generator": "MockLLMClient (offline; not a production LLM baseline)",
        "retriever_type": retriever.get_stats()["retriever_type"],
        "query_count": len(dev_queries),
        "diagnosis_query_count": len(diagnosis_queries),
        "retrieval_only_query_count": len(dev_queries) - len(diagnosis_queries),
        "knowledge_recall_at_5": retrieval_metrics["knowledge_recall_at_k"],
        "knowledge_mrr": retrieval_metrics["knowledge_mrr"],
        "first_relevant_ranks": first_relevant_ranks,
        "source_first_relevant_ranks": source_first_relevant_ranks,
        "missed_query_ids": [
            item["query_id"]
            for item in first_relevant_ranks
            if item["first_relevant_rank"] is None
        ],
        "case_recall_at_5": None,
        "case_mrr": None,
        "diagnosis_accuracy": (
            sum(
                result["correct_by_existing_heuristic"]
                for result in diagnosis_results
            )
            / len(diagnosis_results)
            if diagnosis_results
            else None
        ),
        "diagnosis_accuracy_method": (
            "Existing Evaluator heuristic; not human-judged accuracy."
        ),
        "model_load_ms": model_load_ms,
        "index_build_ms": index_build_ms,
        "mean_query_to_mock_diagnosis_ms": (
            statistics.mean(latencies_ms) if latencies_ms else None
        ),
        "median_query_to_mock_diagnosis_ms": (
            statistics.median(latencies_ms) if latencies_ms else None
        ),
        "per_query_ms": [
            {"query_id": item["query_id"], "latency_ms": latency}
            for item, latency in zip(diagnosis_queries, latencies_ms)
        ],
        "diagnosis_results": diagnosis_results,
        "open_limitations": [
            "No independent case-relevance labels were approved; case retrieval metrics are omitted.",
            "Diagnosis accuracy uses the existing lexical heuristic and mock generator.",
            "Latency excludes real external LLM inference.",
            "Frozen test data was not evaluated.",
        ],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate the approved dev RAG set; the frozen test split is not run."
    )
    parser.add_argument(
        "--output",
        default=str(PROJECT_ROOT / "outputs" / "retrieval_baseline_dev.json"),
        help="Path for the dev baseline report",
    )
    parser.add_argument(
        "--retriever",
        choices=("faiss", "numpy"),
        default="faiss",
        help="Vector search backend to evaluate",
    )
    args = parser.parse_args()
    report = run_dev_evaluation(
        Path(args.output),
        use_faiss=args.retriever == "faiss",
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
