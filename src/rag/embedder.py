"""
Case Embedder - Convert cases to vector embeddings using sentence-transformers.
"""

import hashlib
import os
import re
from typing import List, Optional, Protocol, Tuple, Union

import numpy as np

from .models import CaseData


class Embedder(Protocol):
    """Interface shared by real and deterministic test embedders."""

    model_name: str
    embedding_dimension: int

    def embed_text(self, text: str) -> np.ndarray:
        """Return a vector representation of the supplied text."""


class CaseEmbedder:
    """Embed cases using sentence-transformers model."""
    
    # Model to use for embeddings
    DEFAULT_MODEL = "all-MiniLM-L6-v2"  # Fast, good quality, 384 dimensions
    ALTERNATIVE_MODEL = "all-mpnet-base-v2"  # Better quality, 768 dimensions (slower)
    
    def __init__(self, model_name: str = DEFAULT_MODEL):
        """
        Initialize embedder with specified model.
        
        Args:
            model_name: HuggingFace model name
        
        Raises:
            ImportError: If sentence-transformers not installed
        """
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise ImportError(
                "sentence-transformers not installed. "
                "Install with: pip install sentence-transformers"
            ) from exc
        
        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        self.embedding_dimension = self.model.get_sentence_embedding_dimension()
    
    def embed_case(self, case: CaseData) -> np.ndarray:
        """
        Embed a single case.
        
        Args:
            case: CaseData object
        
        Returns:
            1D numpy array of embeddings
        """
        text = case.to_embedding_text()
        embedding = self.model.encode(
            text, convert_to_numpy=True, normalize_embeddings=True
        )
        return embedding
    
    def embed_cases(self, cases: List[CaseData]) -> Tuple[np.ndarray, List[str]]:
        """
        Embed multiple cases.
        
        Args:
            cases: List of CaseData objects
        
        Returns:
            Tuple of (embeddings array, case_ids list)
        """
        texts = [case.to_embedding_text() for case in cases]
        case_ids = [case.case_id for case in cases]
        
        embeddings = self.model.encode(
            texts, convert_to_numpy=True, normalize_embeddings=True
        )
        
        return embeddings, case_ids
    
    def embed_text(self, text: str) -> np.ndarray:
        """
        Embed arbitrary text (for queries).
        
        Args:
            text: Text to embed
        
        Returns:
            1D numpy array of embeddings
        """
        embedding = self.model.encode(
            text, convert_to_numpy=True, normalize_embeddings=True
        )
        return embedding
    
    def similarity(self, embedding1: np.ndarray, embedding2: np.ndarray) -> float:
        """
        Calculate cosine similarity between two embeddings.
        
        Args:
            embedding1: First embedding
            embedding2: Second embedding
        
        Returns:
            Similarity score (0-1)
        """
        # Normalize embeddings
        e1 = embedding1 / (np.linalg.norm(embedding1) + 1e-10)
        e2 = embedding2 / (np.linalg.norm(embedding2) + 1e-10)
        
        # Cosine similarity
        similarity = np.dot(e1, e2)
        
        # Clamp to [0, 1] in case of numerical issues
        return float(np.clip(similarity, 0.0, 1.0))
    
    def get_info(self) -> dict:
        """Get embedder information."""
        return {
            "model_name": self.model_name,
            "embedding_dimension": self.embedding_dimension,
            "model_params": sum(p.numel() for p in self.model.parameters() if p.requires_grad),
        }


class MockEmbedder:
    """Stable lexical test embedder; it is not a semantic embedding model."""
    
    def __init__(self, model_name: str = "mock-model", dimension: int = 384):
        """Initialize mock embedder."""
        self.model_name = model_name
        self.embedding_dimension = dimension
    
    def embed_case(self, case: CaseData) -> np.ndarray:
        """Create a stable token-hash vector from observable case text."""
        return self.embed_text(case.to_embedding_text())
    
    def embed_cases(self, cases: List[CaseData]):
        """Embed multiple cases."""
        embeddings = np.array([self.embed_case(case) for case in cases])
        case_ids = [case.case_id for case in cases]
        return embeddings, case_ids
    
    def embed_text(self, text: str) -> np.ndarray:
        """Hash tokens into a deterministic vector for functional tests."""
        vector = np.zeros(self.embedding_dimension, dtype=np.float32)
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.embedding_dimension
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
        norm = np.linalg.norm(vector)
        if norm:
            vector /= norm
        return vector
    
    def similarity(self, embedding1: np.ndarray, embedding2: np.ndarray) -> float:
        """Calculate mock similarity."""
        e1 = embedding1 / (np.linalg.norm(embedding1) + 1e-10)
        e2 = embedding2 / (np.linalg.norm(embedding2) + 1e-10)
        return float(np.clip(np.dot(e1, e2), 0.0, 1.0))
    
    def get_info(self) -> dict:
        """Get embedder information."""
        return {
            "model_name": self.model_name,
            "embedding_dimension": self.embedding_dimension,
            "type": "mock",
        }


def get_embedder(
    use_mock: bool = False,
    model_name: Optional[str] = None,
) -> Union[CaseEmbedder, MockEmbedder]:
    """
    Get embedder instance.
    
    Args:
        use_mock: Use mock embedder if True
        model_name: Model name to use
    
    Returns:
        Embedder instance
    """
    if use_mock:
        return MockEmbedder(model_name or "mock-token-hash")
    configured_model = model_name or os.getenv("EMBEDDING_MODEL")
    return CaseEmbedder(configured_model or CaseEmbedder.DEFAULT_MODEL)
