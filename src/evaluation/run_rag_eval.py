"""Run the approved dev retrieval set against the current RAG implementation."""

import argparse
import json
import math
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
from rag.integration import RAGIntegration, RERANK_CANDIDATE_POOL_SIZE
from rag.knowledge import KnowledgeIngestor
from rag.reranker import RERANKER_MODEL_NAME
from rag.retriever import CaseRetriever
from rules.rule_engine import RuleContext, RuleEngine


def run_dev_evaluation(
    output_path: Path,
    use_faiss: Optional[bool] = None,
    search_mode: str = "vector",
    query_rewrite: bool = False,
    rerank: bool = False,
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
        search_mode=search_mode,
    )
    index_build_ms = (time.perf_counter() - index_started) * 1000
    integration = RAGIntegration(
        retriever,
        query_rewrite=query_rewrite,
        rerank=rerank,
    )
    baseline_integration = (
        RAGIntegration(retriever) if integration.rerank_enabled else None
    )
    embedder.embed_text("network troubleshooting warm-up")
    integration.warm_up()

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
    retrieval_metrics = evaluate_retrieval(
        retriever,
        retrieval_queries,
        k=5,
        retrieve_fn=integration.retrieve_ad_hoc,
    )
    baseline_retrieval_metrics = (
        evaluate_retrieval(
            retriever,
            retrieval_queries,
            k=5,
            retrieve_fn=baseline_integration.retrieve_ad_hoc,
        )
        if baseline_integration is not None
        else None
    )
    chunk_by_id = {chunk.chunk_id: chunk for chunk in knowledge_chunks}
    first_relevant_ranks = []
    retrieval_latencies_ms = []
    baseline_retrieval_latencies_ms = []
    rerank_latencies_ms = []
    rerank_pair_counts = []
    rerank_over_limit_pair_counts = []
    labeled_rank_changes = []
    labeled_chunks_fallen_out_of_top_5 = []
    for item in dev_queries:
        exclude_ids = (
            {item["case_id"]} if item.get("case_id") is not None else set()
        )
        top_k_result = integration.retrieve_ad_hoc(
            item["query_text"],
            k=5,
            threshold=0.0,
            exclude_ids=exclude_ids,
        )
        retrieval_latencies_ms.append(top_k_result.search_time_ms)
        rerank_latencies_ms.append(integration.last_rerank_latency_ms)
        rerank_pair_counts.append(integration.last_rerank_pair_count)
        rerank_over_limit_pair_counts.append(
            integration.last_rerank_over_limit_pair_count
        )
        top_k_ids = [
            match.chunk.chunk_id for match in top_k_result.retrieved_knowledge
        ]
        top_k_rank_by_id = {
            chunk_id: rank for rank, chunk_id in enumerate(top_k_ids, start=1)
        }

        full_result = integration.retrieve_ad_hoc(
            item["query_text"],
            k=len(knowledge_chunks),
            threshold=0.0,
            exclude_ids=exclude_ids,
        )
        full_rank_by_id = {
            match.chunk.chunk_id: rank
            for rank, match in enumerate(full_result.retrieved_knowledge, start=1)
        }
        if baseline_integration is not None:
            baseline_top_result = baseline_integration.retrieve_ad_hoc(
                item["query_text"],
                k=5,
                threshold=0.0,
                exclude_ids=exclude_ids,
            )
            baseline_retrieval_latencies_ms.append(
                baseline_top_result.search_time_ms
            )
            baseline_full_result = baseline_integration.retrieve_ad_hoc(
                item["query_text"],
                k=len(knowledge_chunks),
                threshold=0.0,
                exclude_ids=exclude_ids,
            )
            baseline_full_rank_by_id = {
                match.chunk.chunk_id: rank
                for rank, match in enumerate(
                    baseline_full_result.retrieved_knowledge,
                    start=1,
                )
            }
            baseline_top_rank_by_id = {
                match.chunk.chunk_id: rank
                for rank, match in enumerate(
                    baseline_top_result.retrieved_knowledge,
                    start=1,
                )
            }
            for chunk_id in item["relevant_chunk_ids"]:
                baseline_rank = baseline_full_rank_by_id.get(chunk_id)
                reranked_rank = full_rank_by_id.get(chunk_id)
                labeled_rank_changes.append(
                    {
                        "query_id": item["query_id"],
                        "chunk_id": chunk_id,
                        "source": chunk_by_id[chunk_id].source_path,
                        "hybrid_rank": baseline_rank,
                        "reranked_rank": reranked_rank,
                        "rank_delta": (
                            reranked_rank - baseline_rank
                            if baseline_rank is not None
                            and reranked_rank is not None
                            else None
                        ),
                        "hybrid_rank_at_5": baseline_top_rank_by_id.get(chunk_id),
                        "reranked_rank_at_5": top_k_rank_by_id.get(chunk_id),
                    }
                )
                if (
                    baseline_top_rank_by_id.get(chunk_id) is not None
                    and top_k_rank_by_id.get(chunk_id) is None
                ):
                    labeled_chunks_fallen_out_of_top_5.append(
                        {
                            "query_id": item["query_id"],
                            "chunk_id": chunk_id,
                            "source": chunk_by_id[chunk_id].source_path,
                        }
                    )
        relevant_chunk_ranks = [
            {
                "chunk_id": chunk_id,
                "source": chunk_by_id[chunk_id].source_path,
                "rank": full_rank_by_id.get(chunk_id),
                "rank_at_5": top_k_rank_by_id.get(chunk_id),
            }
            for chunk_id in item["relevant_chunk_ids"]
        ]
        ranked_relevant_chunks = sorted(
            (
                relevant
                for relevant in relevant_chunk_ranks
                if relevant["rank"] is not None
            ),
            key=lambda relevant: relevant["rank"],
        )
        first_relevant = (
            ranked_relevant_chunks[0] if ranked_relevant_chunks else None
        )
        first_relevant_ranks.append(
            {
                "query_id": item["query_id"],
                "first_relevant_rank": (
                    first_relevant["rank"] if first_relevant else None
                ),
                "first_relevant_rank_at_5": (
                    first_relevant["rank_at_5"] if first_relevant else None
                ),
                "first_relevant_chunk_id": (
                    first_relevant["chunk_id"] if first_relevant else None
                ),
                "first_relevant_source": (
                    first_relevant["source"] if first_relevant else None
                ),
                "relevant_chunk_ranks": relevant_chunk_ranks,
                "top_5_chunk_ids": top_k_ids,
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
                "rank_at_5": item["first_relevant_rank_at_5"],
            }
        )

    diagnoser = StructuredDiagnoser(llm_client=MockLLMClient())
    rule_engine = RuleEngine()
    evaluator = Evaluator()
    query_rewrite_comparison = (
        _evaluate_case_query_rewrite(
            dev_queries,
            cases_by_id,
            knowledge_chunks,
            retriever,
            rule_engine,
        )
        if query_rewrite
        else []
    )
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
        "search_mode": search_mode,
        "query_rewrite_enabled": query_rewrite,
        "rerank_requested": rerank,
        "rerank_enabled": integration.rerank_enabled,
        "reranker_model": (
            RERANKER_MODEL_NAME if integration.rerank_enabled else None
        ),
        "reranker_max_input_length": (
            integration.reranker.max_length if integration.rerank_enabled else None
        ),
        "rerank_candidate_pool_size": (
            RERANK_CANDIDATE_POOL_SIZE if integration.rerank_enabled else None
        ),
        "rerank_query_chunk_pair_count": (
            sum(rerank_pair_counts) if integration.rerank_enabled else None
        ),
        "rerank_over_input_limit_pair_count": (
            sum(rerank_over_limit_pair_counts)
            if integration.rerank_enabled
            else None
        ),
        "rerank_pairs_by_query": (
            [
                {
                    "query_id": item["query_id"],
                    "pair_count": pair_count,
                    "over_input_limit_pair_count": over_limit_count,
                }
                for item, pair_count, over_limit_count in zip(
                    dev_queries,
                    rerank_pair_counts,
                    rerank_over_limit_pair_counts,
                )
            ]
            if integration.rerank_enabled
            else []
        ),
        "rerank_comparison": (
            {
                "baseline": {
                    "knowledge_recall_at_5": baseline_retrieval_metrics[
                        "knowledge_recall_at_k"
                    ],
                    "knowledge_hit_at_5": baseline_retrieval_metrics[
                        "knowledge_hit_at_k"
                    ],
                    "knowledge_mrr": baseline_retrieval_metrics[
                        "knowledge_mrr"
                    ],
                    "knowledge_per_source_at_5": baseline_retrieval_metrics[
                        "knowledge_per_source"
                    ],
                    "mean_retrieval_latency_ms": statistics.mean(
                        baseline_retrieval_latencies_ms
                    ),
                    "p95_retrieval_latency_ms": _nearest_rank_percentile(
                        baseline_retrieval_latencies_ms,
                        95,
                    ),
                },
                "reranked": {
                    "knowledge_recall_at_5": retrieval_metrics[
                        "knowledge_recall_at_k"
                    ],
                    "knowledge_hit_at_5": retrieval_metrics[
                        "knowledge_hit_at_k"
                    ],
                    "knowledge_mrr": retrieval_metrics["knowledge_mrr"],
                    "knowledge_per_source_at_5": retrieval_metrics[
                        "knowledge_per_source"
                    ],
                    "mean_retrieval_latency_ms": statistics.mean(
                        retrieval_latencies_ms
                    ),
                    "p95_retrieval_latency_ms": _nearest_rank_percentile(
                        retrieval_latencies_ms,
                        95,
                    ),
                    "mean_reranker_latency_ms": statistics.mean(
                        rerank_latencies_ms
                    ),
                    "p95_reranker_latency_ms": _nearest_rank_percentile(
                        rerank_latencies_ms,
                        95,
                    ),
                },
                "mean_retrieval_latency_cost_ms": (
                    statistics.mean(retrieval_latencies_ms)
                    - statistics.mean(baseline_retrieval_latencies_ms)
                ),
                "p95_retrieval_latency_cost_ms": (
                    _nearest_rank_percentile(retrieval_latencies_ms, 95)
                    - _nearest_rank_percentile(
                        baseline_retrieval_latencies_ms,
                        95,
                    )
                ),
                "labeled_chunk_rank_changes": labeled_rank_changes,
                "labeled_chunks_fallen_out_of_top_5": (
                    labeled_chunks_fallen_out_of_top_5
                ),
            }
            if baseline_retrieval_metrics is not None
            else None
        ),
        "query_rewrite_method": "Deterministic evidence extraction; no LLM calls.",
        "query_count": len(dev_queries),
        "diagnosis_query_count": len(diagnosis_queries),
        "retrieval_only_query_count": len(dev_queries) - len(diagnosis_queries),
        "knowledge_recall_at_5": retrieval_metrics["knowledge_recall_at_k"],
        "knowledge_hit_at_5": retrieval_metrics["knowledge_hit_at_k"],
        "knowledge_mean_query_recall_at_5": retrieval_metrics[
            "knowledge_mean_query_recall_at_k"
        ],
        "knowledge_labeled_chunk_count": retrieval_metrics[
            "knowledge_relevant_chunk_count"
        ],
        "knowledge_found_chunk_count": retrieval_metrics[
            "knowledge_found_chunk_count"
        ],
        "knowledge_per_source_at_5": retrieval_metrics["knowledge_per_source"],
        "knowledge_mrr": retrieval_metrics["knowledge_mrr"],
        "case_query_rewrite_comparison": query_rewrite_comparison,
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
        "mean_retrieval_latency_ms": statistics.mean(retrieval_latencies_ms),
        "median_retrieval_latency_ms": statistics.median(retrieval_latencies_ms),
        "p95_retrieval_latency_ms": _nearest_rank_percentile(
            retrieval_latencies_ms,
            95,
        ),
        "retrieval_latency_warmup": (
            "The embedder and, when enabled, cross-encoder were warmed before "
            "the per-query latency sample."
        ),
        "p95_method": "Nearest-rank percentile.",
        "per_query_retrieval_ms": [
            {
                "query_id": item["query_id"],
                "latency_ms": latency,
                "reranker_latency_ms": (
                    rerank_latencies_ms[index]
                    if integration.rerank_enabled
                    else None
                ),
            }
            for index, (item, latency) in enumerate(
                zip(dev_queries, retrieval_latencies_ms)
            )
        ],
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
            "Query rewrite comparison covers only four case-linked dev queries; this is too few to prove a benefit.",
        ],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _nearest_rank_percentile(
    values: List[float],
    percentile: int,
) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100 * len(ordered)))
    return ordered[rank - 1]


def _evaluate_case_query_rewrite(
    dev_queries: List[Dict[str, Any]],
    cases_by_id: Dict[str, Any],
    knowledge_chunks: List[Any],
    retriever: CaseRetriever,
    rule_engine: RuleEngine,
) -> List[Dict[str, Any]]:
    """Compare single-query and rewritten retrieval for case-linked dev labels."""
    baseline = RAGIntegration(retriever, query_rewrite=False)
    rewritten = RAGIntegration(retriever, query_rewrite=True)
    chunk_by_id = {chunk.chunk_id: chunk for chunk in knowledge_chunks}
    comparisons = []

    for item in dev_queries:
        case_id = item.get("case_id")
        if case_id is None:
            continue
        case = cases_by_id[case_id]
        rules = rule_engine.run_rules_from_context(
            case.case_id,
            RuleContext.from_case(case.to_dict()),
        )
        before_queries = baseline.build_queries_for_case(case, rules)
        after_queries = rewritten.build_queries_for_case(case, rules)
        before_result = baseline.retrieve_for_case(
            case,
            rules,
            k=len(knowledge_chunks),
            threshold=0.0,
        )
        after_result = rewritten.retrieve_for_case(
            case,
            rules,
            k=len(knowledge_chunks),
            threshold=0.0,
        )
        before_rank_by_id = {
            match.chunk.chunk_id: rank
            for rank, match in enumerate(before_result.retrieved_knowledge, 1)
        }
        after_rank_by_id = {
            match.chunk.chunk_id: rank
            for rank, match in enumerate(after_result.retrieved_knowledge, 1)
        }
        relevant_ranks = []
        for chunk_id in item["relevant_chunk_ids"]:
            before_rank = before_rank_by_id.get(chunk_id)
            after_rank = after_rank_by_id.get(chunk_id)
            change = (
                None
                if before_rank is None or after_rank is None
                else after_rank - before_rank
            )
            if before_rank is None and after_rank is not None:
                rank_change = "improved"
            elif before_rank is not None and after_rank is None:
                rank_change = "worsened"
            elif before_rank is None:
                rank_change = "unretrieved"
            elif after_rank < before_rank:
                rank_change = "improved"
            elif after_rank > before_rank:
                rank_change = "worsened"
            else:
                rank_change = "unchanged"
            relevant_ranks.append(
                {
                    "chunk_id": chunk_id,
                    "source": chunk_by_id[chunk_id].source_path,
                    "before_rank": before_rank,
                    "after_rank": after_rank,
                    "rank_delta": change,
                    "rank_change": rank_change,
                }
            )
        comparisons.append(
            {
                "query_id": item["query_id"],
                "case_id": case_id,
                "before_queries": before_queries,
                "after_queries": after_queries,
                "before_top_5_chunk_ids": [
                    match.chunk.chunk_id
                    for match in before_result.retrieved_knowledge[:5]
                ],
                "after_top_5_chunk_ids": [
                    match.chunk.chunk_id
                    for match in after_result.retrieved_knowledge[:5]
                ],
                "relevant_chunk_ranks": relevant_ranks,
            }
        )
    return comparisons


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
    parser.add_argument(
        "--search-mode",
        choices=("vector", "bm25", "hybrid"),
        default="vector",
        help="Retrieval strategy to evaluate",
    )
    parser.add_argument(
        "--query-rewrite",
        action="store_true",
        help="Use focused case queries in diagnosis evaluation",
    )
    parser.add_argument(
        "--rerank",
        action="store_true",
        help="Rerank the top 30 fused hybrid knowledge candidates",
    )
    args = parser.parse_args()
    if args.rerank and args.search_mode != "hybrid":
        parser.error("--rerank requires --search-mode hybrid")
    report = run_dev_evaluation(
        Path(args.output),
        use_faiss=args.retriever == "faiss",
        search_mode=args.search_mode,
        query_rewrite=args.query_rewrite,
        rerank=args.rerank,
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
