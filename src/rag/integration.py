"""
RAG Integration - Connect rule checker results with knowledge base retrieval.

This module integrates Phase 3 (Python Rule Checker) with Phase 4 (RAG Knowledge Base),
allowing rule results to inform similarity search and retrieval.
"""

import time
import warnings
from typing import List, Dict, Any, Optional, Set, Sequence

from .models import CaseData, RetrievedKnowledge, RetrievalResult
from .retriever import CaseRetriever
from .reranker import CrossEncoderReranker, Reranker

from rules.models import AllRulesResult, RuleCheckStatus


RERANK_CANDIDATE_POOL_SIZE = 30


class RAGIntegration:
    """Integrate rule checker results with RAG retrieval."""
    
    def __init__(
        self,
        retriever: CaseRetriever,
        query_rewrite: bool = False,
        rerank: bool = False,
        reranker: Optional[Reranker] = None,
    ):
        """
        Initialize integration.
        
        Args:
            retriever: CaseRetriever instance
            query_rewrite: Retrieve with focused evidence and rule-failure queries.
            rerank: Rerank hybrid candidates with the cross-encoder.
        """
        self.retriever = retriever
        self.query_rewrite = query_rewrite
        self.rerank_requested = rerank
        self.rerank_enabled = False
        self.reranker: Optional[Reranker] = None
        self.last_rerank_pair_count = 0
        self.last_rerank_over_limit_pair_count = 0
        self.last_rerank_latency_ms = 0.0
        if rerank:
            if retriever.search_mode != "hybrid":
                raise ValueError("Cross-encoder reranking requires hybrid search")
            try:
                self.reranker = reranker or CrossEncoderReranker()
            except Exception as exc:
                warnings.warn(
                    "Could not load cross-encoder model "
                    f"{CrossEncoderReranker.model_name}: {type(exc).__name__}; "
                    "falling back to hybrid retrieval.",
                    RuntimeWarning,
                    stacklevel=2,
                )
            else:
                self.rerank_enabled = True
    
    def build_query_from_rules(self, rule_results: AllRulesResult) -> str:
        """
        Build a search query from rule checker results.
        
        This creates a meaningful query string from which rules failed,
        enabling similarity search to find historical cases with similar issues.
        
        Args:
            rule_results: AllRulesResult from rule checker
        
        Returns:
            Query string for similarity search
        """
        query_parts = [
            f"Overall Status: {rule_results.overall_status}",
            f"Pass Rate: {rule_results.pass_rate:.1f}%",
        ]
        
        # Add failed rules
        failed_rules = [r for r in rule_results.results if r.status == RuleCheckStatus.FAIL]
        if failed_rules:
            query_parts.append(f"Failed Rules: {len(failed_rules)}")
            for rule in failed_rules:
                query_parts.append(f"  - {rule.rule_name}: {rule.evidence}")
        
        # Add unknown rules
        unknown_rules = [r for r in rule_results.results if r.status == RuleCheckStatus.UNKNOWN]
        if unknown_rules:
            query_parts.append(f"Unknown Rules: {len(unknown_rules)}")
            for rule in unknown_rules:
                query_parts.append(f"  - {rule.rule_name}")
        
        return "\n".join(query_parts)
    
    def retrieve_similar_to_rules(
        self,
        rule_results: AllRulesResult,
        k: int = 5,
        threshold: float = 0.0,
        active_case: Optional[CaseData] = None,
        lab_ids: Optional[Set[str]] = None,
    ) -> RetrievalResult:
        """
        Retrieve similar cases based on rule checker results.
        
        Args:
            rule_results: AllRulesResult from rule checker
            k: Number of results to return
            threshold: Minimum similarity score
            active_case: Current case to exclude from retrieval
            lab_ids: Case IDs associated with the active lab(s) to exclude
        
        Returns:
            RetrievalResult with similar cases
        """
        # Build query from rules
        query = self.build_query_from_rules(rule_results)
        exclude_ids = self._exclusion_ids(active_case, lab_ids)
        if rule_results.case_id:
            exclude_ids.add(rule_results.case_id)
        if self.query_rewrite:
            focused_queries = [
                f"{result.rule_name}: {result.evidence}"
                for result in rule_results.results
                if result.status == RuleCheckStatus.FAIL
            ]
            queries = self._deduplicate_queries([query, *focused_queries])
        else:
            queries = [query]
        return self._retrieve_for_queries(
            queries,
            k=k,
            threshold=threshold,
            exclude_ids=exclude_ids or None,
        )

    def retrieve_for_case(
        self,
        case: CaseData,
        rule_results: AllRulesResult,
        k: int = 5,
        threshold: float = 0.0,
        lab_ids: Optional[Set[str]] = None,
    ) -> RetrievalResult:
        """Retrieve with observed case evidence and failed-rule signals."""
        queries = self.build_queries_for_case(case, rule_results)
        exclude_ids = self._exclusion_ids(case, lab_ids)
        return self._retrieve_for_queries(
            queries,
            k=k,
            threshold=threshold,
            exclude_ids=exclude_ids,
        )

    def build_queries_for_case(
        self,
        case: CaseData,
        rule_results: AllRulesResult,
    ) -> List[str]:
        """Build the original evidence query plus deduplicated focused queries."""
        query_parts = [case.to_embedding_text()]
        failed_rules = [
            result
            for result in rule_results.results
            if result.status == RuleCheckStatus.FAIL
        ]
        query_parts.extend(
            f"{result.rule_name}: {result.evidence}" for result in failed_rules
        )
        original_query = "\n".join(query_parts)
        if not self.query_rewrite:
            return [original_query]

        focused_queries = [
            case.symptom,
            case.topology_note,
            case.show_outputs,
            case.config_snippet,
            *(
                f"{result.rule_name}: {result.evidence}"
                for result in failed_rules
            ),
        ]
        return self._deduplicate_queries([original_query, *focused_queries])

    @staticmethod
    def _deduplicate_queries(queries: List[str]) -> List[str]:
        unique_queries = []
        seen = set()
        for query in queries:
            normalized = " ".join(query.split()).casefold()
            if normalized and normalized not in seen:
                seen.add(normalized)
                unique_queries.append(query)
        return unique_queries

    def retrieve_ad_hoc(
        self,
        query_text: str,
        k: int = 5,
        threshold: float = 0.0,
        exclude_ids: Optional[Set[str]] = None,
    ) -> RetrievalResult:
        """Retrieve an ad-hoc query unchanged, without case query rewriting."""
        return self._retrieve_for_queries(
            [query_text],
            k=k,
            threshold=threshold,
            exclude_ids=exclude_ids,
        )

    def warm_up(self) -> None:
        """Warm the configured cross-encoder before latency measurement."""
        if self.rerank_enabled and self.reranker is not None:
            self.reranker.warm_up()

    def _retrieve_for_queries(
        self,
        queries: Sequence[str],
        k: int,
        threshold: float,
        exclude_ids: Optional[Set[str]],
    ) -> RetrievalResult:
        self.last_rerank_pair_count = 0
        self.last_rerank_over_limit_pair_count = 0
        self.last_rerank_latency_ms = 0.0
        if not self.rerank_enabled:
            if len(queries) == 1:
                return self.retriever.retrieve(
                    queries[0],
                    k=k,
                    threshold=threshold,
                    exclude_ids=exclude_ids,
                )
            return self.retriever.retrieve_many(
                queries,
                k=k,
                threshold=threshold,
                exclude_ids=exclude_ids,
            )

        started = time.perf_counter()
        candidate_limit = max(k, RERANK_CANDIDATE_POOL_SIZE)
        if len(queries) == 1:
            result = self.retriever.retrieve(
                queries[0],
                k=candidate_limit,
                threshold=threshold,
                exclude_ids=exclude_ids,
            )
        else:
            result = self.retriever.retrieve_many(
                queries,
                k=candidate_limit,
                threshold=threshold,
                exclude_ids=exclude_ids,
            )

        pool_size = min(
            RERANK_CANDIDATE_POOL_SIZE,
            len(result.retrieved_knowledge),
        )
        candidates = result.retrieved_knowledge[:pool_size]
        passages = [
            f"{item.chunk.title}\n{item.chunk.section}\n{item.chunk.content}"
            for item in candidates
        ]
        if self.reranker is None:
            raise RuntimeError("Reranking was enabled without a loaded reranker")
        scores, over_limit_count, rerank_latency_ms = self.reranker.score(
            queries[0],
            passages,
        )
        if len(scores) != pool_size:
            raise ValueError("Reranker returned an unexpected number of scores")
        ordered_indices = sorted(
            range(pool_size),
            key=lambda index: (-scores[index], index),
        )
        reranked_candidates = [
            RetrievedKnowledge(
                candidates[index].chunk,
                scores[index],
                rank,
            )
            for rank, index in enumerate(ordered_indices, start=1)
        ]
        remaining_candidates = [
            RetrievedKnowledge(item.chunk, item.similarity_score, rank)
            for rank, item in enumerate(
                result.retrieved_knowledge[pool_size:],
                start=pool_size + 1,
            )
        ]
        result.retrieved_cases = result.retrieved_cases[:k]
        result.retrieved_knowledge = (
            reranked_candidates + remaining_candidates
        )[:k]
        result.total_retrieved = (
            len(result.retrieved_cases) + len(result.retrieved_knowledge)
        )
        result.search_time_ms = (time.perf_counter() - started) * 1000
        self.last_rerank_pair_count = pool_size
        self.last_rerank_over_limit_pair_count = over_limit_count
        self.last_rerank_latency_ms = rerank_latency_ms
        return result

    @staticmethod
    def _exclusion_ids(
        active_case: Optional[CaseData],
        lab_ids: Optional[Set[str]],
    ) -> Set[str]:
        exclusions = set(lab_ids or set())
        if active_case is not None:
            exclusions.add(active_case.case_id)
        return exclusions
    
    def match_concepts_to_cases(self, concept_name: str) -> List[CaseData]:
        """
        Find all cases for a specific concept.
        
        Args:
            concept_name: Concept name (e.g., "VLAN", "DHCP")
        
        Returns:
            List of CaseData objects with that concept
        """
        matching_cases = [
            case for case in self.retriever.cases
            if case.concept == concept_name
        ]
        return matching_cases
    
    def match_severity_to_cases(self, severity: str) -> List[CaseData]:
        """
        Find all cases with a specific severity.
        
        Args:
            severity: Severity level (Critical, High, Medium, Low)
        
        Returns:
            List of CaseData objects with that severity
        """
        matching_cases = [
            case for case in self.retriever.cases
            if case.severity == severity
        ]
        return matching_cases
    
    def get_recommendation_context(
        self,
        rule_results: AllRulesResult,
        k: int = 3,
        active_case: Optional[CaseData] = None,
        lab_ids: Optional[Set[str]] = None,
    ) -> Dict[str, Any]:
        """
        Get comprehensive context for LLM diagnosis recommendation.
        
        Combines rule results with similar historical cases to provide
        rich context for the LLM to make diagnosis.
        
        Args:
            rule_results: AllRulesResult from rule checker
            k: Number of similar cases to retrieve
            active_case: Current case to exclude from retrieval
            lab_ids: Case IDs associated with the active lab(s) to exclude to retrieve
        
        Returns:
            Dict with comprehensive context
        """
        # Get similar cases
        similar = self.retrieve_similar_to_rules(
            rule_results,
            k=k,
            threshold=0.0,
            active_case=active_case,
            lab_ids=lab_ids,
        )
        
        # Extract failed rule information
        failed_rules = [r for r in rule_results.results if r.status == RuleCheckStatus.FAIL]
        
        # Extract by concept and severity
        concepts = set()
        severities = set()
        for case in similar.retrieved_cases:
            concepts.add(case.case.concept)
            severities.add(case.case.severity)
        
        return {
            "rule_results": rule_results.to_dict(),
            "failed_rules_count": len(failed_rules),
            "failed_rules": [
                {
                    "name": r.rule_name,
                    "evidence": r.evidence,
                    "severity": r.severity,
                } for r in failed_rules
            ],
            "similar_cases": similar.to_dict(),
            "knowledge_sources": [
                item.to_dict() for item in similar.retrieved_knowledge
            ],
            "related_concepts": list(concepts),
            "related_severities": list(severities),
            "similar_cases_count": len(similar.retrieved_cases),
            "knowledge_chunks_count": len(similar.retrieved_knowledge),
        }
    
    def get_rule_to_case_mapping(self) -> Dict[str, List[str]]:
        """
        Map each rule check to cases it would likely catch.
        
        Returns:
            Dict mapping rule name to list of case IDs
        """
        mapping = {
            "duplicate_ip_check": [],
            "wrong_subnet_mask_check": [],
            "gateway_mismatch_check": [],
            "interface_down_check": [],
            "missing_vlan_check": [],
            "missing_route_check": [],
        }
        
        for case in self.retriever.cases:
            fault = case.expected_fault.lower()
            
            if "duplicate" in fault or "same ip" in fault:
                mapping["duplicate_ip_check"].append(case.case_id)
            
            if "mask" in fault or "subnet" in fault:
                mapping["wrong_subnet_mask_check"].append(case.case_id)
            
            if "gateway" in fault:
                mapping["gateway_mismatch_check"].append(case.case_id)
            
            if "interface" in fault or "down" in fault or "shutdown" in fault:
                mapping["interface_down_check"].append(case.case_id)
            
            if "vlan" in fault:
                mapping["missing_vlan_check"].append(case.case_id)
            
            if "route" in fault or "routing" in fault:
                mapping["missing_route_check"].append(case.case_id)
        
        return mapping
