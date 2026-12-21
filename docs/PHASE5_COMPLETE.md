# Phase 5: LLM Diagnosis Service - Complete

## Status

Phase 5 is implemented and validated.

## What Was Added

- `prompts/diagnose_prompt.md`
  - Structured diagnosis prompt
  - Required JSON schema
  - Safety rules
  - Three worked examples

- `src/ai/`
  - `models.py`: Pydantic schema for diagnosis requests and responses
  - `parser.py`: JSON extraction and schema validation
  - `diagnoser.py`: prompt builder, mock LLM client, optional OpenAI client
  - `__init__.py`: package exports

- `validate_phase5.py`
  - Five validation tests for prompt coverage, schema validation, parsing, answer-leak protection, and mock diagnosis

- `example_phase5.py`
  - Demonstrates case + RAG + rule results producing validated diagnosis JSON

## Architecture

```text
Current case evidence
    + RAG retrieved cases
    + deterministic rule results
        -> StructuredDiagnoser
        -> LLM client
        -> JSON parser
        -> Pydantic DiagnosisResponse
```

## Safety Notes

- The current case prompt includes only symptom, topology, and show-command evidence.
- Expected fault and expected fix are not included for the current case, preventing evaluation answer leakage.
- Retrieved historical cases are labeled as supporting context only.
- The schema rejects diagnoses where `requires_human_review` is not `true`.
- Fix steps are phrased as human-reviewable recommendations, not automatic changes.

## Validation

Run:

```bash
python validate_phase5.py
```

Expected summary:

```text
Tests Passed: 5/5
Status: COMPLETE
```

Run the example:

```bash
python example_phase5.py
```

## Optional Real LLM Use

The default validation path uses `MockLLMClient` so Phase 5 works offline.

To use an OpenAI-compatible client, set:

```text
OPENAI_API_KEY=...
LLM_MODEL=...
LLM_TEMPERATURE=0.2
```

Then instantiate:

```python
from ai import OpenAILLMClient, StructuredDiagnoser

diagnoser = StructuredDiagnoser(llm_client=OpenAILLMClient())
```
