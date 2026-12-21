"""
NetSage AI - RAG Knowledge Base Module

This module ingests cases and Markdown guidance, embeds observable evidence,
and retrieves cosine-similar cases and cited knowledge chunks.
"""

from .models import CaseData, RetrievedCase, RetrievalResult
from .ingest import CaseIngestor
from .knowledge import KnowledgeIngestor
from .evaluation import RetrievalEvaluationQuery, evaluate_retrieval
from .embedder import CaseEmbedder
from .retriever import CaseRetriever
from .integration import RAGIntegration

__all__ = [
    "CaseData",
    "RetrievedCase",
    "RetrievalResult",
    "CaseIngestor",
    "KnowledgeIngestor",
    "RetrievalEvaluationQuery",
    "evaluate_retrieval",
    "CaseEmbedder",
    "CaseRetriever",
    "RAGIntegration",
]
