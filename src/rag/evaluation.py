"""Relevance metrics for labeled, held-out RAG retrieval queries."""

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from .models import RetrievalResult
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
    retrieve_fn: Optional[
        Callable[[str, int, float, Optional[Set[str]]], RetrievalResult]
    ] = None,
) -> Dict[str, Any]:
    """Calculate chunk-level Recall@k, query-level Hit@k, and MRR."""
    if k < 1:
        raise ValueError("k must be at least one")
    if not queries:
        raise ValueError("At least one labeled evaluation query is required")

    case_records: List[Tuple[float, float, int, int]] = []
    knowledge_records: List[Tuple[float, float, int, int]] = []
    knowledge_records_by_source: Dict[
        str, List[Tuple[float, float, int, int]]
    ] = {}
    source_by_chunk_id = {
        chunk.chunk_id: chunk.source_path for chunk in retriever.knowledge_chunks
    }
    retrieve = retrieve_fn or retriever.retrieve

    for query in queries:
        result = retrieve(
            query.query_text,
            k=k,
            threshold=0.0,
            exclude_ids=query.exclude_case_ids,
        )
        case_ids = [item.case.case_id for item in result.retrieved_cases]
        chunk_ids = [item.chunk.chunk_id for item in result.retrieved_knowledge]
        case_record = _record_metrics(query.relevant_case_ids, case_ids)
        if case_record is not None:
            case_records.append(case_record)

        unknown_chunk_ids = query.relevant_chunk_ids - set(source_by_chunk_id)
        if unknown_chunk_ids:
            raise ValueError(
                "Relevant knowledge chunk IDs are not indexed: "
                f"{sorted(unknown_chunk_ids)}"
            )
        knowledge_record = _record_metrics(
            query.relevant_chunk_ids, chunk_ids
        )
        if knowledge_record is not None:
            knowledge_records.append(knowledge_record)

        sources = {
            source_by_chunk_id[chunk_id] for chunk_id in query.relevant_chunk_ids
        }
        for source in sources:
            relevant_source_ids = {
                chunk_id
                for chunk_id in query.relevant_chunk_ids
                if source_by_chunk_id[chunk_id] == source
            }
            source_record = _record_metrics(relevant_source_ids, chunk_ids)
            if source_record is not None:
                knowledge_records_by_source.setdefault(source, []).append(
                    source_record
                )

    case_metrics = _summarize_records(case_records)
    knowledge_metrics = _summarize_records(knowledge_records)
    return {
        "queries_evaluated": float(len(queries)),
        "case_queries_evaluated": float(len(case_records)),
        "case_recall_at_k": case_metrics["recall_at_k"],
        "case_hit_at_k": case_metrics["hit_at_k"],
        "case_mean_query_recall_at_k": case_metrics["mean_query_recall_at_k"],
        "case_mrr": _mean([record[1] for record in case_records]),
        "knowledge_queries_evaluated": float(len(knowledge_records)),
        "knowledge_recall_at_k": knowledge_metrics["recall_at_k"],
        "knowledge_hit_at_k": knowledge_metrics["hit_at_k"],
        "knowledge_mean_query_recall_at_k": knowledge_metrics[
            "mean_query_recall_at_k"
        ],
        "knowledge_relevant_chunk_count": sum(
            record[3] for record in knowledge_records
        ),
        "knowledge_found_chunk_count": sum(
            record[2] for record in knowledge_records
        ),
        "knowledge_mrr": _mean([record[1] for record in knowledge_records]),
        "knowledge_per_source": {
            source: _summarize_records(records)
            for source, records in sorted(knowledge_records_by_source.items())
        },
        "k": float(k),
    }


def _record_metrics(
    relevant_ids: Set[str],
    retrieved_ids: List[str],
) -> Optional[Tuple[float, float, int, int]]:
    if not relevant_ids:
        return None
    hits = relevant_ids.intersection(retrieved_ids)
    reciprocal_rank = next(
        (
            1.0 / rank
            for rank, item_id in enumerate(retrieved_ids, 1)
            if item_id in relevant_ids
        ),
        0.0,
    )
    return len(hits) / len(relevant_ids), reciprocal_rank, len(hits), len(relevant_ids)


def _summarize_records(
    records: List[Tuple[float, float, int, int]],
) -> Dict[str, float]:
    relevant_count = sum(record[3] for record in records)
    found_count = sum(record[2] for record in records)
    return {
        "recall_at_k": found_count / relevant_count if relevant_count else 0.0,
        "hit_at_k": (
            sum(record[2] > 0 for record in records) / len(records)
            if records
            else 0.0
        ),
        "mean_query_recall_at_k": _mean([record[0] for record in records]),
        "mrr": _mean([record[1] for record in records]),
        "queries_evaluated": float(len(records)),
        "labeled_chunk_count": float(relevant_count),
        "found_chunk_count": float(found_count),
    }


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0
