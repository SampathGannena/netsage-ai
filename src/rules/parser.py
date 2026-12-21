"""
Parser for Cisco show command outputs.

Extracts structured data from various show commands used in labs.
"""

import re
from typing import List, Dict, Optional, Tuple, Set
from ipaddress import IPv4Address, IPv4Network


class ShowCommandParser:
    """Parser for Cisco show commands."""
    
    @staticmethod
    def parse_show_vlan_brief(output: str) -> Dict[int, Dict[str, any]]:
        """
        Parse 'show vlan brief' output.
        
        Returns:
            Dict mapping VLAN ID to VLAN info (name, status, ports)
        """
        vlans = {}
        lines = output.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            # Skip header and empty lines
            if not line or line.startswith('VLAN') or line.startswith('---'):
                continue
            
            # Format: VLAN_ID  Name                             Status    Ports
            # Example: 1      default                          active    Gi0/0, Gi0/1
            parts = line.split()
            if len(parts) >= 3:
                try:
                    vlan_id = int(parts[0])
                    vlan_name = parts[1]
                    status = parts[2]
                    ports = ' '.join(parts[3:]) if len(parts) > 3 else ""
                    
                    vlans[vlan_id] = {
                        "name": vlan_name,
                        "status": status,
                        "ports": ports,
                    }
                except ValueError:
                    continue
        
        return vlans
    
    @staticmethod
    def parse_show_interfaces(output: str) -> Dict[str, Dict[str, any]]:
        """
        Parse 'show interfaces' output.
        
        Returns:
            Dict mapping interface name to interface info (status, IP, etc)
        """
        interfaces = {}
        current_interface = None
        
        lines = output.strip().split('\n')
        for line in lines:
            # Interface line starts with interface name
            if re.match(r'^[A-Za-z]+\d+(/\d+)?(\s|$)', line):
                # Parse "GigabitEthernet0/0 is up, line protocol is up"
                parts = line.split()
                if len(parts) >= 4:
                    current_interface = parts[0]
                    
                    # Extract interface status
                    status = "up" if "up" in line.lower() else "down"
                    line_protocol = "up" if "line protocol is up" in line.lower() else "down"
                    
                    interfaces[current_interface] = {
                        "status": status,
                        "line_protocol": line_protocol,
                        "ip_address": None,
                        "subnet_mask": None,
                    }
            
            elif current_interface and "Internet address is" in line:
                # Parse "Internet address is 192.168.1.1 255.255.255.0"
                match = re.search(r'Internet address is ([\d.]+) ([\d.]+)', line)
                if match:
                    interfaces[current_interface]["ip_address"] = match.group(1)
                    interfaces[current_interface]["subnet_mask"] = match.group(2)
        
        return interfaces
    
    @staticmethod
    def parse_show_ip_route(output: str) -> Dict[str, Dict[str, any]]:
        """
        Parse 'show ip route' output.
        
        Returns:
            Dict mapping network CIDR to route info (via, metric, etc)
        """
        routes = {}
        lines = output.strip().split('\n')
        
        for line in lines:
            line = line.strip()
            
            # Skip header and empty lines
            if not line or line.startswith('Codes') or line.startswith('Gateway'):
                continue
            
            # Format: C  192.168.1.0/24 is directly connected, Gi0/0
            # Format: S  10.0.0.0/8 [1/0] via 192.168.1.1
            if re.match(r'^[A-Z]\s+', line):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        network = parts[1]
                        protocol = parts[0]
                        
                        if "is directly connected" in line:
                            via = "direct"
                            interface = parts[-1]
                        elif "via" in line:
                            via_index = line.find("via")
                            via_parts = line[via_index:].split()
                            via = via_parts[1] if len(via_parts) > 1 else "unknown"
                            interface = via_parts[2] if len(via_parts) > 2 else "unknown"
                        else:
                            continue
                        
                        routes[network] = {
                            "protocol": protocol,
                            "via": via,
                            "interface": interface,
                        }
                    except (ValueError, IndexError):
                        continue
        
        return routes
    
    @staticmethod
    def parse_show_ip_dhcp_pool(output: str) -> Dict[str, Dict[str, any]]:
        """
        Parse 'show ip dhcp pool' output.
        
        Returns:
            Dict mapping pool name to pool info (range, leased, etc)
        """
        pools = {}
        current_pool = None
        
        lines = output.strip().split('\n')
        for line in lines:
            line_stripped = line.strip()
            
            # Pool name line
            if line_stripped.startswith('Pool'):
                # Format: "Pool POOL_NAME:"
                match = re.search(r'Pool\s+(\w+)', line_stripped)
                if match:
                    current_pool = match.group(1)
                    pools[current_pool] = {
                        "network": None,
                        "leased": 0,
                        "available": 0,
                    }
            
            elif current_pool:
                # Parse pool details
                if "Network:" in line:
                    match = re.search(r'Network:\s+([\d.]+)/([\d.]+)', line)
                    if match:
                        pools[current_pool]["network"] = f"{match.group(1)}/{match.group(2)}"
                
                elif "Leased addresses:" in line:
                    match = re.search(r'Leased addresses:\s+(\d+)', line)
                    if match:
                        pools[current_pool]["leased"] = int(match.group(1))
                
                elif "Available addresses:" in line:
                    match = re.search(r'Available addresses:\s+(\d+)', line)
                    if match:
                        pools[current_pool]["available"] = int(match.group(1))
        
        return pools
    
    @staticmethod
    def parse_show_access_list(output: str) -> Dict[int, List[Dict[str, any]]]:
        """
        Parse 'show access-list' output.
        
        Returns:
            Dict mapping ACL number to list of ACL entries
        """
        acls = {}
        current_acl = None
        
        lines = output.strip().split('\n')
        for line in lines:
            line_stripped = line.strip()
            
            if not line_stripped:
                continue
            
            # ACL header line: "Extended IP access list 150"
            match = re.match(r'(Standard|Extended)?\s*IP access list (\d+)', line_stripped)
            if match:
                current_acl = int(match.group(2))
                acls[current_acl] = []
                continue
            
            # ACL entry lines
            if current_acl is not None:
                # Format: "10 permit tcp any any eq 22"
                # Format: "20 deny ip 192.168.1.0 0.0.0.255 192.168.2.0 0.0.0.255"
                match = re.match(r'(\d+)\s+(permit|deny)\s+(.+)', line_stripped)
                if match:
                    acls[current_acl].append({
                        "sequence": int(match.group(1)),
                        "action": match.group(2),
                        "rule": match.group(3),
                    })
        
        return acls
    
    @staticmethod
    def parse_show_running_config(output: str) -> Dict[str, any]:
        """
        Parse 'show running-config' output.
        
        Returns:
            Dict with interface configs, VLAN configs, etc
        """
        config = {
            "interfaces": {},
            "vlans": {},
            "dhcp_pools": [],
            "acls": {},
            "routes": [],
        }
        
        current_section = None
        current_interface = None
        current_pool = None
        
        lines = output.strip().split('\n')
        
        for line in lines:
            line_stripped = line.strip()
            
            # Interface configuration
            if line_stripped.startswith('interface '):
                current_interface = line_stripped.split()[1]
                config["interfaces"][current_interface] = {
                    "vlan": None,
                    "ip_address": None,
                    "ip_mask": None,
                    "status": None,
                }
                current_section = "interface"
                current_pool = None
                continue
            
            # VLAN configuration
            elif line_stripped.startswith('vlan '):
                vlan_id = line_stripped.split()[1]
                config["vlans"][vlan_id] = {}
                current_section = "vlan"
                current_interface = None
                current_pool = None
                continue
            
            # DHCP pool configuration
            elif line_stripped.startswith('ip dhcp pool '):
                current_pool = line_stripped.split()[-1]
                config["dhcp_pools"].append({"name": current_pool})
                current_section = "dhcp"
                current_interface = None
                continue
            
            # Access list configuration
            elif line_stripped.startswith('access-list '):
                match = re.match(r'access-list\s+(\d+)\s+(permit|deny)\s+(.+)', line_stripped)
                if match:
                    acl_num = match.group(1)
                    if acl_num not in config["acls"]:
                        config["acls"][acl_num] = []
                    config["acls"][acl_num].append({
                        "action": match.group(2),
                        "rule": match.group(3),
                    })
                current_section = "acl"
                continue
            
            # IP route configuration
            elif line_stripped.startswith('ip route '):
                config["routes"].append(line_stripped)
                current_section = "route"
                continue
            
            # Parse details based on current section
            if current_section == "interface" and current_interface:
                if "ip address" in line_stripped:
                    parts = line_stripped.split()
                    if len(parts) >= 3:
                        config["interfaces"][current_interface]["ip_address"] = parts[2]
                        if len(parts) >= 4:
                            config["interfaces"][current_interface]["ip_mask"] = parts[3]
                
                elif "switchport access vlan" in line_stripped:
                    vlan = line_stripped.split()[-1]
                    config["interfaces"][current_interface]["vlan"] = vlan
                
                elif "shutdown" in line_stripped:
                    config["interfaces"][current_interface]["status"] = "down"
                elif "no shutdown" in line_stripped:
                    config["interfaces"][current_interface]["status"] = "up"
            
            elif current_section == "dhcp" and current_pool:
                if "network" in line_stripped:
                    parts = line_stripped.split()
                    if len(parts) >= 2:
                        config["dhcp_pools"][-1]["network"] = parts[1]
        
        return config
    
    @staticmethod
    def extract_all_ips(output: str) -> Set[str]:
        """Extract all IP addresses from show command output."""
        ip_pattern = r'\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b'
        ips = set(re.findall(ip_pattern, output))
        return ips
    
    @staticmethod
    def extract_all_vlans(output: str) -> Set[int]:
        """Extract all VLAN IDs from output."""
        # Look for VLAN in format: vlan 10, VLAN 20, etc.
        vlan_pattern = r'[Vv][Ll][Aa][Nn]\s*(\d+)'
        vlans = set()
        for match in re.finditer(vlan_pattern, output):
            try:
                vlans.add(int(match.group(1)))
            except ValueError:
                continue
        return vlans
    
    @staticmethod
    def extract_all_interfaces(output: str) -> Set[str]:
        """Extract all interface names from output."""
        # Cisco interface patterns: Gi0/0, Et0/0, Fa0/0, etc.
        interface_pattern = r'(?:Gi|Et|Fa|Te|Po|Vlan|Serial)[\d/]+'
        interfaces = set(re.findall(interface_pattern, output, re.IGNORECASE))
        return interfaces
