# Lab C001 — VLAN Access Port Mismatch

## Case Reference
- **Case ID**: C001
- **Concept**: VLAN
- **Severity**: Medium
- **OSI Layer**: Layer 2
- **Difficulty**: Easy
- **Setup Time**: 5 minutes

## Symptom
Host in VLAN 10 cannot reach VLAN 20 resources

## Topology Diagram

```
┌──────────────┐      ┌──────────────┐      ┌──────────────┐
│   Host PC1   │      │   Host PC2   │      │   Host PC3   │
│  192.168.10.5│      │192.168.20.100│      │192.168.10.10 │
└──────┬───────┘      └──────┬───────┘      └──────┬───────┘
       │                     │                     │
     Gi0/1                 Gi0/2                 Gi0/3
       │                     │                     │
    [VLAN10]              [VLAN20]              [VLAN10]
       │                     │                     │
       └─────────────────────┼─────────────────────┘
                             │
                       ┌─────┴─────┐
                       │  Switch   │
                       │   SW1     │
                       └───────────┘
                           Gi0/5
                             │
                          [TRUNK]
                             │
```

## Network Configuration

### Switch SW1

```
Device: Cisco Catalyst 2960 or equivalent
Ports: 24 Gigabit Ethernet

Interface Configuration:

Gi0/1 (PC1):
  - Current: No VLAN assigned (default VLAN 1)
  - Should be: VLAN 10
  - Mode: Access
  - Status: connected

Gi0/2 (PC2):
  - Current: VLAN 20
  - Mode: Access
  - Status: connected

Gi0/3 (PC3):
  - Current: VLAN 10
  - Mode: Access
  - Status: connected

Gi0/5 (Trunk to Router):
  - Mode: Trunk
  - Allowed VLANs: 10,20
  - Native VLAN: 1
  - Status: connected

VLAN Configuration:

VLAN 10:
  - Name: Data
  - Ports: Gi0/3 (correct), Gi0/1 (WRONG - missing)
  - Status: Active

VLAN 20:
  - Name: Servers
  - Ports: Gi0/2
  - Status: Active

VLAN 1:
  - Default VLAN
  - Gi0/1 is here (WRONG)
```

## Cisco Configuration (Running-config excerpt)

```cisco
! Current (BROKEN) Configuration

interface FastEthernet0/1
 switchport access vlan 1
 switchport mode access
 spanning-tree portfast
!
interface FastEthernet0/2
 switchport access vlan 20
 switchport mode access
 spanning-tree portfast
!
interface FastEthernet0/3
 switchport access vlan 10
 switchport mode access
 spanning-tree portfast
!
interface GigabitEthernet0/5
 switchport trunk encapsulation dot1q
 switchport trunk allowed vlan 10,20
 switchport mode trunk
!
vlan 10
 name Data
!
vlan 20
 name Servers
!
```

## Reproducing the Symptom

### Step 1: Connect Hosts
```
PC1 (192.168.10.5)     → Gi0/1 (currently VLAN 1, not VLAN 10)
PC2 (192.168.20.100)   → Gi0/2 (VLAN 20)
PC3 (192.168.10.10)    → Gi0/3 (VLAN 10)
```

### Step 2: Test Connectivity

On PC1:
```
ping 192.168.10.10
  → SUCCESS (same broadcast domain as PC3? NO - PC1 in VLAN 1)
  → Actually: TIMEOUT (PC1 cannot reach PC3)

ping 192.168.20.100
  → TIMEOUT (different VLAN, no inter-VLAN routing)
```

On PC3:
```
ping 192.168.10.5
  → TIMEOUT (PC1 is in VLAN 1, PC3 in VLAN 10 - no routing)
```

## Diagnostic Commands (show outputs)

### Command: show vlan brief

```
VLAN Name                             Status    Ports
---- -------------------------------- --------- ----
1    default                          active    Gi0/1
10   Data                             active    Gi0/3
20   Servers                          active    Gi0/2
1002 fddi-default                     suspended
1003 token-ring-default               suspended
1004 fddinet-default                  suspended
1005 trnet-default                    suspended
```

**Evidence**: VLAN 10 exists but Gi0/1 is not listed under it. Gi0/1 is in VLAN 1.

### Command: show interfaces fastethernet0/1 switchport

```
Name                      : Fa0/1
Switchport                : Enabled
Administrative Mode       : static access
Operational Mode          : static access
Administrative Trunking Encapsulation : negotiate
Operational Trunking Encapsulation : native
Negotiation of Trunking   : Off
Access Mode VLAN          : 1
Trunking Native Mode VLAN : 1,1002-1005
```

**Evidence**: Port Gi0/1 is in VLAN 1 (access vlan 1), not VLAN 10.

### Command: show interfaces switchport

```
Interface Name : Fa0/1
Switchport     : Enabled
Admin mode     : static access
Oper mode      : static access
Access VLAN    : 1
Trunking Encapsulation : native
Allowed VLANs  : ALL
Native VLAN    : 1,1002-1005

Interface Name : Fa0/2
Switchport     : Enabled
Admin mode     : static access
Oper mode      : static access
Access VLAN    : 20
...

Interface Name : Fa0/3
Switchport     : Enabled
Admin mode     : static access
Oper mode      : static access
Access VLAN    : 10
...
```

**Evidence**: Gi0/1 access VLAN is 1, not 10.

## Root Cause

**Access port Gi0/1 is not assigned to VLAN 10.**

The port is still in the default VLAN 1. Despite Gi0/1 being connected, it cannot communicate with other VLAN 10 hosts (Gi0/3) because they are in different broadcast domains.

## Fix Steps

### Option 1: Move Gi0/1 to VLAN 10

```cisco
switch# configure terminal
switch(config)# interface fastethernet0/1
switch(config-if)# switchport mode access
switch(config-if)# switchport access vlan 10
switch(config-if)# exit
switch(config)# exit
switch# copy running-config startup-config
```

### Option 2: Create VLAN 10 on Port (if VLAN doesn't exist)

```cisco
switch# vlan 10
switch(config-vlan)# name Data
switch(config-vlan)# exit
switch# interface fastethernet0/1
switch(config-if)# switchport mode access
switch(config-if)# switchport access vlan 10
switch(config-if)# exit
```

## Verification

### After Fix: Ping Test

```
PC1> ping 192.168.10.10
  Request from 192.168.10.5
  Reply from 192.168.10.10 (PC3): bytes=32 time<1ms TTL=64
  Reply from 192.168.10.10 (PC3): bytes=32 time<1ms TTL=64
  → SUCCESS: PC1 can reach PC3
```

### After Fix: show vlan brief

```
VLAN Name                             Status    Ports
---- -------------------------------- --------- ----
1    default                          active
10   Data                             active    Gi0/1, Gi0/3
20   Servers                          active    Gi0/2
...
```

**Verification**: Gi0/1 now listed under VLAN 10.

### After Fix: show interfaces fastethernet0/1 switchport

```
Access Mode VLAN          : 10
```

**Verification**: Access VLAN is now 10.

## Lab Completion Checklist

- [ ] Switch SW1 created with 3 VLANs (1, 10, 20)
- [ ] Gi0/1 initially in VLAN 1 (broken state)
- [ ] Gi0/2 in VLAN 20
- [ ] Gi0/3 in VLAN 10
- [ ] Hosts configured with appropriate IPs (10.x and 20.x)
- [ ] PC1 cannot ping PC3 initially
- [ ] Run show vlan brief and verify evidence matches
- [ ] Apply fix: move Gi0/1 to VLAN 10
- [ ] Verify PC1 can now ping PC3
- [ ] Document before/after show outputs

## Time to Setup
5 minutes (switch + 3 hosts)

## Difficulty
Easy — straightforward VLAN assignment issue

## Key Learning
VLAN membership requires explicit port assignment. Default VLAN 1 is used for unassigned ports.
