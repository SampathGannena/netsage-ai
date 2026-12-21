# Lab C009 — DHCP Pool Exhausted

## Case Reference
- **Case ID**: C009
- **Concept**: DHCP
- **Severity**: Critical
- **OSI Layer**: Layer 3
- **Difficulty**: Medium
- **Setup Time**: 10 minutes

## Symptom
All hosts on subnet obtain 169.254.x.x address (APIPA - Automatic Private IP Addressing)

## Topology Diagram

```
┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│   Host PC1   │  │   Host PC2   │  │   Host PC3   │  │   Host PC4   │
│  DHCP Client │  │  DHCP Client │  │  DHCP Client │  │  DHCP Client │
│ 169.254.x.x  │  │ 169.254.x.x  │  │ 192.168.1.20 │  │ 169.254.x.x  │
└──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘
       │                 │                 │                 │
     Gi0/1             Gi0/2             Gi0/3             Gi0/4
       │                 │                 │                 │
       └─────────────────┼─────────────────┼─────────────────┘
                         │
                  ┌──────┴──────┐
                  │   Switch   │
                  │    SW1     │
                  └──────┬──────┘
                       Gi0/5
                         │
                  ┌──────┴──────────┐
                  │    Router      │
                  │      R1        │
                  └────────────────┘
        Interface Gi0/0: 192.168.1.1
        DHCP Server: Enabled
        Pool: 192.168.1.1 - 192.168.1.254
        Current Pool Size: 254 addresses
        Assigned: 254 leases (ALL EXHAUSTED)
```

## Network Configuration

### Router R1 (DHCP Server)

```
DHCP Configuration (BROKEN):

ip dhcp pool LAN_Pool
 network 192.168.1.0 255.255.255.0
 default-router 192.168.1.1
 dns-server 8.8.8.8 8.8.4.4
 lease 0 12 0
! Lease time: 12 hours

ip dhcp excluded-address 192.168.1.1 192.168.1.10
! Excluded: .1 - .10 (router + management)

Pool Statistics:
  Network: 192.168.1.0/24
  Total Addresses: 254
  Excluded: 10 (.1 to .10)
  Available: 244
  Assigned: 244
  Status: POOL EXHAUSTED ❌

DHCP Bindings (Status):
  192.168.1.20 → Client A    (expired? no, still active)
  192.168.1.21 → Client B    (still active)
  192.168.1.22 → Client C    (still active)
  ...
  192.168.1.253 → Client 234 (still active)
  [All addresses assigned]
```

### Switch SW1

```
Interface Configuration:
  All access ports: VLAN 1
  Status: connected

No special configuration needed (passes DHCP through).
```

### Host Configuration

```
PC1, PC2, PC3, PC4:
  IP Configuration: DHCP
  
Expected:
  PC1-3: 192.168.1.x from DHCP pool
  
Actual:
  PC1: 169.254.120.45 (APIPA - DHCP timeout)
  PC2: 169.254.110.33 (APIPA - DHCP timeout)
  PC3: 192.168.1.20   (got address before pool exhausted)
  PC4: 169.254.80.22  (APIPA - no addresses left)
```

## Why This Happens

1. **Network has 254 usable addresses** (192.168.1.1-254)
2. **Addresses 1-10 excluded** (router + reserved)
3. **244 addresses available** for clients
4. **254 clients request DHCP** (unrealistic but possible in a lab)
5. **Pool runs out** after 244 are assigned
6. **New clients receive APIPA** (169.254.x.x) instead of valid address
7. **Network becomes partitioned**:
   - 244 clients with 192.168.1.x (can communicate)
   - 10 clients with 169.254.x.x (isolated, cannot reach others)

## Reproducing the Symptom

### Step 1: Configure DHCP Server

```cisco
Router> configure terminal
Router(config)# ip dhcp pool LAN_Pool
Router(config-dhcp)# network 192.168.1.0 255.255.255.0
Router(config-dhcp)# default-router 192.168.1.1
Router(config-dhcp)# dns-server 8.8.8.8 8.8.4.4
Router(config-dhcp)# lease 0 12 0
Router(config-dhcp)# exit
Router(config)# ip dhcp excluded-address 192.168.1.1 192.168.1.10
Router(config)# exit
```

### Step 2: Create Many DHCP Requests

In Packet Tracer:
```
1. Set PC1, PC2, ... PC30 to DHCP
2. Fast-forward time or enable simulation
3. Each PC sends DHCP DISCOVER
4. Router assigns from pool
5. After 244 assignments, pool exhausted
6. PC31 onwards receive APIPA
```

### Step 3: Observe APIPA Assignment

```
PC31> ipconfig
  Adapter: Ethernet
  IP Address: 169.254.x.x (APIPA)
  Subnet Mask: 255.255.0.0
  Default Gateway: (none)
  → PC31 is isolated from 192.168.1.x network
```

## Diagnostic Commands

### Command: show ip dhcp pool

```
Pool name : LAN_Pool
 Utilization mark (high/low) : 100 / 0
 Subnet size (first subnet) : 0
 Total addresses : 254
 Leased addresses : 254
 Pending event : none
 1 subnet is currently being used by the pool
 Subnet size (default) : 0 Total addresses : 254
 First address : 192.168.1.1
 Block size : 254
```

**Evidence**: Total addresses = 254, Leased addresses = 254. POOL EXHAUSTED.

### Command: show ip dhcp binding

```
Bindings from all pools not associated with VRF:
IP address          Client-ID/              Lease expiration        Type       State
                    Hardware address/
                    User name
192.168.1.11        00:12:74:12:34:56        Jun 01 2024 12:00 PM    Automatic  Active
192.168.1.12        00:12:74:12:34:57        Jun 01 2024 01:30 PM    Automatic  Active
192.168.1.13        00:12:74:12:34:58        Jun 01 2024 02:15 PM    Automatic  Active
...
[244 entries total]
...
192.168.1.254       00:12:74:78:9a:bc        Jun 01 2024 11:45 AM    Automatic  Active
```

**Evidence**: All 244 available addresses are in "Active" state (leased).

### Command: show ip dhcp statistics

```
Memory statistics [Successes/Drops/Unknowns]:
  Finds : 245/1/0
  Adds : 244/0/0
  Deletes : 0/0/0
  Updates : 0/0/0
  Expirations : 0/0/0
  Truncated : 0/0/0
  Release : 0/0/0
  Bad packets : 0/0/0
  Renew : 125/0/0

Message received:
  BOOTREQUEST : 245
  DHCPDISCOVER : 245
  DHCPREQUEST : 125
  DHCPDECLINE : 1
  DHCPRELEASE : 0
  DHCPINFORM : 0

Errors:
  Error : 1 (No pool found)
  Error : 0 (Duplicate binding)

Secure DHCP:
  Insertions : 0
  Deletions : 0
  Updates : 0

DHCP Server Uptime : 1 day 3 hours
Last Clear : Jun 01 2024 01:00 AM
```

**Evidence**: "Finds : 245/1/0" shows 245 DHCP DISCOVER requests, but only 244 could be served. 1 request failed (no pool found/exhausted).

## Root Cause

**DHCP pool exhausted; all 244 available addresses (after exclusions) are currently leased.**

New clients cannot obtain an address and fall back to APIPA (169.254.x.x), which isolates them from the 192.168.1.0/24 network.

## Fix Options

### Option 1: Increase Pool Size (Expand Network)

**Current**: 192.168.1.0/24 (254 total, 244 available)
**Solution**: Use larger subnet like /23 (512 addresses)

```cisco
Router> configure terminal
Router(config)# no ip dhcp pool LAN_Pool
Router(config)# ip dhcp pool LAN_Pool
Router(config-dhcp)# network 192.168.0.0 255.255.254.0
Router(config-dhcp)# default-router 192.168.0.1
Router(config-dhcp)# dns-server 8.8.8.8 8.8.4.4
Router(config-dhcp)# lease 0 12 0
Router(config-dhcp)# exit
Router(config)# no ip dhcp excluded-address 192.168.1.1 192.168.1.10
Router(config)# ip dhcp excluded-address 192.168.0.1 192.168.0.10
Router(config)# exit
```

### Option 2: Reduce Lease Time (Force Renewal)

**Current**: 12 hours
**Solution**: Reduce to 2 hours so addresses are released sooner

```cisco
Router> configure terminal
Router(config)# ip dhcp pool LAN_Pool
Router(config-dhcp)# lease 0 2 0
Router(config-dhcp)# exit
Router(config)# exit
```

### Option 3: Add Secondary DHCP Pool

```cisco
Router> configure terminal
Router(config)# ip dhcp pool LAN_Pool_2
Router(config-dhcp)# network 192.168.2.0 255.255.255.0
Router(config-dhcp)# default-router 192.168.2.1
Router(config-dhcp)# exit
```

## Verification

### After Fix (Option 1): New Clients Get Addresses

```
PC31> ipconfig /renew
  Requesting DHCP...
  
PC31> ipconfig
  Adapter: Ethernet
  IP Address: 192.168.0.100 (from expanded pool)
  Subnet Mask: 255.255.254.0
  Default Gateway: 192.168.0.1
  → SUCCESS: PC31 now has valid address
```

### After Fix: show ip dhcp pool

```
Pool name : LAN_Pool
 Total addresses : 510
 Leased addresses : 250
 Pending event : none
```

**Verification**: Pool size increased; still have available addresses.

### After Fix: Connectivity Test

```
PC31> ping 192.168.0.100 (another new client)
  Reply from 192.168.0.100: bytes=32 time<1ms TTL=64
  → SUCCESS: New clients can communicate
```

## Lab Completion Checklist

- [ ] Router configured as DHCP server
- [ ] DHCP pool: 192.168.1.0/24
- [ ] Exclude: .1 to .10
- [ ] Create 250+ DHCP clients or simulate pool exhaustion
- [ ] Verify some clients get APIPA
- [ ] Run show ip dhcp pool
- [ ] Show evidence that "Leased addresses = 254"
- [ ] Run show ip dhcp binding (show 244 active)
- [ ] Run show ip dhcp statistics (show 1 failed request)
- [ ] Document diagnosis
- [ ] Change network to /23 or reduce lease time
- [ ] Verify new clients get valid addresses
- [ ] Confirm show ip dhcp pool now shows available addresses

## Time to Setup
10 minutes (router + DHCP + multiple clients)

## Difficulty
Medium — requires understanding DHCP pool management and APIPA fallback

## Key Learning
DHCP pools have finite size. When exhausted, clients get APIPA (169.254.x.x) and lose network connectivity. Solutions: larger pool, shorter lease times, or secondary pools.
