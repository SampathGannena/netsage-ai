"""Cross-encoder reranking for fused networking knowledge candidates."""

import math
import time
from typing import Any, List, Protocol, Sequence, Tuple

import numpy as np


RERANKER_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


class Reranker(Protocol):
    """Interface for scoring query and passage pairs."""

    max_length: int

    def score(
        self,
        query_text: str,
        passages: Sequence[str],
    ) -> Tuple[List[float], int, float]:
        ...

    def warm_up(self) -> None:
        ...


class CrossEncoderReranker:
    """Score query-passage pairs with the approved MS MARCO cross-encoder."""

    model_name = RERANKER_MODEL_NAME

    def __init__(self, model: Any = None) -> None:
        if model is None:
            from sentence_transformers import CrossEncoder

            model = CrossEncoder(RERANKER_MODEL_NAME)
        self.model = model
        configured_max_length = (
            self.model.max_length or self.model.tokenizer.model_max_length
        )
        if not isinstance(configured_max_length, int) or configured_max_length < 1:
            raise ValueError("Cross-encoder tokenizer has no valid maximum length")
        self.max_length = configured_max_length

    def score(
        self,
        query_text: str,
        passages: Sequence[str],
    ) -> Tuple[List[float], int, float]:
        """Return sigmoid relevance scores, over-limit pair count, and latency."""
        if not passages:
            return [], 0, 0.0

        query = query_text.strip()
        pairs = [(query, passage.strip()) for passage in passages]
        started = time.perf_counter()
        over_limit_pairs = sum(
            len(
                self.model.tokenizer(
                    query_text,
                    passage,
                    add_special_tokens=True,
                    truncation=False,
                )["input_ids"]
            )
            > self.max_length
            for query_text, passage in pairs
        )
        raw_scores = np.asarray(
            self.model.predict(
                pairs,
                show_progress_bar=False,
                convert_to_numpy=True,
            ),
            dtype=np.float64,
        ).reshape(-1)
        if raw_scores.size != len(pairs):
            raise ValueError("Cross-encoder returned an unexpected number of scores")
        if not np.isfinite(raw_scores).all():
            raise ValueError("Cross-encoder returned non-finite scores")

        scores = [_sigmoid(float(score)) for score in raw_scores]
        return scores, over_limit_pairs, (time.perf_counter() - started) * 1000

    def warm_up(self) -> None:
        """Run one unmeasured pair to warm the model before latency sampling."""
        self.model.predict(
            [("network troubleshooting", "Check the interface status.")],
            show_progress_bar=False,
            convert_to_numpy=True,
        )


def _sigmoid(value: float) -> float:
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp_value = math.exp(value)
    return exp_value / (1.0 + exp_value)
