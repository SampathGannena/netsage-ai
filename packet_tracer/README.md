# Packet Tracer Labs — Complete Troubleshooting Scenarios

## Overview

This folder contains detailed network troubleshooting lab scenarios corresponding to each of the 30 cases in `data/cases.csv`.

Each lab includes:
- Complete network topology (diagram + description)
- Device configurations (Cisco running-config excerpts)
- Step-by-step setup instructions
- Symptom reproduction procedures
- Diagnostic commands with expected outputs
- Root cause analysis
- Step-by-step fixes
- Verification procedures

## Lab Structure

### By Type

**5 Representative Labs (Detailed)** — Full documentation
- [C001_VLAN_Access_Port_Mismatch.md](labs/C001_VLAN_Access_Port_Mismatch.md) — Easy
- [C003_Native_VLAN_Mismatch.md](labs/C003_Native_VLAN_Mismatch.md) — Medium
- [C009_DHCP_Pool_Exhausted.md](labs/C009_DHCP_Pool_Exhausted.md) — Medium
- [C021_ACL_Blocks_Traffic.md](labs/C021_ACL_Blocks_Traffic.md) — Medium
- [C029_Guest_Isolation_Breach.md](labs/C029_Guest_Isolation_Breach.md) — Hard (Critical Security Issue)

**25 Additional Labs** — Mapped in `labs.csv` with topology references
- See [labs.csv](labs.csv) for complete mapping

### Lab Metadata (labs.csv)

| Column | Purpose |
|--------|---------|
| case_id | Reference to case in cases.csv |
| lab_name | Human-readable lab name |
| topology_type | Category (Single_Switch, DHCP_Network, etc.) |
| device_count | Number of devices (switches, routers, hosts) |
| switches | Number of switches in topology |
| routers | Number of routers in topology |
| hosts | Number of hosts (PCs, servers) |
| difficulty | Easy, Medium, or Hard |
| setup_time_min | Estimated time to set up in Packet Tracer |
| osi_focus | Dominant OSI layer (Layer 2–4) |
| reproducibility | High or Medium (how reliably symptom can be reproduced) |
| status | Ready, In_Progress, etc. |

## Quick Reference: Lab Difficulties

### Easy (5-8 min setup)
- C001: VLAN access port mismatch
- C004: VLAN no active ports
- C005: Router interface down
- C006: Gateway IP mismatch
- C011: DHCP excluded range
- C012: DHCP wrong network
- C014: DNS not in DHCP
- C016: Missing default route
- C028: SSID broadcast disabled

### Medium (10-12 min setup)
- C003: Native VLAN mismatch
- C002: Trunk VLAN missing
- C007: Physical link errors
- C008: Multiple gateway IPs
- C009: DHCP pool exhausted
- C010: DHCP relay missing
- C013: DNS server unreachable
- C015: External DNS wrong
- C017: Inter-VLAN route missing
- C020: Static route bad next hop
- C021: ACL blocks traffic
- C022: ACL wrong direction
- C023: Implicit deny ACL
- C024: ACL wildcard wrong
- C025: NAT not configured
- C026: NAT inside/outside reversed
- C027: NAT static conflict

### Hard (15-20 min setup)
- C018: Route metric wrong (OSPF)
- C019: RIP over OSPF
- C029: Guest isolation breach (Critical)
- C030: Wireless VLAN not routed

## Using These Labs

### For Learning

1. **Pick a lab by difficulty** (easy → medium → hard progression)
2. **Read the topology diagram** to understand the network
3. **Set up in Packet Tracer** following the configuration
4. **Reproduce the symptom** using the reproduction steps
5. **Run diagnostic commands** to gather evidence
6. **Analyze root cause** before reading the solution
7. **Apply the fix** and verify it resolves the issue

### For Demo/Presentation

1. **Set up the lab beforehand** (especially hard ones)
2. **Save a broken state** (.pka file)
3. **Live troubleshoot** while explaining symptoms
4. **Run show commands** to demonstrate evidence
5. **Apply fix on camera**
6. **Verify resolution** with final tests

### For Automated Testing

```python
import pandas as pd

# Load lab metadata
labs = pd.read_csv('labs.csv')

# Get Easy labs for beginners
easy_labs = labs[labs['difficulty'] == 'Easy']

# Get a Medium lab with short setup time
quick_med = labs[(labs['difficulty'] == 'Medium') & 
                 (labs['setup_time_min'] <= 10)]

# Get hard labs for comprehensive testing
hard_labs = labs[labs['difficulty'] == 'Hard']

# Get labs by OSI layer
layer3_labs = labs[labs['osi_focus'] == 'Layer 3']
```

## Lab Setup Quick Start

### Minimum Viable Lab (Easy — 5 min)

Start with **C001: VLAN Access Port Mismatch**

**Packet Tracer setup:**
1. Create 1 switch (Catalyst 2960)
2. Create 3 PCs
3. Connect PCs to switch ports Gi0/1, Gi0/2, Gi0/3
4. Configure VLANs 10 and 20
5. Put Gi0/1 in VLAN 1 (BROKEN)
6. Put Gi0/2 in VLAN 20
7. Put Gi0/3 in VLAN 10
8. Test: PC1 cannot ping PC3
9. Fix: Move Gi0/1 to VLAN 10
10. Verify: PC1 can now ping PC3

**Time: 5 minutes**
**No router needed**
**Perfect for beginners**

### Intermediate Lab (Medium — 10 min)

Try **C009: DHCP Pool Exhausted**

**Packet Tracer setup:**
1. Create 1 switch
2. Create 1 router
3. Create 4+ PCs (or simulate many DHCP requests)
4. Configure switch trunk to router
5. Configure VLAN on router
6. Enable DHCP on router
7. Test: Some PCs get APIPA (169.254.x.x)
8. Fix: Increase pool or reduce lease time
9. Verify: New PCs get valid IPs

**Time: 10 minutes**
**Requires understanding DHCP**

### Advanced Lab (Hard — 15 min)

Try **C029: Guest Isolation Breach**

**Packet Tracer setup:**
1. 2 switches: access switch SW1 and Layer 3 switch R1 (no separate router)
2. 1 access point
3. 1 employee PC and 1 internal file server
4. 1 guest WiFi client
5. Configure VLANs 10 (internal) and 100 (guest)
6. Trunk SW1 to R1 and enable `ip routing` on R1
7. Test: Guest can access the internal server (vulnerability)
8. Apply an ACL inbound on R1's VLAN 100 SVI
9. Verify: Guest is blocked while internal connectivity remains

**Time: 15 minutes**
**Comprehensive test of VLAN, routing, and ACL**
**Critical security scenario**

## Detailed Lab Documents

### Contents of Each Lab File

Each detailed lab includes:

1. **Metadata**: Case reference, difficulty, OSI layer, severity
2. **Symptom**: User-facing problem description
3. **Topology Diagram**: ASCII art showing network layout
4. **Network Configuration**: Detailed device settings
5. **Cisco Config Excerpt**: Running-config snippet
6. **Why It Fails**: Explanation of the root cause
7. **Reproducing**: Step-by-step to cause the symptom
8. **Diagnostic Commands**: Show outputs with evidence
9. **Root Cause**: Summary of the problem
10. **Fix Steps**: Multiple fix options with code
11. **Verification**: How to confirm the fix works
12. **Checklist**: Step-by-step setup and testing
13. **Learning**: Key concepts from this lab

## Reproducing Symptoms in Packet Tracer

### General Steps

1. **Create topology** following diagram
2. **Configure devices** using provided Cisco config
3. **Power on devices** (auto in modern PT)
4. **Run simulations** to exchange routing/spanning-tree info
5. **Test connectivity** as described (ping, telnet, etc.)
6. **Expected behavior**: Symptom appears

### Testing Connectivity

In Packet Tracer:
```
PC > Command Prompt > ping [target-ip]
  → Shows success/timeout
  
PC > Command Prompt > ipconfig
  → Shows IP configuration
  → Look for 169.254.x.x (APIPA) as failure indicator
  
PC > Command Prompt > tracert [target-ip]
  → Shows routing path
  
Switch > CLI > show vlan brief
  → Displays VLAN membership
```

## Capturing Show Outputs

**For documentation**, capture actual Cisco show command output:

1. Open device CLI in Packet Tracer
2. Enter command (e.g., `show vlan brief`)
3. Copy output to clipboard
4. Paste into lab documentation

**Example captured output:**
```
Router# show ip route
Codes: C - connected, S - static, R - RIP, M - mobile, B - BGP
...
C    192.168.10.0/24 is directly connected, Vlan10
C    192.168.20.0/24 is directly connected, Vlan20
S    10.0.0.0/8 [1/0] via 172.16.0.1
```

## Troubleshooting Common PT Issues

### Device Doesn't Respond

- **Check**: Is interface IP configured?
- **Fix**: Go to device > Config tab > Interface > set IP
- **Verify**: `ping` device

### Can't SSH/Telnet to Device

- **Check**: Is vty access configured?
- **Fix**: Add `line vty 0 15` and `password [pwd]` in running-config
- **Verify**: `telnet [device-ip]`

### VLAN Traffic Not Passing

- **Check**: Is trunk configured correctly?
- **Fix**: Set `switchport mode trunk` and `allowed vlan`
- **Verify**: `show interfaces trunk`

### No DHCP IP

- **Check**: Is DHCP enabled on router?
- **Fix**: Configure `ip dhcp pool [name]`
- **Verify**: `show ip dhcp binding`

## Saving and Reusing Labs

### Save Broken State

```
File > Save As > "C001_BROKEN.pka"
```

This captures the network in its broken (symptomatic) state.

### Save Fixed State

```
File > Save As > "C001_FIXED.pka"
```

This captures after the fix is applied.

### Create Timeline

For demo purposes, save multiple states:
- `C001_BROKEN.pka` — Original problem
- `C001_DIAGNOSED.pka` — After running show commands
- `C001_FIXED.pka` — After applying fix
- `C001_VERIFIED.pka` — After verification tests

## Lab Mapping to Cases

| Case | Lab File | Difficulty | Focus | Status |
|------|----------|-----------|-------|--------|
| C001 | [C001_VLAN_Access_Port_Mismatch.md](labs/C001_VLAN_Access_Port_Mismatch.md) | Easy | VLAN | ✅ Detailed |
| C002 | Referenced in labs.csv | Easy | VLAN | 📋 Available |
| C003 | [C003_Native_VLAN_Mismatch.md](labs/C003_Native_VLAN_Mismatch.md) | Medium | VLAN | ✅ Detailed |
| ... | ... | ... | ... | ... |
| C009 | [C009_DHCP_Pool_Exhausted.md](labs/C009_DHCP_Pool_Exhausted.md) | Medium | DHCP | ✅ Detailed |
| ... | ... | ... | ... | ... |
| C021 | [C021_ACL_Blocks_Traffic.md](labs/C021_ACL_Blocks_Traffic.md) | Medium | ACL | ✅ Detailed |
| ... | ... | ... | ... | ... |
| C029 | [C029_Guest_Isolation_Breach.md](labs/C029_Guest_Isolation_Breach.md) | Hard | Security | ✅ Detailed |
| C030 | Referenced in labs.csv | Hard | Wireless | 📋 Available |

## Next Steps

1. **Pick an easy lab** and set it up in Packet Tracer
2. **Follow the reproduction steps** to cause the symptom
3. **Run the diagnostic commands** and compare to expected output
4. **Before looking at the fix**, try to identify root cause yourself
5. **Apply the fix** and verify it works
6. **Document your learning**

## Resources

- [Cisco Packet Tracer](https://www.netacad.com/courses/packet-tracer) — Download and tutorials
- [Cisco Command Reference](https://www.cisco.com/c/en/us/support/ios-nx-os-software/ios-software/products-command-reference.html) — Official docs
- [data/cases.csv](../data/cases.csv) — Complete case dataset (30 cases)
- [README.md](../README.md) — Project overview

## Lab Status

**Phase 2 Completion:**
- ✅ 5 detailed representative labs (C001, C003, C009, C021, C029)
- ✅ Lab metadata CSV (labs.csv) for all 30 cases
- ✅ Complete documentation for easy reproduction
- 📋 25 remaining labs can be developed in parallel or as needed

**Ready for:**
- Phase 3: Python rule checker (uses show outputs from labs)
- Phase 4: RAG knowledge base (can reference lab scenarios)
- Phase 5: LLM diagnosis (will reason over evidence from labs)

---

**Created**: Phase 2 — Packet Tracer Lab Documentation  
**Total Labs Mapped**: 30  
**Detailed Labs**: 5 (C001, C003, C009, C021, C029)  
**Coverage**: Easy (2), Medium (2), Hard (1)  
**Status**: Ready for troubleshooting scenarios
