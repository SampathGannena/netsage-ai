# Phase 6: Hybrid Evidence Reconciliation - Complete

## Status

Phase 6 is implemented and validated.

## What Was Added

- `src/reconciliation/`
  - `models.py`: agreement/reconciliation dataclasses and enums
  - `reconciler.py`: AI vs rule vs RAG comparison logic
  - `__init__.py`: package exports

- `validate_phase6.py`
  - Tests agreement, partial agreement, conflict, insufficient evidence, and Phase 5 -> Phase 6 integration

- `example_phase6.py`
  - Shows a complete mock diagnosis followed by reconciliation output

## Architecture

```text
RAG retrieval result
        +
Rule checker result
        +
Structured AI diagnosis
        |
        v
EvidenceReconciler
        |
        v
AGREEMENT / PARTIAL / CONFLICT / INSUFFICIENT_EVIDENCE
```

## Requirement Coverage

- If a failed deterministic rule matches the AI diagnosis, status is `AGREEMENT`.
- If the AI diagnosis is in the same layer or broad concept but misses the exact failed rule, status is `PARTIAL`.
- If a failed deterministic rule is not reflected in the AI diagnosis, status is `CONFLICT`.
- If there are no failed rules but evidence is unknown or confidence is low, status is `INSUFFICIENT_EVIDENCE`.
- Conflicts reduce reconciled confidence to 0.45 or lower.
- Human review remains mandatory for every result.

## Validation

Run:

```bash
python validate_phase6.py
```

Expected summary:

```text
Tests Passed: 5/5
Status: COMPLETE
```

Run the example:

```bash
python example_phase6.py
```

## Safety Notes

The reconciler never approves or applies fixes. It produces evidence labels and a recommended human-review action so Phase 7 can implement Accept/Edit/Reject safely.
