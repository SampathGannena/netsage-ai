"""Cosine-similarity retrieval over historical cases and knowledge chunks."""

import json
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

from .embedder import Embedder
from .models import (
    CaseData,
    KnowledgeChunk,
    RetrievedCase,
    RetrievedKnowledge,
    RetrievalResult,
)

try:
    import faiss
except ImportError:
    faiss = None


class CaseRetriever:
    """Retrieve relevant cases and Markdown knowledge chunks using cosine similarity."""

    def __init__(
        self,
        embedder: Embedder,
        cases: Optional[List[CaseData]] = None,
        knowledge_chunks: Optional[List[KnowledgeChunk]] = None,
        use_faiss: Optional[bool] = None,
    ) -> None:
        self.embedder = embedder
        self.cases = cases or []
        self.knowledge_chunks = knowledge_chunks or []
        self.case_id_to_index: Dict[str, int] = {}
        self.case_embeddings = np.empty((0, embedder.embedding_dimension), dtype=np.float32)
        self.knowledge_embeddings = np.empty((0, embedder.embedding_dimension), dtype=np.float32)
        self.case_index = None
        self.knowledge_index = None
        self.use_faiss = faiss is not None if use_faiss is None else use_faiss
        self.indexed = False

        if self.use_faiss and faiss is None:
            raise ImportError("FAISS was requested but faiss-cpu is not installed")
        if cases or knowledge_chunks:
            self.index_cases(self.cases, self.knowledge_chunks)

    def index_cases(
        self,
        cases: List[CaseData],
        knowledge_chunks: Optional[List[KnowledgeChunk]] = None,
    ) -> None:
        """Embed and index observed case evidence and reference-document chunks."""
        chunks = knowledge_chunks or []
        if not cases and not chunks:
            raise ValueError("At least one case or knowledge chunk is required")

        case_ids = [case.case_id for case in cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("Case IDs must be unique before indexing")
        if any(not case_id for case_id in case_ids):
            raise ValueError("Case IDs must not be empty")

        self.cases = list(cases)
        self.knowledge_chunks = list(chunks)
        self.case_id_to_index = {case_id: i for i, case_id in enumerate(case_ids)}
        self.case_embeddings = self._embed_texts(
            [case.to_embedding_text() for case in self.cases]
        )
        self.knowledge_embeddings = self._embed_texts(
            [
                f"{chunk.title}\n{chunk.section}\n{chunk.content}"
                for chunk in self.knowledge_chunks
            ]
        )
        self.case_index = self._make_index(self.case_embeddings)
        self.knowledge_index = self._make_index(self.knowledge_embeddings)
        self.indexed = True

    def retrieve(
        self,
        query_text: str,
        k: int = 5,
        threshold: float = 0.0,
        exclude_ids: Optional[Set[str]] = None,
    ) -> RetrievalResult:
        """Return ranked cases and knowledge, excluding identified cases and labs."""
        if not self.indexed:
            raise ValueError("Index not built. Call index_cases() first.")
        if not query_text or not query_text.strip():
            raise ValueError("query_text must not be empty")
        if k < 1:
            raise ValueError("k must be at least one")
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold must be between 0 and 1")

        started = time.perf_counter()
        query_vector = self._embed_texts([query_text])
        excluded = exclude_ids or set()
        case_matches = [
            (index, score)
            for index, score in self._search(
                query_vector, self.case_embeddings, self.case_index, k + len(excluded)
            )
            if self.cases[index].case_id not in excluded and score >= threshold
        ][:k]
        excluded_knowledge_count = sum(
            chunk.case_id in excluded for chunk in self.knowledge_chunks
        )
        knowledge_matches = [
            (index, score)
            for index, score in self._search(
                query_vector,
                self.knowledge_embeddings,
                self.knowledge_index,
                k + excluded_knowledge_count,
            )
            if self.knowledge_chunks[index].case_id not in excluded
            and score >= threshold
        ][:k]
        retrieved_cases = [
            RetrievedCase(self.cases[index], float(score), rank)
            for rank, (index, score) in enumerate(case_matches, start=1)
        ]
        retrieved_knowledge = [
            RetrievedKnowledge(self.knowledge_chunks[index], float(score), rank)
            for rank, (index, score) in enumerate(knowledge_matches, start=1)
        ]

        return RetrievalResult(
            query_case_id="QUERY",
            query_text=query_text[:100],
            retrieved_cases=retrieved_cases,
            total_retrieved=len(retrieved_cases) + len(retrieved_knowledge),
            search_time_ms=(time.perf_counter() - started) * 1000,
            retrieved_knowledge=retrieved_knowledge,
        )

    def retrieve_by_case_id(
        self,
        case_id: str,
        k: int = 5,
        threshold: float = 0.0,
    ) -> RetrievalResult:
        """Retrieve from observed fields, excluding the case and its linked lab chunks."""
        case = next((item for item in self.cases if item.case_id == case_id), None)
        if case is None:
            raise ValueError(f"Case {case_id} not found")

        result = self.retrieve(
            case.to_embedding_text(),
            k=k,
            threshold=threshold,
            exclude_ids={case_id},
        )
        result.query_case_id = case_id
        return result

    def save(self, save_dir: str) -> None:
        """Persist normalized vectors and JSON metadata for this index."""
        if not self.indexed:
            raise ValueError("Cannot save an index before it has been built")
        save_path = Path(save_dir)
        save_path.mkdir(parents=True, exist_ok=True)

        np.savez_compressed(
            save_path / "vectors.npz",
            case_embeddings=self.case_embeddings,
            knowledge_embeddings=self.knowledge_embeddings,
        )
        metadata = {
            "model_name": self.embedder.model_name,
            "embedding_dimension": self.embedder.embedding_dimension,
            "use_faiss": self.use_faiss,
            "cases": [case.to_dict() for case in self.cases],
            "knowledge_chunks": [chunk.to_dict() for chunk in self.knowledge_chunks],
        }
        (save_path / "metadata.json").write_text(
            json.dumps(metadata, indent=2), encoding="utf-8"
        )

    @staticmethod
    def load(save_dir: str, embedder: Embedder) -> "CaseRetriever":
        """Load a persisted index and reject incompatible embedding models."""
        load_path = Path(save_dir)
        metadata = json.loads((load_path / "metadata.json").read_text(encoding="utf-8"))
        if metadata["model_name"] != embedder.model_name:
            raise ValueError(
                "Embedding model mismatch: "
                f"index uses {metadata['model_name']}, embedder uses {embedder.model_name}"
            )
        if metadata["embedding_dimension"] != embedder.embedding_dimension:
            raise ValueError("Embedding dimension does not match the saved index")

        vectors = np.load(load_path / "vectors.npz")
        retriever = CaseRetriever(
            embedder,
            use_faiss=bool(metadata["use_faiss"]),
        )
        retriever.cases = [CaseData(**case) for case in metadata["cases"]]
        retriever.knowledge_chunks = [
            KnowledgeChunk(**chunk) for chunk in metadata["knowledge_chunks"]
        ]
        retriever.case_id_to_index = {
            case.case_id: index for index, case in enumerate(retriever.cases)
        }
        retriever.case_embeddings = retriever._normalize(vectors["case_embeddings"])
        retriever.knowledge_embeddings = retriever._normalize(
            vectors["knowledge_embeddings"]
        )
        retriever.case_index = retriever._make_index(retriever.case_embeddings)
        retriever.knowledge_index = retriever._make_index(
            retriever.knowledge_embeddings
        )
        retriever.indexed = True
        return retriever

    def get_stats(self) -> dict:
        """Return index configuration and corpus counts."""
        return {
            "indexed": self.indexed,
            "total_cases": len(self.cases),
            "total_knowledge_chunks": len(self.knowledge_chunks),
            "index_dimension": self.embedder.embedding_dimension,
            "model_name": self.embedder.model_name,
            "embedding_dimension": self.embedder.embedding_dimension,
            "retriever_type": "faiss_cosine" if self.use_faiss else "exact_cosine",
        }

    def _embed_texts(self, texts: List[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, self.embedder.embedding_dimension), dtype=np.float32)
        if len(texts) == 1:
            embeddings = np.asarray(self.embedder.embed_text(texts[0]), dtype=np.float32)[
                None, :
            ]
        elif hasattr(self.embedder, "model"):
            embeddings = np.asarray(
                self.embedder.model.encode(
                    texts, convert_to_numpy=True, normalize_embeddings=True
                ),
                dtype=np.float32,
            )
        else:
            embeddings = np.asarray(
                [self.embedder.embed_text(text) for text in texts], dtype=np.float32
            )
        if embeddings.ndim != 2 or embeddings.shape[1] != self.embedder.embedding_dimension:
            raise ValueError("Embedder returned vectors with an unexpected shape")
        if not np.isfinite(embeddings).all():
            raise ValueError("Embedder returned non-finite vector values")
        return self._normalize(embeddings)

    def _normalize(self, vectors: np.ndarray) -> np.ndarray:
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim != 2:
            raise ValueError("Embeddings must be a two-dimensional array")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        return np.divide(vectors, norms, out=np.zeros_like(vectors), where=norms != 0)

    def _make_index(self, vectors: np.ndarray):
        if not self.use_faiss or len(vectors) == 0:
            return None
        index = faiss.IndexFlatIP(self.embedder.embedding_dimension)
        index.add(vectors)
        return index

    def _search(
        self,
        query: np.ndarray,
        vectors: np.ndarray,
        index,
        limit: int,
    ) -> List[Tuple[int, float]]:
        if len(vectors) == 0:
            return []
        limit = min(limit, len(vectors))
        if index is not None:
            scores, indices = index.search(query, limit)
            matches = zip(indices[0].tolist(), scores[0].tolist())
        else:
            scores = np.matmul(vectors, query[0])
            best_indices = np.argsort(-scores, kind="stable")[:limit]
            matches = ((int(i), float(scores[i])) for i in best_indices)
        return [
            (int(index_value), float(np.clip(score, 0.0, 1.0)))
            for index_value, score in matches
            if index_value >= 0
        ]
