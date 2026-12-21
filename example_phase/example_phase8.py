"""
Phase 8 Example - Run Evaluation Over All 30 Cases
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from evaluation import Evaluator
from rag import CaseIngestor


def main():
    cases = CaseIngestor.load_cases("data/cases.csv")
    results, metrics = Evaluator().run_mock_evaluation(cases)

    print("\nNetSage AI - Phase 8 Evaluation Example")
    print("=" * 70)
    print(f"Total cases: {metrics.total_cases}")
    print(f"Correct AI diagnoses: {metrics.correct_ai_diagnoses}")
    print(f"Incorrect AI diagnoses: {metrics.incorrect_ai_diagnoses}")
    print(f"AI accuracy: {metrics.ai_accuracy:.1%}")
    print(f"Rule-check accuracy: {metrics.rule_check_accuracy:.1%}")
    print(f"AI/human agreement rate: {metrics.ai_human_agreement_rate:.1%}")
    print(f"Average confidence: {metrics.average_confidence:.2f}")

    print("\nSample rows:")
    for row in results[:5]:
        print(
            f"  {row.case_id}: expected={row.expected_concept}, "
            f"ai={row.ai_concept}, correct={row.ai_correct}, "
            f"review={row.human_decision}"
        )

    print("\nWritten outputs:")
    print("  outputs/ai_diagnoses.json")
    print("  outputs/evaluation_results.csv")
    print("  outputs/evaluation_summary.json")
    print("\nSummary JSON:")
    print(json.dumps(metrics.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
