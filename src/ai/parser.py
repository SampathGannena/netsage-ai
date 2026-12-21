"""
Parse and validate LLM JSON responses for NetSage AI.
"""

import json
from typing import Any, Dict

from pydantic import ValidationError

from .models import DiagnosisResponse


class DiagnosisParseError(ValueError):
    """Raised when an LLM response cannot be parsed into the diagnosis schema."""


def _strip_json_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped


def extract_json_object(text: str) -> str:
    """
    Extract the first balanced JSON object from raw LLM text.

    This allows validation to survive harmless code fences or prose, while still
    requiring a real JSON object before accepting the response.
    """
    candidate = _strip_json_fence(text)
    if candidate.startswith("{") and candidate.endswith("}"):
        return candidate

    start = candidate.find("{")
    if start == -1:
        raise DiagnosisParseError("No JSON object found in LLM response")

    depth = 0
    in_string = False
    escaped = False

    for index in range(start, len(candidate)):
        char = candidate[index]

        if escaped:
            escaped = False
            continue

        if char == "\\":
            escaped = True
            continue

        if char == '"':
            in_string = not in_string
            continue

        if in_string:
            continue

        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return candidate[start : index + 1]

    raise DiagnosisParseError("JSON object is not balanced")


def parse_diagnosis_json(raw_response: str) -> DiagnosisResponse:
    """
    Parse raw LLM output and validate it against the Phase 5 JSON schema.
    """
    json_text = extract_json_object(raw_response)

    try:
        payload: Dict[str, Any] = json.loads(json_text)
    except json.JSONDecodeError as exc:
        raise DiagnosisParseError(f"Invalid JSON: {exc}") from exc

    if "diagnosis" in payload and isinstance(payload["diagnosis"], dict):
        payload = payload["diagnosis"]

    try:
        return DiagnosisResponse.model_validate(payload)
    except ValidationError as exc:
        raise DiagnosisParseError(f"Diagnosis schema validation failed: {exc}") from exc
