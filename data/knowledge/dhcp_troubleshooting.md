# DHCP Troubleshooting Guide

## DHCP Fundamentals

### DHCP Process (DORA)
```
1. Discover → Client broadcasts DHCP Discovery packet
2. Offer    → Server responds with IP offer
3. Request  → Client requests offered IP
4. Ack      → Server confirms lease granted
```

### Key Components
- **DHCP Server**: Allocates IP addresses from pool
- **DHCP Pool**: Range of addresses available (e.g., 10.0.0.1 - 10.0.0.254)
- **DHCP Relay**: Forwards DHCP between VLANs
- **Lease Time**: How long address is valid (typically 1-7 days)
- **Excluded Addresses**: Addresses NOT given to clients

---

## Common DHCP Issues

### Issue 1: DHCP Pool Exhausted

**Symptom:**
```
Hosts get 169.254.x.x (APIPA) instead of real IP
Some hosts can get IPs, others cannot
show ip dhcp binding shows many leases
```

**Root Cause:** All addresses in pool are leased, no free addresses

**Validation:**
```
Router# show ip dhcp binding
IP address       Hardware address        Type    Lease expiration
10.0.0.11        0000.1111.2222         Dynamic Infinite
10.0.0.12        0000.1111.2223         Dynamic Infinite
... (254 entries, all allocated)

Router# show ip dhcp pool
Pool name  POOL1
Utilization mark (high/low)    100 % / 25 %
Subnet size (first/next)       256 / 0
Total addresses                254
Leased addresses               254
Pending event                  none
1 subnet is currently overflow state
```

**Fix - Option A: Increase pool size**
```
Router# config terminal
Router(config)# ip dhcp pool POOL1
Router(dhcp-config)# network 10.0.0.0 255.255.254.0  (expanded from /24 to /23)
Router(dhcp-config)# default-router 10.0.0.1
Router(dhcp-config)# exit
Router(config)# exit
Router# configure terminal
Router(config)# interface <client-facing-interface>
Router(config-if)# ip address 10.0.0.1 255.255.254.0
Router(config-if)# end

Router# write memory
```

The DHCP pool mask and the gateway interface mask must both be `/23`.

**Fix - Option B: Reduce lease time**
```
Router# config terminal
Router(config)# ip dhcp pool POOL1
Router(dhcp-config)# lease 2              (2 days instead of 7)
Router(dhcp-config)# exit

Router# write memory
```

A shorter configured lease does not make existing infinite bindings expire.
Before clearing a binding, confirm the client is no longer present, inspect the
specific binding, and clear only that client's address:

```
Router# show ip dhcp binding 10.0.0.12
Router# clear ip dhcp binding 10.0.0.12
```

**Verification:**
```
show ip dhcp pool
→ Utilization should show < 100%

Clients:
ipconfig /renew    → Should get IP now
```

---

### Issue 2: DHCP Relay Missing (Multi-VLAN)

**Symptom:**
```
VLAN 10 hosts get IP from DHCP server
VLAN 100 hosts get 169.254.x.x (APIPA)
DHCP server on VLAN 10, but VLAN 100 needs IPs too
```

**Root Cause:** VLAN 100 interface doesn't have helper-address pointing to DHCP server

**Validation:**
```
Router# show running-config interface <client-facing-interface>
! Look for the ip helper-address line on the relay interface.

Router# show ip interface <client-facing-interface>
! Inspect the IP parameters and helper address for this interface.
```

**Fix:**
```
Router# config terminal
Router(config)# interface VLAN100
Router(config-if)# ip helper-address 10.0.0.50    (DHCP server IP)
Router(config-if)# exit

Router# write memory
```

**Verification:**
```
Router# show running-config interface <client-facing-interface>
 ip helper-address 10.0.0.50

Router# show ip interface <client-facing-interface>
! Verify the configured helper address on the relay interface.

# On the client:
ipconfig /renew
→ Should now get 10.0.0.x address
```

`show ip dhcp server statistics` reports counters on the DHCP server; it does
not report relay-interface counters.

---

### Issue 3: Excluded Address Range Wrong

**Symptom:**
```
Addresses 10.0.0.101-110 cannot be leased to clients
Only .1-.100 and .111-.254 work
Specific range is reserved but shouldn't be
```

**Root Cause:** Address range incorrectly excluded from DHCP pool

**Validation:**
```
Router# show ip dhcp pool POOL1
Pool POOL1
 Subnet size (first/next)       256 / 0
 Total addresses                254
 Leased addresses               242
 Pending event                 none
 
 Excluded addresses:
 10.0.0.101 - 10.0.0.110        ← Wrong! These should be available

Router# show running-config | include ip dhcp excluded-address
ip dhcp excluded-address 10.0.0.101 10.0.0.110
```

**Fix:**
```
Router# config terminal
Router(config)# ip dhcp pool POOL1
Router(dhcp-config)# no excluded-address 10.0.0.101 10.0.0.110
Router(dhcp-config)# exit

Router# write memory
```

**Verification:**
```
show ip dhcp pool
→ 10.0.0.101-110 no longer in excluded list

Clients requesting IPs in that range should succeed
```

---

### Issue 4: DNS Not in DHCP Options

**Symptom:**
```
Hosts get IP address but cannot resolve DNS names
ipconfig /all shows "DNS Servers: None"
nslookup fails, but ping IP works
```

**Root Cause:** DHCP pool not configured with DNS server option

**Validation:**
```
Router# show ip dhcp pool POOL1
Pool POOL1
 Subnet size (first/next)       256 / 0
 Total addresses                254
 Leased addresses               242
 
 Domain name: ...
 Default Router: 10.0.0.1      ✓
 DNS Server: none              ← Missing!
 NetBIOS Name Server: none

Windows Client:
C:\> ipconfig /all
...
DNS Servers . . . . . . . . . . . : (empty)
```

**Fix:**
```
Router# config terminal
Router(config)# ip dhcp pool POOL1
Router(dhcp-config)# dns-server 8.8.8.8 8.8.4.4
Router(dhcp-config)# exit

Router# write memory
```

**Verification:**
```
show ip dhcp pool POOL1
DNS Server: 8.8.8.8
            8.8.4.4

Windows Client:
C:\> ipconfig /renew
C:\> ipconfig /all
...
DNS Servers . . . . . . . . . . . : 8.8.8.8
                                    8.8.4.4
```

---

## DHCP Pool Configuration Reference

```
Router(config)# ip dhcp pool POOL1
Router(dhcp-config)# network 10.0.0.0 255.255.255.0
Router(dhcp-config)# default-router 10.0.0.1
Router(dhcp-config)# dns-server 8.8.8.8 8.8.4.4
Router(dhcp-config)# lease 3                    (days)
Router(dhcp-config)# domain-name example.com
Router(dhcp-config)# netbios-name-server 10.0.0.5
Router(dhcp-config)# exit

Router(config)# ip dhcp excluded-address 10.0.0.1 10.0.0.10
Router(config)# ip dhcp excluded-address 10.0.0.254
```

---

## DHCP Troubleshooting Flowchart

```
Hosts not getting DHCP addresses
    ↓
[Check if DHCP pool configured]
    show ip dhcp pool
    ├─ No pools configured → Create pool with: ip dhcp pool POOL1
    └─ Pool exists → Continue
    ↓
[Check pool has free addresses]
    show ip dhcp pool
    Utilization ┤
    ├─ 100% → Pool exhausted → Expand or reduce lease time
    └─ < 100% → Continue
    ↓
[Same VLAN?]
    ├─ Yes → Continue to "Same VLAN check"
    └─ No → Continue to "Multi-VLAN check"
    ↓
[Same VLAN check]
    On the DHCP server: show ip dhcp server statistics
    Packets processed
    ├─ 0 → No requests reaching server
    │   → Check if switch forwards DHCP broadcasts
    └─ > 0 → Continue
    ↓
[Multi-VLAN check]
    On the relay: show running-config interface <client-facing-interface>
    Also inspect: show ip interface <client-facing-interface>
    ├─ No helper address → Add: ip helper-address <DHCP-IP>
    └─ Helper configured → Verify the server IP is correct
    ↓
[Check DNS configured]
    show ip dhcp pool
    ├─ DNS Server: none → Add: dns-server 8.8.8.8 8.8.4.4
    └─ DNS configured → Should work now ✓
```

---

## Key Commands

```bash
# View DHCP status
show ip dhcp pool                    # All pools
show ip dhcp binding                 # Leased addresses
show ip dhcp server statistics       # Server counters (run on DHCP server)
show running-config | include ip dhcp excluded-address # Excluded ranges

# View configuration
show run | include dhcp              # All DHCP config
show running-config interface <client-facing-interface> # Relay configuration
show ip interface <client-facing-interface>             # Interface IP parameters/helper

# Troubleshoot
debug ip dhcp server packet          # See DHCP packets (caution: verbose)
# Only after confirming the client is gone:
clear ip dhcp binding <IP>           # Clear that client's automatic binding

# Configure pool
Router(config)# ip dhcp pool POOL1
Router(dhcp-config)# network 10.0.0.0 255.255.255.0
Router(dhcp-config)# default-router 10.0.0.1
Router(dhcp-config)# dns-server 8.8.8.8
Router(dhcp-config)# lease 7
```

---

**Last Updated:** 2026-09-02
