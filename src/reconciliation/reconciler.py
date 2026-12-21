"""
Evidence reconciler for Phase 6.

The reconciler does not decide that a fix is approved. It only compares the
AI diagnosis with deterministic rule evidence and retrieved context so a human
reviewer can see whether the evidence agrees, partially agrees, or conflicts.
"""

import re
from typing import Any, Dict, Iterable, List, Optional, Set

from .models import (
    AgreementStatus,
    ReconciliationResult,
    RuleAlignment,
    RuleEvidenceMatch,
)


class EvidenceReconciler:
    """Compare AI diagnosis, rule results, and RAG context."""

    RULE_PROFILES = {
        "duplicate_ip_check": {
            "concept": "IP Addressing",
            "keywords": {"duplicate", "same ip", "ip conflict", "address conflict"},
            "broad": {"gateway", "routing", "layer 3", "ip"},
        },
        "wrong_subnet_mask_check": {
            "concept": "IP Addressing",
            "keywords": {"mask", "subnet mask", "wrong subnet", "prefix"},
            "broad": {"gateway", "routing", "layer 3", "ip"},
        },
        "gateway_mismatch_check": {
            "concept": "Gateway",
            "keywords": {"gateway", "default gateway", "gateway mismatch"},
            "broad": {"routing", "layer 3", "ip"},
        },
        "interface_down_check": {
            "concept": "Interface",
            "keywords": {"interface down", "administratively down", "shutdown", "down"},
            "broad": {"gateway", "layer 1", "layer 2", "interface"},
        },
        "missing_vlan_check": {
            "concept": "VLAN",
            "keywords": {"vlan", "access port", "trunk", "allowed vlan", "native vlan"},
            "broad": {"layer 2", "switching"},
        },
        "missing_route_check": {
            "concept": "Routing",
            "keywords": {"route", "routing", "missing route", "default route", "next hop"},
            "broad": {"gateway", "layer 3", "ip"},
        },
    }

    def reconcile(
        self,
        diagnosis: Any,
        rule_results: Optional[Any] = None,
        retrieval_result: Optional[Any] = None,
        case_id: Optional[str] = None,
    ) -> ReconciliationResult:
        """Return an inspectable reconciliation result."""
        diagnosis_dict = self._to_dict(diagnosis)
        rules_dict = self._to_dict(rule_results) if rule_results is not None else {}
        retrieval_dict = self._to_dict(retrieval_result) if retrieval_result is not None else {}

        resolved_case_id = (
            case_id
            or str(rules_dict.get("case_id") or "")
            or str(retrieval_dict.get("query_case_id") or "")
            or "ADHOC"
        )

        ai_text = self._diagnosis_text(diagnosis_dict)
        failed_rules = self._rules_with_status(rules_dict, "FAIL")
        unknown_rules = self._rules_with_status(rules_dict, "UNKNOWN")

        rule_matches = [
            self._compare_failed_rule(rule, ai_text, diagnosis_dict)
            for rule in failed_rules
        ]

        rag_supporting_cases, rag_conflicting_cases = self._compare_rag_cases(
            retrieval_dict,
            diagnosis_dict,
        )

        status = self._classify(rule_matches, failed_rules, unknown_rules, diagnosis_dict)
        original_confidence = float(diagnosis_dict.get("confidence", 0.0) or 0.0)
        reconciled_confidence = self._adjust_confidence(
            original_confidence,
            status,
            rule_matches,
            unknown_rules,
            rag_supporting_cases,
            rag_conflicting_cases,
        )

        supporting_rules = [
            match.rule_name for match in rule_matches if match.alignment == RuleAlignment.SUPPORTS
        ]
        conflicting_rules = [
            match.rule_name for match in rule_matches if match.alignment == RuleAlignment.CONFLICTS
        ]
        partial_rules = [
            match.rule_name for match in rule_matches if match.alignment == RuleAlignment.PARTIAL
        ]
        unknown_rule_names = [str(rule.get("rule_name", "")) for rule in unknown_rules]
        notes = self._notes(status, rule_matches, unknown_rule_names, rag_supporting_cases, rag_conflicting_cases)

        return ReconciliationResult(
            case_id=resolved_case_id,
            agreement_status=status,
            original_confidence=round(original_confidence, 2),
            reconciled_confidence=round(reconciled_confidence, 2),
            requires_human_review=True,
            review_reason=self._review_reason(status),
            rule_matches=rule_matches,
            supporting_rules=supporting_rules,
            conflicting_rules=conflicting_rules,
            partial_rules=partial_rules,
            unknown_rules=unknown_rule_names,
            rag_supporting_cases=rag_supporting_cases,
            rag_conflicting_cases=rag_conflicting_cases,
            notes=notes,
            recommended_action=self._recommended_action(status),
        )

    def _compare_failed_rule(
        self,
        rule: Dict[str, Any],
        ai_text: str,
        diagnosis: Dict[str, Any],
    ) -> RuleEvidenceMatch:
        rule_name = str(rule.get("rule_name", "unknown_rule"))
        profile = self.RULE_PROFILES.get(rule_name, {})
        expected_concept = profile.get("concept")
        keywords = set(profile.get("keywords", set()))
        broad_terms = set(profile.get("broad", set()))

        concept = str(diagnosis.get("concept", "")).lower()
        osi_layer = str(diagnosis.get("osi_layer", "")).lower()
        exact_match = self._contains_any(ai_text, keywords) or (
            expected_concept is not None and expected_concept.lower() == concept
        )
        broad_match = self._contains_any(ai_text, broad_terms) or concept in broad_terms or osi_layer in broad_terms

        if exact_match:
            return RuleEvidenceMatch(
                rule_name=rule_name,
                rule_status="FAIL",
                alignment=RuleAlignment.SUPPORTS,
                evidence=str(rule.get("evidence", "")),
                reason="The failed deterministic rule matches the AI diagnosis.",
                expected_concept=expected_concept,
            )

        if broad_match:
            return RuleEvidenceMatch(
                rule_name=rule_name,
                rule_status="FAIL",
                alignment=RuleAlignment.PARTIAL,
                evidence=str(rule.get("evidence", "")),
                reason="The AI diagnosis is in a related layer/concept but does not name the exact failed rule.",
                expected_concept=expected_concept,
            )

        return RuleEvidenceMatch(
            rule_name=rule_name,
            rule_status="FAIL",
            alignment=RuleAlignment.CONFLICTS,
            evidence=str(rule.get("evidence", "")),
            reason="The AI diagnosis does not account for this failed deterministic rule.",
            expected_concept=expected_concept,
        )

    def _compare_rag_cases(
        self,
        retrieval: Dict[str, Any],
        diagnosis: Dict[str, Any],
    ) -> tuple[List[str], List[str]]:
        results = retrieval.get("results", []) if isinstance(retrieval, dict) else []
        ai_text = self._diagnosis_text(diagnosis)
        ai_concept = str(diagnosis.get("concept", "")).lower()

        supporting = []
        conflicting = []
        for result in results[:5]:
            if not isinstance(result, dict):
                continue
            case = result.get("case", {})
            if not isinstance(case, dict):
                continue

            case_id = str(case.get("case_id", "UNKNOWN"))
            concept = str(case.get("concept", "")).lower()
            fault = str(case.get("expected_fault", "")).lower()

            if concept and concept == ai_concept:
                supporting.append(case_id)
            elif fault and self._token_overlap(ai_text, fault) >= 0.35:
                supporting.append(case_id)
            elif concept and ai_concept and concept != ai_concept:
                conflicting.append(case_id)

        return supporting, conflicting

    def _classify(
        self,
        rule_matches: List[RuleEvidenceMatch],
        failed_rules: List[Dict[str, Any]],
        unknown_rules: List[Dict[str, Any]],
        diagnosis: Dict[str, Any],
    ) -> AgreementStatus:
        if any(match.alignment == RuleAlignment.CONFLICTS for match in rule_matches):
            return AgreementStatus.CONFLICT

        if rule_matches and all(match.alignment == RuleAlignment.SUPPORTS for match in rule_matches):
            return AgreementStatus.AGREEMENT

        if any(match.alignment == RuleAlignment.PARTIAL for match in rule_matches):
            return AgreementStatus.PARTIAL

        if failed_rules:
            return AgreementStatus.CONFLICT

        confidence = float(diagnosis.get("confidence", 0.0) or 0.0)
        if unknown_rules or confidence < 0.55:
            return AgreementStatus.INSUFFICIENT_EVIDENCE

        return AgreementStatus.PARTIAL

    def _adjust_confidence(
        self,
        original: float,
        status: AgreementStatus,
        rule_matches: List[RuleEvidenceMatch],
        unknown_rules: List[Dict[str, Any]],
        rag_supporting_cases: List[str],
        rag_conflicting_cases: List[str],
    ) -> float:
        if status == AgreementStatus.AGREEMENT:
            adjusted = min(original + 0.08, 0.95)
        elif status == AgreementStatus.PARTIAL:
            adjusted = min(original, 0.72)
        elif status == AgreementStatus.CONFLICT:
            adjusted = min(original, 0.45)
        else:
            adjusted = min(original, 0.5)

        if unknown_rules:
            adjusted = min(adjusted, 0.65)
        if rag_conflicting_cases and not rag_supporting_cases:
            adjusted = min(adjusted, 0.6)
        if not rule_matches and not rag_supporting_cases:
            adjusted = min(adjusted, 0.55)
        return max(adjusted, 0.0)

    def _notes(
        self,
        status: AgreementStatus,
        rule_matches: List[RuleEvidenceMatch],
        unknown_rules: List[str],
        rag_supporting_cases: List[str],
        rag_conflicting_cases: List[str],
    ) -> List[str]:
        notes = [f"Overall reconciliation status: {status.value}."]
        for match in rule_matches:
            notes.append(f"{match.rule_name}: {match.alignment.value} - {match.reason}")
        if unknown_rules:
            notes.append(
                "Some rule checks returned UNKNOWN; collect more evidence before accepting a fix."
            )
        if rag_supporting_cases:
            notes.append(
                "Retrieved cases with related evidence: " + ", ".join(rag_supporting_cases)
            )
        if rag_conflicting_cases:
            notes.append(
                "Retrieved cases with different concepts: " + ", ".join(rag_conflicting_cases)
            )
        return notes

    def _review_reason(self, status: AgreementStatus) -> str:
        reasons = {
            AgreementStatus.AGREEMENT: "AI diagnosis and deterministic rule evidence agree; human review is still required before any fix.",
            AgreementStatus.PARTIAL: "AI diagnosis is related to rule/RAG evidence but the exact cause needs human confirmation.",
            AgreementStatus.CONFLICT: "AI diagnosis conflicts with deterministic rule evidence; human review must resolve the disagreement.",
            AgreementStatus.INSUFFICIENT_EVIDENCE: "Evidence is incomplete; human review should request more command output before approval.",
        }
        return reasons[status]

    def _recommended_action(self, status: AgreementStatus) -> str:
        actions = {
            AgreementStatus.AGREEMENT: "Human reviewer may accept after verifying the cited evidence and intended fix.",
            AgreementStatus.PARTIAL: "Human reviewer should inspect the partial match and edit or request confirmation evidence.",
            AgreementStatus.CONFLICT: "Do not accept the AI diagnosis until the conflicting rule evidence is explained.",
            AgreementStatus.INSUFFICIENT_EVIDENCE: "Collect the recommended next command output before approving a fix.",
        }
        return actions[status]

    def _rules_with_status(self, rules: Dict[str, Any], status: str) -> List[Dict[str, Any]]:
        results = rules.get("results", []) if isinstance(rules, dict) else []
        if not isinstance(results, list):
            return []
        return [rule for rule in results if rule.get("status") == status]

    def _diagnosis_text(self, diagnosis: Dict[str, Any]) -> str:
        evidence = diagnosis.get("evidence", [])
        alternatives = diagnosis.get("alternative_causes", [])
        fix_steps = diagnosis.get("fix_steps", [])
        parts = [
            diagnosis.get("root_cause", ""),
            diagnosis.get("concept", ""),
            diagnosis.get("osi_layer", ""),
            diagnosis.get("next_command", ""),
            " ".join(evidence if isinstance(evidence, list) else []),
            " ".join(alternatives if isinstance(alternatives, list) else []),
            " ".join(fix_steps if isinstance(fix_steps, list) else []),
        ]
        return " ".join(str(part).lower() for part in parts)

    def _contains_any(self, text: str, terms: Iterable[str]) -> bool:
        return any(term.lower() in text for term in terms)

    def _token_overlap(self, left: str, right: str) -> float:
        left_tokens = self._tokens(left)
        right_tokens = self._tokens(right)
        if not left_tokens or not right_tokens:
            return 0.0
        return len(left_tokens & right_tokens) / len(right_tokens)

    def _tokens(self, text: str) -> Set[str]:
        return {
            token
            for token in re.findall(r"[a-z0-9]+", text.lower())
            if len(token) > 2
        }

    def _to_dict(self, value: Any) -> Dict[str, Any]:
        if value is None:
            return {}
        if hasattr(value, "model_dump"):
            return value.model_dump()
        if hasattr(value, "to_dict"):
            return value.to_dict()
        if isinstance(value, dict):
            return value
        raise TypeError("Expected dict or object with to_dict()/model_dump()")
