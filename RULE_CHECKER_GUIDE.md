# Python Rule Checker — Usage Guide

## Quick Start

### 1. Basic Usage (Minimal)

```python
from src.rules import RuleEngine

engine = RuleEngine()

# Run all 6 rules
results = engine.run_all_rules(
    case_id="MY_CASE",
    show_interfaces=your_show_interfaces_output,
    show_vlan_brief=your_show_vlan_brief_output,
    show_ip_route=your_show_ip_route_output,
)

# View results
print(results)
```

### 2. With Expected State (Recommended)

```python
results = engine.run_all_rules(
    case_id="C001",
    show_interfaces=show_interfaces_output,
    show_vlan_brief=show_vlan_brief_output,
    show_ip_route=show_ip_route_output,
    # Expected configuration
    expected_vlans=[1, 10, 20],                    # VLANs that must exist
    expected_routes=["192.168.1.0/24", "10.0.0.0/8"],  # Routes that must exist
    expected_status={"Gi0/0": "up", "Gi0/1": "up"},    # Interface status
    expected_masks={"Gi0/0": "255.255.255.0"},         # Subnet masks
    expected_gateways={"Gi0/0": "192.168.1.1"},        # Gateway IPs
)

print(f"Overall: {results.overall_status}")
print(f"Pass Rate: {results.pass_rate:.1f}%")
```

### 3. Pretty Print Results

```python
# Automatic pretty printing
print(results)

# Output:
# ============================================================
# Rule Check Results for Case C001
# ============================================================
# Status: PASS | Pass Rate: 100.0% (6/6)
# Passed: 6 | Failed: 0 | Unknown: 0
# ============================================================
#
# [PASS] duplicate_ip_check: No duplicate IP addresses...
# [PASS] wrong_subnet_mask_check: All 2 interface subnet...
# ...
```

---

## Individual Rule Checks

### Rule 1: Duplicate IP Detection

**Purpose:** Find IPs assigned to multiple interfaces

**Input:**
- show interfaces output

**What it checks:**
- Each IP should be on only one interface
- Flags if same IP on multiple interfaces

**Usage:**
```python
from src.rules.validators import check_duplicate_ips

result = check_duplicate_ips(show_interfaces_output)

if result.status.value == "FAIL":
    print(f"Problem: {result.evidence}")
    # Output: "Found 1 duplicate IP(s): 192.168.1.1 on Gi0/0, Gi0/1"
```

### Rule 2: Subnet Mask Validation

**Purpose:** Verify subnet masks are valid and correct

**Input:**
- show interfaces output
- expected_masks dict (optional)

**What it checks:**
- Subnet mask format is valid
- IP + mask combination is valid
- Mask matches expected (if provided)

**Usage:**
```python
from src.rules.validators import check_subnet_mask

result = check_subnet_mask(
    show_interfaces_output,
    expected_masks={"Gi0/0": "255.255.255.0"}
)

if result.status.value == "FAIL":
    print(f"Mask issue: {result.evidence}")
    # Output: "Gi0/0: Expected mask 255.255.255.0, got 255.255.255.128"
```

### Rule 3: Gateway Mismatch

**Purpose:** Verify gateway IP is in same subnet as interface

**Input:**
- show interfaces output
- expected_gateways dict

**What it checks:**
- Gateway IP belongs to interface's subnet
- If Gi0/0 has IP 192.168.1.5/24, gateway must be in 192.168.1.0/24

**Usage:**
```python
from src.rules.validators import check_gateway_match

result = check_gateway_match(
    show_interfaces_output,
    expected_gateways={"Gi0/0": "192.168.1.1"}
)

if result.status.value == "FAIL":
    print(f"Gateway problem: {result.evidence}")
    # Output: "Gi0/0: Gateway 10.0.0.1 not in subnet 192.168.1.0/24"
```

### Rule 4: Interface Status

**Purpose:** Verify interfaces are up/down as expected

**Input:**
- show interfaces output
- expected_status dict (optional)

**What it checks:**
- Interface status matches expected
- Line protocol status is up (when expected)
- Flags interfaces that are down unexpectedly

**Usage:**
```python
from src.rules.validators import check_interface_status

result = check_interface_status(
    show_interfaces_output,
    expected_status={"Gi0/0": "up", "Gi0/1": "up"}
)

if result.status.value == "FAIL":
    print(f"Interface issue: {result.evidence}")
    # Output: "Gi0/0: Expected up but is down; Line protocol is down"
```

### Rule 5: VLAN Existence

**Purpose:** Verify required VLANs are configured

**Input:**
- show vlan brief output
- required_vlans list (optional)

**What it checks:**
- Required VLANs exist in switch
- VLAN is active (status = active)

**Usage:**
```python
from src.rules.validators import check_vlan_exists

result = check_vlan_exists(
    show_vlan_brief_output,
    required_vlans=[1, 10, 20]
)

if result.status.value == "FAIL":
    print(f"VLAN problem: {result.evidence}")
    # Output: "Missing VLAN(s): 10"
    print(f"Details: {result.details}")
    # {found: [1, 20], missing: [10], required: [1, 10, 20]}
```

### Rule 6: Route Existence

**Purpose:** Verify required routes exist in routing table

**Input:**
- show ip route output
- required_routes list (optional)

**What it checks:**
- Required destination networks are routable
- Route exists in routing table (may be static or dynamic)

**Usage:**
```python
from src.rules.validators import check_route_exists

result = check_route_exists(
    show_ip_route_output,
    required_routes=["192.168.1.0/24", "10.0.0.0/8"]
)

if result.status.value == "FAIL":
    print(f"Route problem: {result.evidence}")
    # Output: "Missing route(s) to: 10.0.0.0/8"
```

---

## Working with Results

### Check Overall Status

```python
if results.overall_status == "PASS":
    print("✓ All checks passed")
elif results.overall_status == "FAIL":
    print("✗ Some checks failed")
    print(f"  Failed: {results.failed}/{results.total_rules}")
else:
    print("? Some checks returned unknown")
```

### Get Pass Rate

```python
print(f"Pass Rate: {results.pass_rate:.1f}%")

if results.pass_rate >= 83:  # 5 out of 6
    print("Most checks passed, minor issues")
elif results.pass_rate >= 50:
    print("Significant issues found")
else:
    print("Critical issues found")
```

### Iterate Through Results

```python
for rule_result in results.results:
    print(f"\nRule: {rule_result.rule_name}")
    print(f"Status: {rule_result.status.value}")
    print(f"Severity: {rule_result.severity}")
    print(f"Evidence: {rule_result.evidence}")
    
    if rule_result.details:
        print(f"Details: {rule_result.details}")
```

### Filter Results

```python
# Get only failed rules
failed = engine.get_failing_rules()
print(f"Found {len(failed)} failed rule(s)")

for rule in failed:
    print(f"  ✗ {rule.rule_name}: {rule.evidence}")

# Get only passing rules
passing = engine.get_passing_rules()
print(f"Found {len(passing)} passing rule(s)")

# Get unknown rules
unknown = engine.get_unknown_rules()
if unknown:
    print(f"Warning: {len(unknown)} rules returned UNKNOWN status")
```

### Export to JSON

```python
import json

# Convert to dictionary
results_dict = results.to_dict()

# Pretty print JSON
json_str = json.dumps(results_dict, indent=2)
print(json_str)

# Save to file
with open("results.json", "w") as f:
    json.dump(results_dict, f, indent=2)
```

---

## Working with Show Command Outputs

### Get from Packet Tracer

1. Open Packet Tracer terminal
2. Run: `show interfaces`
3. Copy full output
4. Paste into Python string:

```python
show_interfaces = """
GigabitEthernet0/0 is up, line protocol is up
  Hardware is iGbE, address is 0001.9637.be78
  MTU 1500 bytes, BW 1000000 Kbit
  
GigabitEthernet0/1 is up, line protocol is up
  Internet address is 192.168.1.1 255.255.255.0
  ...
"""
```

### Get from File

```python
# Read show output from file
with open("show_interfaces.txt", "r") as f:
    show_interfaces = f.read()

# Use with rule checker
results = engine.run_all_rules(
    case_id="C001",
    show_interfaces=show_interfaces,
    ...
)
```

### Get from Device

```python
# Using paramiko (SSH to device)
import paramiko

ssh = paramiko.SSHClient()
ssh.connect("192.168.1.1")
stdin, stdout, stderr = ssh.exec_command("show interfaces")
show_interfaces = stdout.read().decode()

# Use with rule checker
results = engine.run_all_rules(
    case_id="DEVICE_C",
    show_interfaces=show_interfaces,
    ...
)
```

---

## Real-World Example: Troubleshooting DHCP Issue

```python
# Case: Clients getting APIPA instead of DHCP

show_interfaces = """
GigabitEthernet0/0 is up, line protocol is up
  Internet address is 10.0.0.1 255.255.255.0
  
GigabitEthernet0/1 is up, line protocol is up
  Internet address is 10.0.0.2 255.255.255.0  ← DUPLICATE!
"""

show_vlan_brief = """
VLAN 1   default                          active    Gi0/0, Gi0/1
VLAN 10  SERVERS                          active    Gi0/2
"""

show_ip_route = """
C  10.0.0.0/24 is directly connected, Gi0/0
C  10.0.0.0/24 is directly connected, Gi0/1  ← DUPLICATE ROUTE!
C  192.168.1.0/24 is directly connected, Vlan10
"""

# Expected: DHCP on Gi0/1 with separate gateway
expected_gateways = {
    "Gi0/0": "10.0.0.1",   # Management
    "Gi0/1": "10.1.0.1",   # DHCP server (wrong!)
}

# Run rules
results = engine.run_all_rules(
    case_id="DHCP_ISSUE",
    show_interfaces=show_interfaces,
    show_vlan_brief=show_vlan_brief,
    show_ip_route=show_ip_route,
    expected_gateways=expected_gateways,
)

# Results show:
# Rule 1: FAIL - Duplicate IPs on Gi0/0, Gi0/1
# Rule 2: PASS - Masks valid
# Rule 3: FAIL - Gateway 10.1.0.1 not in 10.0.0.0/24
# Rule 4: PASS - Interfaces up
# Rule 5: PASS - VLANs exist
# Rule 6: FAIL - Route issues

# Diagnosis: Interfaces incorrectly configured with same subnet
```

---

## Troubleshooting Parser Issues

### If show command not parsing

**Problem:** Parser returns empty results

**Solution:**
```python
# Check what parser extracted
from src.rules import ShowCommandParser

parser = ShowCommandParser()

# Parse manually
interfaces = parser.parse_show_interfaces(show_interfaces)
print(interfaces)  # Debug output

# If empty, check:
# 1. Output format matches Cisco standard
# 2. No extra whitespace issues
# 3. Interface names use correct format (Gi0/0, not FastEthernet 0/0)
```

### If rules return UNKNOWN

**Problem:** Rule status is UNKNOWN instead of PASS/FAIL

**Solution:**
```python
# Check rule result details
for result in results.results:
    if result.status.value == "UNKNOWN":
        print(f"Unknown rule: {result.rule_name}")
        print(f"Reason: {result.evidence}")
        
        # Usually means:
        # 1. Parser couldn't parse input
        # 2. Expected parameters not provided
        # 3. Malformed Cisco output
```

---

## Advanced: Custom Integration

### Integration with RAG

```python
from src.rules import RuleEngine

def extract_rule_features(case_data):
    """Extract rule results as features for RAG."""
    engine = RuleEngine()
    
    results = engine.run_all_rules(
        case_id=case_data["case_id"],
        show_interfaces=case_data.get("show_interfaces", ""),
        show_vlan_brief=case_data.get("show_vlan_brief", ""),
        show_ip_route=case_data.get("show_ip_route", ""),
    )
    
    # Extract features
    features = {
        "overall_status": results.overall_status,
        "pass_rate": results.pass_rate,
        "failed_rules": [r.rule_name for r in results.results if r.status.value == "FAIL"],
        "failed_count": results.failed,
    }
    
    return features
```

### Integration with LLM

```python
from src.rules import RuleEngine

def build_llm_context(case_data):
    """Build LLM prompt context from rules."""
    engine = RuleEngine()
    
    results = engine.run_all_rules(
        case_id=case_data["case_id"],
        show_interfaces=case_data.get("show_interfaces", ""),
        show_vlan_brief=case_data.get("show_vlan_brief", ""),
        show_ip_route=case_data.get("show_ip_route", ""),
    )
    
    # Build context string
    context = f"""
Network Diagnostic Results:
- Status: {results.overall_status}
- Pass Rate: {results.pass_rate:.1f}%

Detailed Findings:
"""
    
    for result in results.results:
        context += f"\n- {result.rule_name}: {result.status.value}"
        context += f"\n  Evidence: {result.evidence}"
        context += f"\n  Severity: {result.severity}"
    
    return context
```

---

## Performance Tips

### For Large Networks

```python
# Only run specific rules you need
from src.rules.validators import check_interface_status, check_vlan_exists

# Check interfaces only
interfaces_result = check_interface_status(show_interfaces)

# Check VLANs only  
vlans_result = check_vlan_exists(show_vlan_brief, required_vlans)

# Combine manually if needed
```

### For Batch Processing

```python
from src.rules import RuleEngine

engine = RuleEngine()

# Process multiple cases
cases = [case1, case2, case3, ...]
results_list = []

for case in cases:
    results = engine.run_all_rules(
        case_id=case["case_id"],
        show_interfaces=case["show_interfaces"],
        show_vlan_brief=case["show_vlan_brief"],
        show_ip_route=case["show_ip_route"],
    )
    results_list.append(results)

# Analyze results
passed = sum(1 for r in results_list if r.overall_status == "PASS")
print(f"Passed: {passed}/{len(results_list)}")
```

---

## API Reference

### RuleEngine

```python
class RuleEngine:
    def run_all_rules(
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
    ) -> AllRulesResult
    
    def get_failing_rules(self) -> List[RuleResult]
    def get_passing_rules(self) -> List[RuleResult]
    def get_unknown_rules(self) -> List[RuleResult]
```

### RuleResult

```python
@dataclass
class RuleResult:
    rule_name: str              # e.g., "duplicate_ip_check"
    status: RuleCheckStatus     # PASS, FAIL, UNKNOWN
    evidence: str               # Human-readable explanation
    severity: str = "Medium"    # Low, Medium, High, Critical
    details: Dict = None        # Structured data
    
    def to_dict(self) -> Dict
    def __str__(self) -> str
```

### AllRulesResult

```python
@dataclass
class AllRulesResult:
    case_id: str                 # Case identifier
    total_rules: int             # 6
    passed: int                  # Number passed
    failed: int                  # Number failed
    unknown: int                 # Number unknown
    results: List[RuleResult]    # Individual results
    execution_time_ms: float     # Performance metric
    
    @property
    def overall_status(self) -> str    # PASS, FAIL, UNKNOWN
    @property
    def pass_rate(self) -> float       # 0-100%
    
    def to_dict(self) -> Dict
    def __str__(self) -> str
```

---

## Next Steps

1. **Try the validation tests:** `python validate_phase3.py`
2. **Run the example:** `python example_lab_c001.py`
3. **Apply to your case:** Use examples as template
4. **Integrate with Phase 4:** RAG knowledge base

---

**For more details, see PHASE3_COMPLETE.md**
