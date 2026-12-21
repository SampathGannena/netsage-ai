"""
NetSage AI - Evaluation module.

Phase 8 compares expected faults, AI diagnoses, deterministic rule evidence,
and human-reviewed final diagnoses.
"""

from .evaluator import EvaluationMetrics, EvaluationResult, Evaluator

__all__ = [
    "EvaluationMetrics",
    "EvaluationResult",
    "Evaluator",
]
