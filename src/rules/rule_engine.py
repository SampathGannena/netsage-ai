"""
Rule Engine - Orchestrates execution of all rule checks.

Coordinates parsing, validation, and result aggregation for complete
network diagnostics.
"""

import time
from typing import Dict, List, Optional, Any
from .models import RuleResult, RuleCheckStatus, AllRulesResult
from .validators import (
    check_duplicate_ips,
    check_subnet_mask,
    check_gateway_match,
    check_interface_status,
    check_vlan_exists,
    check_route_exists,
)


class RuleEngine:
    """
    Main rule checker engine.
    
    Executes all 6 deterministic checks and aggregates results.
    """
    
    # List of all rules in order
    RULES = [
        "duplicate_ip_check",
        "wrong_subnet_mask_check",
        "gateway_mismatch_check",
        "interface_down_check",
        "missing_vlan_check",
        "missing_route_check",
    ]
    
    def __init__(self):
        """Initialize rule engine."""
        self.rules_executed = 0
        self.last_results = None
    
    def run_all_rules(
        self,
        case_id: str,
        show_interfaces: str = "",
        show_vlan_brief: str = "",
        show_ip_route: str = "",
        show_ip_dhcp_pool: str = "",
        show_access_list: str = "",
        show_running_config: str = "",
        expected_vlans: List[int] = None,
        expected_routes: List[str] = None,
        expected_status: Dict[str, str] = None,
        expected_masks: Dict[str, str] = None,
        expected_gateways: Dict[str, str] = None,
    ) -> AllRulesResult:
        """
        Execute all 6 rule checks.
        
        Args:
            case_id: Case identifier
            show_interfaces: Output from 'show interfaces'
            show_vlan_brief: Output from 'show vlan brief'
            show_ip_route: Output from 'show ip route'
            show_ip_dhcp_pool: Output from 'show ip dhcp pool'
            show_access_list: Output from 'show access-list'
            show_running_config: Output from 'show running-config'
            expected_vlans: List of VLAN IDs that must exist
            expected_routes: List of routes that must exist
            expected_status: Dict of interface -> expected status (up/down)
            expected_masks: Dict of interface -> expected subnet mask
            expected_gateways: Dict of interface -> expected gateway
        
        Returns:
            AllRulesResult with combined results from all checks
        """
        start_time = time.time()
        results = []
        
        # Rule 1: Check for duplicate IPs
        result_1 = check_duplicate_ips(show_interfaces, show_running_config)
        results.append(result_1)
        
        # Rule 2: Check subnet masks
        result_2 = check_subnet_mask(show_interfaces, expected_masks)
        results.append(result_2)
        
        # Rule 3: Check gateway matches subnet
        result_3 = check_gateway_match(show_interfaces, expected_gateways)
        results.append(result_3)
        
        # Rule 4: Check interface status
        result_4 = check_interface_status(show_interfaces, expected_status)
        results.append(result_4)
        
        # Rule 5: Check VLAN existence
        result_5 = check_vlan_exists(show_vlan_brief, expected_vlans)
        results.append(result_5)
        
        # Rule 6: Check route existence
        result_6 = check_route_exists(show_ip_route, expected_routes)
        results.append(result_6)
        
        # Aggregate results
        execution_time = (time.time() - start_time) * 1000  # Convert to ms
        
        passed = sum(1 for r in results if r.status == RuleCheckStatus.PASS)
        failed = sum(1 for r in results if r.status == RuleCheckStatus.FAIL)
        unknown = sum(1 for r in results if r.status == RuleCheckStatus.UNKNOWN)
        
        all_results = AllRulesResult(
            case_id=case_id,
            total_rules=len(results),
            passed=passed,
            failed=failed,
            unknown=unknown,
            results=results,
            execution_time_ms=execution_time,
        )
        
        self.rules_executed = len(results)
        self.last_results = all_results
        
        return all_results
    
    def run_rules_from_context(
        self,
        case_id: str,
        context: Dict[str, Any],
    ) -> AllRulesResult:
        """
        Run rules using a context dictionary.
        
        Args:
            case_id: Case identifier
            context: Dict with show outputs and expected values
        
        Returns:
            AllRulesResult with combined results
        """
        return self.run_all_rules(
            case_id=case_id,
            show_interfaces=context.get("show_interfaces", ""),
            show_vlan_brief=context.get("show_vlan_brief", ""),
            show_ip_route=context.get("show_ip_route", ""),
            show_ip_dhcp_pool=context.get("show_ip_dhcp_pool", ""),
            show_access_list=context.get("show_access_list", ""),
            show_running_config=context.get("show_running_config", ""),
            expected_vlans=context.get("expected_vlans"),
            expected_routes=context.get("expected_routes"),
            expected_status=context.get("expected_status"),
            expected_masks=context.get("expected_masks"),
            expected_gateways=context.get("expected_gateways"),
        )
    
    def get_failing_rules(self) -> List[RuleResult]:
        """Get all failed rules from last execution."""
        if not self.last_results:
            return []
        return [r for r in self.last_results.results if r.status == RuleCheckStatus.FAIL]
    
    def get_unknown_rules(self) -> List[RuleResult]:
        """Get all unknown rules from last execution."""
        if not self.last_results:
            return []
        return [r for r in self.last_results.results if r.status == RuleCheckStatus.UNKNOWN]
    
    def get_passing_rules(self) -> List[RuleResult]:
        """Get all passing rules from last execution."""
        if not self.last_results:
            return []
        return [r for r in self.last_results.results if r.status == RuleCheckStatus.PASS]


class RuleContext:
    """Helper class to build rule context from lab data."""
    
    @staticmethod
    def from_case(case_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert case data to rule context.
        
        Expected case_data fields:
        - case_id
        - show_outputs (dict with individual show commands)
        - expected_fault
        - expected_vlans (optional)
        - expected_routes (optional)
        
        Returns:
            Context dict ready for RuleEngine
        """
        context = {
            "case_id": case_data.get("case_id", "UNKNOWN"),
        }
        
        # Extract show outputs
        show_outputs = case_data.get("show_outputs", {})
        if isinstance(show_outputs, str):
            # If it's a single string, try to parse it
            context["show_interfaces"] = show_outputs
        else:
            # If it's a dict, extract individual commands
            context["show_interfaces"] = show_outputs.get("show_interfaces", "")
            context["show_vlan_brief"] = show_outputs.get("show_vlan_brief", "")
            context["show_ip_route"] = show_outputs.get("show_ip_route", "")
            context["show_ip_dhcp_pool"] = show_outputs.get("show_ip_dhcp_pool", "")
            context["show_access_list"] = show_outputs.get("show_access_list", "")
            context["show_running_config"] = show_outputs.get("show_running_config", "")
        
        # Extract expected values
        if "expected_vlans" in case_data:
            context["expected_vlans"] = case_data["expected_vlans"]
        
        if "expected_routes" in case_data:
            context["expected_routes"] = case_data["expected_routes"]
        
        if "expected_status" in case_data:
            context["expected_status"] = case_data["expected_status"]
        
        if "expected_masks" in case_data:
            context["expected_masks"] = case_data["expected_masks"]
        
        if "expected_gateways" in case_data:
            context["expected_gateways"] = case_data["expected_gateways"]
        
        return context
