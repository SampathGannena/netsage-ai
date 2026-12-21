"""
NetSage AI - Python Rule Checker Module

This module implements 6 deterministic checks for network troubleshooting:
1. Duplicate IP detection
2. Subnet mask validation
3. Gateway reachability
4. Interface status
5. VLAN existence
6. Route existence

Each rule parses show command outputs and returns structured results.
"""

from .models import RuleResult, RuleCheckStatus
from .parser import ShowCommandParser
from .validators import (
    check_duplicate_ips,
    check_subnet_mask,
    check_gateway_match,
    check_interface_status,
    check_vlan_exists,
    check_route_exists,
)
from .rule_engine import RuleEngine, RuleContext

__all__ = [
    "RuleResult",
    "RuleCheckStatus",
    "ShowCommandParser",
    "check_duplicate_ips",
    "check_subnet_mask",
    "check_gateway_match",
    "check_interface_status",
    "check_vlan_exists",
    "check_route_exists",
    "RuleEngine",
    "RuleContext",
]
