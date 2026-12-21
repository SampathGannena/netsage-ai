"""
Data models for RAG Knowledge Base.
"""

from typing import List, Dict, Optional, Any
from dataclasses import dataclass, asdict, field


@dataclass
class CaseData:
    """Represents a single troubleshooting case."""
    
    case_id: str
    symptom: str
    topology_note: str
    show_outputs: str
    expected_fault: str
    osi_layer: str
    concept: str
    severity: str
    expected_next_command: str
    expected_fix: str
    config_snippet: str = ""
    related_artifacts: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return asdict(self)
    
    def to_embedding_text(self) -> str:
        """Convert case to text for embedding.
        
        Only observed input is embedded. Ground-truth labels and remediation
        fields must not influence retrieval queries or evaluation.
        """
        text_parts = [
            f"Symptom: {self.symptom}",
            f"Topology: {self.topology_note}",
            f"Observed command evidence: {self.show_outputs}",
            f"Observed configuration evidence: {self.config_snippet}",
        ]
        return "\n".join(part for part in text_parts if part.split(": ", 1)[-1].strip())
    
    def __str__(self) -> str:
        return f"Case {self.case_id}: {self.symptom}"


@dataclass
class RetrievedCase:
    """Represents a case retrieved from the knowledge base."""
    
    case: CaseData
    similarity_score: float  # 0-1, where 1 is perfect match
    rank: int  # Rank in results (1 = most similar)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "case": self.case.to_dict(),
            "similarity_score": float(self.similarity_score),
            "rank": self.rank,
        }
    
    def __str__(self) -> str:
        score_pct = self.similarity_score * 100
        return f"#{self.rank} - {self.case.case_id}: {score_pct:.1f}% similar - {self.case.symptom}"


@dataclass
class KnowledgeChunk:
    """A traceable chunk of a networking knowledge document."""

    chunk_id: str
    source_path: str
    title: str
    section: str
    content: str
    case_id: Optional[str] = None
    related_artifacts: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RetrievedKnowledge:
    """A knowledge chunk returned by vector retrieval."""

    chunk: KnowledgeChunk
    similarity_score: float
    rank: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk": self.chunk.to_dict(),
            "similarity_score": float(self.similarity_score),
            "rank": self.rank,
        }


@dataclass
class RetrievalResult:
    """Result of retrieving similar cases."""
    
    query_case_id: str
    query_text: str
    retrieved_cases: List[RetrievedCase]
    total_retrieved: int
    search_time_ms: float = 0.0
    retrieved_knowledge: List[RetrievedKnowledge] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "query_case_id": self.query_case_id,
            "query_text": self.query_text,
            "total_retrieved": self.total_retrieved,
            "search_time_ms": self.search_time_ms,
            "results": [r.to_dict() for r in self.retrieved_cases],
            "knowledge_results": [r.to_dict() for r in self.retrieved_knowledge],
        }
    
    def __str__(self) -> str:
        header = f"\n{'='*70}\n"
        header += f"Retrieval Results for {self.query_case_id}\n"
        header += f"{'='*70}\n"
        header += f"Found {self.total_retrieved} retrieved match(es)\n"
        header += f"Search Time: {self.search_time_ms:.2f}ms\n\n"
        
        details = ""
        for result in self.retrieved_cases:
            details += f"{result}\n"
            details += f"  Fault: {result.case.expected_fault}\n"
            details += f"  Concept: {result.case.concept} | Severity: {result.case.severity}\n\n"
            if result.case.related_artifacts:
                details += (
                    "  Packet Tracer artifacts (not parsed): "
                    f"{', '.join(result.case.related_artifacts)}\n\n"
                )

        for result in self.retrieved_knowledge:
            details += (
                f"#{result.rank} - {result.chunk.source_path} "
                f"({result.similarity_score:.1%} similar)\n"
                f"  Section: {result.chunk.section}\n"
                f"  {result.chunk.content[:240]}\n\n"
            )
            if result.chunk.related_artifacts:
                details += (
                    "  Packet Tracer artifacts (not parsed): "
                    f"{', '.join(result.chunk.related_artifacts)}\n\n"
                )
        
        footer = f"{'='*70}\n"
        
        return header + details + footer


@dataclass
class KnowledgeBaseStats:
    """Statistics about the knowledge base."""
    
    total_cases: int
    embedded_cases: int
    embedding_dimension: int
    model_name: str
    vector_store_type: str  # "FAISS" or "Chroma"
    concepts_covered: List[str]
    severity_distribution: Dict[str, int]
    osi_layer_distribution: Dict[str, int]
    
    def __str__(self) -> str:
        header = f"\n{'='*70}\n"
        header += "Knowledge Base Statistics\n"
        header += f"{'='*70}\n"
        
        details = f"""
Total Cases: {self.total_cases}
Embedded Cases: {self.embedded_cases}
Embedding Model: {self.model_name}
Embedding Dimension: {self.embedding_dimension}
Vector Store: {self.vector_store_type}

Concepts Covered: {len(self.concepts_covered)}
  {', '.join(sorted(self.concepts_covered))}

Severity Distribution:
"""
        for severity, count in sorted(self.severity_distribution.items()):
            details += f"  {severity}: {count}\n"
        
        details += "\nOSI Layer Distribution:\n"
        for layer, count in sorted(self.osi_layer_distribution.items()):
            details += f"  {layer}: {count}\n"
        
        footer = f"\n{'='*70}\n"
        
        return header + details + footer
