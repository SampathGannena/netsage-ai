# NetSage AI — Data Schema & Case Dataset

## cases.csv Schema

The foundational troubleshooting case dataset.

### Columns

| Column | Type | Description | Example |
|--------|------|-------------|---------|
| `case_id` | string | Unique case identifier | `C001` |
| `symptom` | string | User-facing problem description | "Host in VLAN 10 cannot reach VLAN 20 resources" |
| `topology_note` | string | Network topology context | "Switch SW1 VLAN 10 -> Router R1 -> Switch SW1 VLAN 20" |
| `show_outputs` | string | Cisco command evidence (multi-line) | "show vlan brief: VLAN 10 exists, VLAN 20 missing..." |
| `expected_fault` | string | Ground truth root cause | "Access port not assigned to VLAN 20" |
| `osi_layer` | string | OSI layer where fault occurs | "Layer 2", "Layer 3", "Layer 4" |
| `concept` | string | Networking concept category | VLAN, Gateway, DHCP, DNS, Routing, ACL, NAT, Wireless |
| `severity` | string | Impact severity | Low, Medium, High, Critical |
| `expected_next_command` | string | Recommended diagnostic command | "show interfaces Gi0/2 switchport; show vlan id 20" |
| `expected_fix` | string | Human-approved remediation | "Assign Gi0/2 to VLAN 20 or create VLAN 20 on the switch" |
| `config_snippet` | string (optional) | Observed configuration excerpt used as retrieval evidence | Cisco interface configuration |

---

## Case Distribution (30 total)

### VLAN (4 cases)
- **C001**: Access VLAN mismatch — port not assigned to target VLAN
- **C002**: Trunk allowed VLAN missing — VLAN not in trunk allowed list
- **C003**: Native VLAN mismatch — different native VLAN on switch vs router
- **C004**: Missing active ports — VLAN exists but no physical ports assigned

### Gateway (4 cases)
- **C005**: Router interface administratively down
- **C006**: Default gateway IP does not match router interface IP
- **C007**: Physical link errors; interface degraded (CRC, collisions)
- **C008**: Multiple gateway IPs; host configured with wrong one

### DHCP (4 cases)
- **C009**: DHCP pool exhausted; all addresses leased
- **C010**: DHCP relay not configured for remote VLAN
- **C011**: Address range incorrectly excluded from pool
- **C012**: DHCP pool network does not match subnet planning

### DNS (3 cases)
- **C013**: DNS server IP unreachable; firewall blocks DNS queries
- **C014**: DNS server option missing from DHCP configuration
- **C015**: External DNS IP incorrect; internal DNS works

### Routing (5 cases)
- **C016**: Missing default route (0.0.0.0/0)
- **C017**: Missing inter-VLAN route; traffic cannot cross VLANs
- **C018**: Suboptimal path selected; wrong metric configured
- **C019**: Distance-vector (RIP) preferred over superior path (OSPF)
- **C020**: Static route next-hop unreachable; invalid gateway

### ACL (4 cases)
- **C021**: ACL blocks required traffic (SMTP port 25)
- **C022**: ACL applied in wrong direction (outbound instead of inbound)
- **C023**: Implicit deny at end of ACL blocks traffic
- **C024**: Wildcard mask misconfigured; only partial subnet permitted

### NAT (3 cases)
- **C025**: NAT inside/outside interfaces not configured
- **C026**: Inside/outside interfaces reversed; traffic not translated
- **C027**: Duplicate outside address in static NAT mapping

### Wireless (3 cases)
- **C028**: SSID broadcast disabled; clients cannot see network
- **C029**: Guest VLAN not isolated; guests can access internal servers (security)
- **C030**: Wireless VLAN not routed to resource VLAN; inter-VLAN routing missing

---

## Case Design Principles

Each case is designed to:

1. **Be realistic** — simulate actual Cisco Packet Tracer/lab scenarios
2. **Vary in difficulty** — from obvious (easy) to subtle (hard) root causes
3. **Include realistic evidence** — actual Cisco `show` command output formats
4. **Support RAG retrieval** — similar cases have retrievable patterns
5. **Have clear OSI layer** — diagnoses map to appropriate network layer
6. **Span severity range** — Low to Critical impact levels
7. **Be independent** — each case stands alone; no interdependencies

---

## Show Command Output Format

All `show_outputs` follow realistic Cisco syntax and include:

- `show vlan brief` — VLAN membership
- `show interfaces` — interface status, physical errors
- `show ip route` — routing table entries
- `show access-list` — ACL rules
- `show ip dhcp pool` — DHCP configuration
- `show ip nat translations` — NAT mappings
- `show wireless` — wireless configuration
- Other relevant commands

This enables the rule checker to parse realistic evidence and the LLM to reason over actual CLI-style output.

The loader associates `data/knowledge/C###_*.pkt` files with matching case
IDs. These Packet Tracer files are surfaced as lab references but are not parsed
or embedded; Markdown under `packet_tracer/labs/` is the searchable textual
source for detailed lab steps and configurations.

---

## Usage

```python
import pandas as pd

# Load case dataset
cases_df = pd.read_csv('data/cases.csv')

# Example: filter routing cases
routing_cases = cases_df[cases_df['concept'] == 'Routing']

# Example: find high-severity cases
critical_cases = cases_df[cases_df['severity'] == 'Critical']

# Example: access a single case
case = cases_df[cases_df['case_id'] == 'C001']
symptom = case['symptom'].iloc[0]
evidence = case['show_outputs'].iloc[0]
expected_fault = case['expected_fault'].iloc[0]
```

---

## Next Steps

- **Phase 2**: Build Packet Tracer labs for each case
- **Phase 3**: Implement Python rule checker (6 deterministic checks)
- **Phase 4**: Create RAG knowledge base and ingest cases.csv
- **Phase 5**: Implement LLM diagnosis service with JSON output
- **Phase 6**: Implement evidence reconciliation (AI vs rules)
- **Phase 7**: Implement human review interface
- **Phase 8**: Run evaluation on all 30 cases
- **Phase 9**: Build Streamlit dashboard
- **Phase 10**: Prepare demo and submission
