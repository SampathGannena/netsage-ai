# Phase 8: Evaluation - Complete

## Status

Phase 8 is implemented and validated.

## What Was Added

- `src/evaluation/`
  - `evaluator.py`: per-case evaluation, summary metrics, all-30 mock evaluation runner, output writers
  - `__init__.py`: package exports

- `validate_phase8.py`
  - Tests expected-vs-AI scoring, rule support scoring, human-review metrics, all-30 evaluation, and required metric fields

- `example_phase8.py`
  - Runs all 30 cases and writes the Phase 8 output artifacts

## Output Files

Running `example_phase8.py` writes:

```text
outputs/ai_diagnoses.json
outputs/evaluation_results.csv
outputs/evaluation_summary.json
```

## Requirement Coverage

The evaluator compares:

```text
Expected fault
    vs AI diagnosis
    vs rule checker evidence
    vs human-approved diagnosis when available
```

It calculates:

```text
Total cases
Correct AI diagnoses
Incorrect AI diagnoses
AI accuracy
Rule-check accuracy
AI/human agreement rate
Accepted count
Edited count
Rejected count
Average confidence
```

For each case, `evaluation_results.csv` preserves:

- current case show-command evidence
- AI evidence
- rule evidence
- human correction reason, when available

## Safety Notes

- Expected faults are used only for evaluation scoring.
- Expected faults are not placed into the Phase 5 prompt for current cases.
- Evaluation does not apply fixes or claim verification.
- Human-approved diagnosis remains separate from the AI diagnosis.

## Validation

Run:

```bash
python validate_phase8.py
```

Expected summary:

```text
Tests Passed: 5/5
Status: COMPLETE
```

Run the all-case example:

```bash
python example_phase8.py
```
