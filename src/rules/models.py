"""
Data models for rule checker results and status tracking.
"""

from enum import Enum
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, asdict


class RuleCheckStatus(str, Enum):
    """Status of a rule check execution."""
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


@dataclass
class RuleResult:
    """Result of a single rule check."""
    
    rule_name: str
    status: RuleCheckStatus
    evidence: str
    severity: str = "Medium"  # Low, Medium, High, Critical
    details: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary."""
        result = {
            "rule_name": self.rule_name,
            "status": self.status.value,
            "evidence": self.evidence,
            "severity": self.severity,
        }
        if self.details:
            result["details"] = self.details
        return result
    
    def __str__(self) -> str:
        return f"[{self.status.value}] {self.rule_name}: {self.evidence}"


@dataclass
class AllRulesResult:
    """Combined results from all rule checks."""
    
    case_id: str
    total_rules: int
    passed: int
    failed: int
    unknown: int
    results: List[RuleResult]
    execution_time_ms: float = 0.0
    
    @property
    def overall_status(self) -> str:
        """Determine overall status: PASS if all rules pass, FAIL if any fail, UNKNOWN if any unknown."""
        if self.failed > 0:
            return "FAIL"
        elif self.unknown > 0:
            return "UNKNOWN"
        else:
            return "PASS"
    
    @property
    def pass_rate(self) -> float:
        """Calculate percentage of passing rules."""
        if self.total_rules == 0:
            return 0.0
        return (self.passed / self.total_rules) * 100
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary."""
        return {
            "case_id": self.case_id,
            "overall_status": self.overall_status,
            "total_rules": self.total_rules,
            "passed": self.passed,
            "failed": self.failed,
            "unknown": self.unknown,
            "pass_rate": f"{self.pass_rate:.1f}%",
            "execution_time_ms": self.execution_time_ms,
            "results": [r.to_dict() for r in self.results],
        }
    
    def __str__(self) -> str:
        header = f"\n{'='*60}\n"
        header += f"Rule Check Results for Case {self.case_id}\n"
        header += f"{'='*60}\n"
        header += f"Status: {self.overall_status} | Pass Rate: {self.pass_rate:.1f}% ({self.passed}/{self.total_rules})\n"
        header += f"Passed: {self.passed} | Failed: {self.failed} | Unknown: {self.unknown}\n"
        header += f"{'='*60}\n\n"
        
        details = ""
        for result in self.results:
            details += f"{result}\n"
        
        footer = f"\n{'='*60}\n"
        footer += f"Execution Time: {self.execution_time_ms:.2f}ms\n"
        footer += f"{'='*60}\n"
        
        return header + details + footer
