"""
NetSage AI - Structured LLM diagnosis module.

Phase 5 adds:
- A strict diagnosis JSON schema
- Prompt construction for current case + RAG + rule evidence
- JSON parsing and validation
- Mock and OpenAI-backed LLM clients
"""

from .models import DiagnosisResponse, DiagnosisRequest
from .parser import DiagnosisParseError, parse_diagnosis_json
from .diagnoser import MockLLMClient, OpenAILLMClient, StructuredDiagnoser

__all__ = [
    "DiagnosisResponse",
    "DiagnosisRequest",
    "DiagnosisParseError",
    "parse_diagnosis_json",
    "MockLLMClient",
    "OpenAILLMClient",
    "StructuredDiagnoser",
]
