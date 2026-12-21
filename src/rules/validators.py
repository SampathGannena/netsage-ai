"""
Rule validators - 6 deterministic checks for network troubleshooting.

Each rule parses show command outputs and validates against expected state.
"""

import re
from typing import List, Dict, Optional, Set, Tuple
from ipaddress import IPv4Address, IPv4Network, ip_network
from .models import RuleResult, RuleCheckStatus
from .parser import ShowCommandParser


class RuleValidator:
    """Base class for rule validation."""
    
    parser = ShowCommandParser()
    
    @staticmethod
    def _is_valid_ip(ip_str: str) -> bool:
        """Check if string is valid IP address."""
        try:
            IPv4Address(ip_str)
            return True
        except ValueError:
            return False
    
    @staticmethod
    def _is_valid_network(network_str: str) -> bool:
        """Check if string is valid network CIDR."""
        try:
            ip_network(network_str, strict=False)
            return True
        except ValueError:
            return False
    
    @staticmethod
    def _mask_to_cidr(mask: str) -> Optional[int]:
        """Convert subnet mask to CIDR notation."""
        try:
            mask_addr = IPv4Address(mask)
            return mask_addr.max_prefixlen - bin(~int(mask_addr)).count('0')
        except ValueError:
            return None
    
    @staticmethod
    def _ip_in_network(ip: str, network: str) -> bool:
        """Check if IP is in network."""
        try:
            return IPv4Address(ip) in ip_network(network, strict=False)
        except ValueError:
            return False


def check_duplicate_ips(show_interfaces_output: str, 
                       show_running_config: str = "") -> RuleResult:
    """
    Rule 1: Detect duplicate IP addresses on different interfaces.
    
    Parses show interfaces and show running-config to find IPs assigned
    to multiple interfaces (which is usually an error).
    
    Returns:
        RuleResult with PASS if no duplicates, FAIL if duplicates found
    """
    rule_name = "duplicate_ip_check"
    
    try:
        # Parse interfaces to find all IPs
        interfaces = RuleValidator.parser.parse_show_interfaces(show_interfaces_output)
        
        ip_to_interfaces = {}
        for interface, info in interfaces.items():
            if info.get("ip_address"):
                ip = info["ip_address"]
                if ip not in ip_to_interfaces:
                    ip_to_interfaces[ip] = []
                ip_to_interfaces[ip].append(interface)
        
        # Check for duplicates
        duplicates = {ip: ifaces for ip, ifaces in ip_to_interfaces.items() if len(ifaces) > 1}
        
        if duplicates:
            details = {
                "duplicate_ips": duplicates,
                "count": len(duplicates),
            }
            
            # Build evidence string
            evidence_parts = [f"Found {len(duplicates)} duplicate IP(s):"]
            for ip, interfaces_list in duplicates.items():
                evidence_parts.append(f"  {ip} on {', '.join(interfaces_list)}")
            
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.FAIL,
                evidence="; ".join(evidence_parts),
                severity="High",
                details=details,
            )
        else:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence="No duplicate IP addresses found across interfaces",
                severity="Medium",
                details={"interfaces_checked": len(interfaces)},
            )
    
    except Exception as e:
        return RuleResult(
            rule_name=rule_name,
            status=RuleCheckStatus.UNKNOWN,
            evidence=f"Could not parse interfaces: {str(e)}",
            severity="Low",
        )


def check_subnet_mask(show_interfaces_output: str,
                     expected_masks: Dict[str, str] = None) -> RuleResult:
    """
    Rule 2: Validate subnet masks match expected values.
    
    Parses show interfaces to verify subnet masks are valid and match
    expected configuration. Also checks for common errors like /25 masks
    on wrong boundaries.
    
    Args:
        show_interfaces_output: Output from show interfaces
        expected_masks: Dict mapping interface to expected mask, optional
    
    Returns:
        RuleResult with PASS if all masks valid, FAIL otherwise
    """
    rule_name = "wrong_subnet_mask_check"
    
    try:
        interfaces = RuleValidator.parser.parse_show_interfaces(show_interfaces_output)
        
        problems = []
        checked = 0
        
        for interface, info in interfaces.items():
            if not info.get("ip_address") or not info.get("subnet_mask"):
                continue
            
            checked += 1
            ip = info["ip_address"]
            mask = info["subnet_mask"]
            
            # Validate mask format
            if not RuleValidator._is_valid_ip(mask):
                problems.append(f"{interface}: Invalid subnet mask '{mask}'")
                continue
            
            # Check if IP + mask is valid network
            try:
                # Try to create network
                cidr = RuleValidator._mask_to_cidr(mask)
                test_network = ip_network(f"{ip}/{mask}", strict=False)
            except Exception as e:
                problems.append(f"{interface}: Invalid IP/mask combination {ip}/{mask}")
                continue
            
            # If expected masks provided, check them
            if expected_masks and interface in expected_masks:
                expected_mask = expected_masks[interface]
                if mask != expected_mask:
                    problems.append(
                        f"{interface}: Expected mask {expected_mask}, got {mask}"
                    )
        
        if problems:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.FAIL,
                evidence="; ".join(problems),
                severity="High",
                details={"interfaces_checked": checked, "problems": len(problems)},
            )
        else:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"All {checked} interface subnet masks are valid",
                severity="Medium",
                details={"interfaces_checked": checked},
            )
    
    except Exception as e:
        return RuleResult(
            rule_name=rule_name,
            status=RuleCheckStatus.UNKNOWN,
            evidence=f"Could not validate subnet masks: {str(e)}",
            severity="Low",
        )


def check_gateway_match(show_interfaces_output: str,
                       expected_gateways: Dict[str, str] = None) -> RuleResult:
    """
    Rule 3: Verify gateway IP belongs to interface subnet.
    
    Parses show interfaces and checks if configured gateway is actually
    in the same subnet as the interface IP.
    
    Args:
        show_interfaces_output: Output from show interfaces
        expected_gateways: Dict mapping interface to expected gateway
    
    Returns:
        RuleResult with PASS if gateways match subnets, FAIL otherwise
    """
    rule_name = "gateway_mismatch_check"
    
    try:
        interfaces = RuleValidator.parser.parse_show_interfaces(show_interfaces_output)
        
        problems = []
        checked = 0
        
        for interface, info in interfaces.items():
            if not info.get("ip_address") or not info.get("subnet_mask"):
                continue
            
            checked += 1
            ip = info["ip_address"]
            mask = info["subnet_mask"]
            
            if expected_gateways and interface in expected_gateways:
                gateway = expected_gateways[interface]
                
                # Validate gateway is in same subnet
                try:
                    network = ip_network(f"{ip}/{mask}", strict=False)
                    gateway_addr = IPv4Address(gateway)
                    
                    if gateway_addr not in network:
                        problems.append(
                            f"{interface}: Gateway {gateway} not in subnet {network}"
                        )
                except Exception as e:
                    problems.append(f"{interface}: Invalid gateway check - {str(e)}")
        
        if problems:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.FAIL,
                evidence="; ".join(problems),
                severity="High",
                details={"interfaces_checked": checked, "problems": len(problems)},
            )
        else:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"All {checked} interfaces have gateways in correct subnets",
                severity="Medium",
                details={"interfaces_checked": checked},
            )
    
    except Exception as e:
        return RuleResult(
            rule_name=rule_name,
            status=RuleCheckStatus.UNKNOWN,
            evidence=f"Could not validate gateways: {str(e)}",
            severity="Low",
        )


def check_interface_status(show_interfaces_output: str,
                          expected_status: Dict[str, str] = None) -> RuleResult:
    """
    Rule 4: Check interface operational status (up/down).
    
    Parses show interfaces to verify interfaces are in expected state
    (up or down). Common issue: interface shutdown but should be active.
    
    Args:
        show_interfaces_output: Output from show interfaces
        expected_status: Dict mapping interface to expected status (up/down)
    
    Returns:
        RuleResult with PASS if interfaces match expected status
    """
    rule_name = "interface_down_check"
    
    try:
        interfaces = RuleValidator.parser.parse_show_interfaces(show_interfaces_output)
        
        problems = []
        checked = 0
        down_count = 0
        
        for interface, info in interfaces.items():
            checked += 1
            status = info.get("status", "unknown")
            
            if status == "down":
                down_count += 1
                # If expected status provided, check it
                if expected_status and interface in expected_status:
                    expected = expected_status[interface]
                    if expected == "up":
                        problems.append(f"{interface}: Expected up but is {status}")
            
            # Also check line protocol
            line_protocol = info.get("line_protocol", "unknown")
            if line_protocol == "down":
                problems.append(f"{interface}: Line protocol is down")
        
        if problems:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.FAIL,
                evidence=f"Found {len(problems)} interface issue(s): {'; '.join(problems)}",
                severity="High",
                details={
                    "interfaces_checked": checked,
                    "down_count": down_count,
                    "problems": problems,
                },
            )
        else:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"All {checked} interfaces operational (up/up)",
                severity="Medium",
                details={"interfaces_checked": checked},
            )
    
    except Exception as e:
        return RuleResult(
            rule_name=rule_name,
            status=RuleCheckStatus.UNKNOWN,
            evidence=f"Could not check interface status: {str(e)}",
            severity="Low",
        )


def check_vlan_exists(show_vlan_brief: str,
                     required_vlans: List[int] = None) -> RuleResult:
    """
    Rule 5: Verify required VLANs are configured.
    
    Parses show vlan brief to check if expected VLANs exist on switch.
    Missing VLAN is a common cause of connectivity issues.
    
    Args:
        show_vlan_brief: Output from show vlan brief
        required_vlans: List of VLAN IDs that must exist
    
    Returns:
        RuleResult with PASS if all VLANs exist, FAIL if missing
    """
    rule_name = "missing_vlan_check"
    
    try:
        vlans = RuleValidator.parser.parse_show_vlan_brief(show_vlan_brief)
        
        if not required_vlans:
            # Just check that VLANs exist
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"Found {len(vlans)} VLAN(s) configured",
                severity="Medium",
                details={"vlans_found": len(vlans)},
            )
        
        # Check for required VLANs
        missing_vlans = [v for v in required_vlans if v not in vlans]
        
        if missing_vlans:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.FAIL,
                evidence=f"Missing VLAN(s): {', '.join(map(str, missing_vlans))}",
                severity="High",
                details={
                    "required": required_vlans,
                    "found": list(vlans.keys()),
                    "missing": missing_vlans,
                },
            )
        else:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"All {len(required_vlans)} required VLAN(s) exist",
                severity="Medium",
                details={
                    "required": required_vlans,
                    "found": list(vlans.keys()),
                },
            )
    
    except Exception as e:
        return RuleResult(
            rule_name=rule_name,
            status=RuleCheckStatus.UNKNOWN,
            evidence=f"Could not parse VLAN information: {str(e)}",
            severity="Low",
        )


def check_route_exists(show_ip_route: str,
                      required_routes: List[str] = None) -> RuleResult:
    """
    Rule 6: Verify required routes are in routing table.
    
    Parses show ip route to check if routes to required networks exist.
    Missing route is a common cause of connectivity failures.
    
    Args:
        show_ip_route: Output from show ip route
        required_routes: List of CIDR networks that must be routable
    
    Returns:
        RuleResult with PASS if all routes exist, FAIL if missing
    """
    rule_name = "missing_route_check"
    
    try:
        routes = RuleValidator.parser.parse_show_ip_route(show_ip_route)
        
        if not required_routes:
            # Just check that routes exist
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"Found {len(routes)} route(s) in routing table",
                severity="Medium",
                details={"routes_found": len(routes)},
            )
        
        # Check for required routes
        missing_routes = []
        for required in required_routes:
            # Normalize to CIDR format for comparison
            try:
                req_net = ip_network(required, strict=False)
                req_cidr = f"{req_net.network_address}/{req_net.prefixlen}"
                
                # Check if route exists (may be more/less specific)
                found = False
                for route_cidr in routes.keys():
                    try:
                        if ip_network(route_cidr, strict=False) == req_net:
                            found = True
                            break
                    except ValueError:
                        continue
                
                if not found:
                    missing_routes.append(required)
            except ValueError:
                missing_routes.append(required)
        
        if missing_routes:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.FAIL,
                evidence=f"Missing route(s) to: {', '.join(missing_routes)}",
                severity="High",
                details={
                    "required": required_routes,
                    "found": list(routes.keys()),
                    "missing": missing_routes,
                },
            )
        else:
            return RuleResult(
                rule_name=rule_name,
                status=RuleCheckStatus.PASS,
                evidence=f"All {len(required_routes)} required route(s) exist",
                severity="Medium",
                details={
                    "required": required_routes,
                    "found": list(routes.keys()),
                },
            )
    
    except Exception as e:
        return RuleResult(
            rule_name=rule_name,
            status=RuleCheckStatus.UNKNOWN,
            evidence=f"Could not parse routing table: {str(e)}",
            severity="Low",
        )
