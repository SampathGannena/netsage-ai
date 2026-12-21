"""Relevance metrics for labeled, held-out RAG retrieval queries."""

from dataclasses import dataclass, field
from typing import Dict, List, Set

from .retriever import CaseRetriever


@dataclass
class RetrievalEvaluationQuery:
    """A query with independently labeled relevant corpus records."""

    query_text: str
    relevant_case_ids: Set[str] = field(default_factory=set)
    relevant_chunk_ids: Set[str] = field(default_factory=set)
    exclude_case_ids: Set[str] = field(default_factory=set)


def evaluate_retrieval(
    retriever: CaseRetriever,
    queries: List[RetrievalEvaluationQuery],
    k: int = 5,
) -> Dict[str, float]:
    """Calculate per-corpus Recall@k and MRR for labeled queries."""
    if k < 1:
        raise ValueError("k must be at least one")
    if not queries:
        raise ValueError("At least one labeled evaluation query is required")

    case_recalls = []
    case_reciprocal_ranks = []
    knowledge_recalls = []
    knowledge_reciprocal_ranks = []

    for query in queries:
        result = retriever.retrieve(
            query.query_text,
            k=k,
            threshold=0.0,
            exclude_ids=query.exclude_case_ids,
        )
        case_ids = [item.case.case_id for item in result.retrieved_cases]
        chunk_ids = [item.chunk.chunk_id for item in result.retrieved_knowledge]
        _record_metrics(
            query.relevant_case_ids,
            case_ids,
            case_recalls,
            case_reciprocal_ranks,
        )
        _record_metrics(
            query.relevant_chunk_ids,
            chunk_ids,
            knowledge_recalls,
            knowledge_reciprocal_ranks,
        )

    return {
        "queries_evaluated": float(len(queries)),
        "case_queries_evaluated": float(len(case_recalls)),
        "case_recall_at_k": _mean(case_recalls),
        "case_mrr": _mean(case_reciprocal_ranks),
        "knowledge_queries_evaluated": float(len(knowledge_recalls)),
        "knowledge_recall_at_k": _mean(knowledge_recalls),
        "knowledge_mrr": _mean(knowledge_reciprocal_ranks),
        "k": float(k),
    }


def _record_metrics(
    relevant_ids: Set[str],
    retrieved_ids: List[str],
    recalls: List[float],
    reciprocal_ranks: List[float],
) -> None:
    if not relevant_ids:
        return
    hits = relevant_ids.intersection(retrieved_ids)
    recalls.append(len(hits) / len(relevant_ids))
    reciprocal_ranks.append(
        next(
            (1.0 / rank for rank, item_id in enumerate(retrieved_ids, 1) if item_id in relevant_ids),
            0.0,
        )
    )


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0
