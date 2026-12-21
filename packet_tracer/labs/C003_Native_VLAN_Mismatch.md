# Lab C003 — Native VLAN Mismatch

## Case Reference
- **Case ID**: C003
- **Concept**: VLAN
- **Severity**: Critical
- **OSI Layer**: Layer 2
- **Difficulty**: Medium
- **Setup Time**: 10 minutes

## Symptom
PC connects to switch but gets no IP; other VLANs work

## Topology Diagram

```
┌──────────────┐      ┌──────────────┐
│   Host PC1   │      │   Host PC2   │
│  VLAN 50     │      │  VLAN 10     │
│   No IP      │      │  Has IP      │
└──────┬───────┘      └──────┬───────┘
       │                     │
     Gi0/1                 Gi0/2
       │                     │
    [VLAN50]              [VLAN10]
       │                     │
       └─────────────┬───────┘
                     │
              ┌──────┴──────┐
              │   Switch   │
              │    SW1     │
              └──────┬──────┘
                   Gi0/5
                     │
                 [TRUNK]
            Native: VLAN 1 (wrong!)
                     │
              ┌──────┴──────┐
              │   Router   │
              │     R1     │
              └────────────┘
       Interface VLAN 50: IP 192.168.50.1
       (Native VLAN: VLAN 2 - MISMATCH!)
```

## Network Configuration

### Switch SW1

```
Trunk Configuration (Gi0/5):
  Mode: Trunk
  Encapsulation: 802.1q
  Native VLAN: 1 (WRONG for this scenario)
  Allowed VLANs: 10, 50
  Status: connected

Interface Gi0/1 (PC1):
  Mode: Access
  VLAN: 50
  Status: connected

Interface Gi0/2 (PC2):
  Mode: Access
  VLAN: 10
  Status: connected

VLAN Configuration:
  VLAN 10: Active
  VLAN 50: Active
```

### Router R1

```
Interface VLAN 50:
  IP Address: 192.168.50.1 / 255.255.255.0
  Native VLAN: 2 (MISMATCH with switch native VLAN 1!)
  Status: up

Interface VLAN 10:
  IP Address: 192.168.10.1 / 255.255.255.0
  Native VLAN: (not in VLAN 10 config)
  Status: up

Trunk Interface (Gi0/0):
  Mode: Trunk
  Encapsulation: 802.1q
  Native VLAN: 2 (WRONG - should match switch native VLAN 1)
  Allowed VLANs: 10, 50
```

## Cisco Configuration (Running-config excerpt)

```cisco
! Switch SW1

interface GigabitEthernet0/1
 switchport access vlan 50
 switchport mode access
!
interface GigabitEthernet0/2
 switchport access vlan 10
 switchport mode access
!
interface GigabitEthernet0/5
 switchport trunk encapsulation dot1q
 switchport trunk allowed vlan 10,50
 switchport trunk native vlan 1
 switchport mode trunk
!
vlan 10
 name PCs
!
vlan 50
 name Servers
!

! Router R1

interface GigabitEthernet0/0
 no ip address
 switchport trunk encapsulation dot1q
 switchport trunk allowed vlan 10,50
 switchport trunk native vlan 2
 switchport mode trunk
!
interface Vlan50
 ip address 192.168.50.1 255.255.255.0
!
interface Vlan10
 ip address 192.168.10.1 255.255.255.0
!
```

## Why This Fails

**Native VLAN Mismatch Between Switch and Router:**

- **Switch Gi0/5**: Native VLAN = 1
- **Router Gi0/0**: Native VLAN = 2

When untagged frames arrive on the trunk:
- Switch treats them as VLAN 1 traffic
- Router expects VLAN 2 traffic

VLAN 50 traffic gets corrupted or misrouted because:
1. Frames exit switch untagged (from native VLAN 1)
2. Router receives untagged frames and puts them in native VLAN 2
3. VLAN 50 traffic never reaches router VLAN 50 interface
4. DHCP discovery fails because traffic is in wrong VLAN

## Reproducing the Symptom

### Step 1: Set Up Hosts

PC1 (VLAN 50, Gi0/1):
```
  IP Configuration: DHCP
  Expected: 192.168.50.x from router VLAN 50
  Actual: No response; defaults to 169.254.x.x (APIPA)
```

PC2 (VLAN 10, Gi0/2):
```
  IP Configuration: DHCP
  Expected: 192.168.10.x from router VLAN 10
  Actual: SUCCESS - gets IP
  (Why? VLAN 10 frames are tagged and correctly identified)
```

### Step 2: Test Connectivity

```
PC1> ipconfig
  Adapter: Ethernet
  Auto-IP Address: 169.254.120.50
  Subnet Mask: 255.255.0.0
  Default Gateway: (none)
  → FAILURE: No DHCP response

PC2> ipconfig
  Adapter: Ethernet
  IP Address: 192.168.10.100
  Subnet Mask: 255.255.255.0
  Default Gateway: 192.168.10.1
  → SUCCESS: Got DHCP lease
```

## Diagnostic Commands

### Command: show interfaces trunk

**On Switch:**
```
Port        Mode       Encapsulation  Status        Native vlan
Gi0/5       on         802.1q         trunking      1

Port        Vlans allowed on trunk
Gi0/5       10,50

Port        Vlans allowed and active in management domain
Gi0/5       10,50

Port        Vlans in spanning tree forwarding state and not pruned
Gi0/5       10,50
```

**Evidence**: Native VLAN on switch is 1.

### Command: show interfaces switchport trunk

**On Router:**
```
Port      Encapsulation Status       Native vlan
Gi0/0     802.1q       trunking      2

Port        Vlans allowed on trunk
Gi0/0       10,50
```

**Evidence**: Native VLAN on router is 2 (MISMATCH!).

### Command: show spanning-tree vlan 50

```
VLAN 50 is executing the ieee compatible Spanning Tree protocol
  Bridge Identifier has priority 32768
  Root this switch for this spanning-tree instance
  Spanning tree enabled protocol ieee

 Vlan Instance    : 50
 PortFast VLAN    : disabled
 Bpdu Guard VLAN  : default
 Bridge Assurance : default
 Bridge STP       : enabled

Interface           Role Sts Cost      Prio.Nbr Type
------------------- ---- --- --------- -------- ----
Gi0/1               Desg FWD 19        128.1
Gi0/5               Root FWD 19        128.5
```

**Evidence**: VLAN 50 is not properly configured on router; spanning-tree sees port but no proper VLAN membership.

## Root Cause

**Native VLAN mismatch between switch and router.**

When frames cross a trunk without a VLAN tag (because they're in the native VLAN), they're interpreted by the receiving device as being in *its* native VLAN. Since switch and router have different native VLANs:
- Switch sends untagged VLAN 1 frames → Router interprets as VLAN 2
- VLAN 50 traffic is lost in translation

Result: DHCP requests from VLAN 50 never reach the DHCP server on the router.

## Fix Steps

### Solution: Ensure Native VLAN Matches on Both Sides

**Option 1: Change Router to Native VLAN 1** (simpler)

```cisco
Router> enable
Router# configure terminal
Router(config)# interface GigabitEthernet0/0
Router(config-if)# switchport trunk native vlan 1
Router(config-if)# exit
Router(config)# exit
Router# copy running-config startup-config
```

**Option 2: Change Switch to Native VLAN 2** (if router can't be changed)

```cisco
Switch> enable
Switch# configure terminal
Switch(config)# interface GigabitEthernet0/5
Switch(config-if)# switchport trunk native vlan 2
Switch(config-if)# exit
Switch(config)# exit
Switch# copy running-config startup-config
```

## Verification

### After Fix: PC1 DHCP

```
PC1> ipconfig /renew
  Requesting DHCP...
  
PC1> ipconfig
  Adapter: Ethernet
  IP Address: 192.168.50.150
  Subnet Mask: 255.255.255.0
  Default Gateway: 192.168.50.1
  → SUCCESS: PC1 got DHCP lease from VLAN 50 router interface
```

### After Fix: show interfaces trunk

**On Both Switch and Router:**
```
Port        Mode       Encapsulation  Status        Native vlan
Gi0/5/Gi0/0 on         802.1q         trunking      1
```

**Verification**: Native VLANs match on both sides.

### After Fix: Connectivity Test

```
PC1> ping 192.168.50.1
  Reply from 192.168.50.1: bytes=32 time<1ms TTL=255
  → SUCCESS
```

## Lab Completion Checklist

- [ ] Switch with VLAN 10 and 50 configured
- [ ] Router with VLAN 10 and 50 interfaces
- [ ] Trunk between switch and router
- [ ] Native VLAN mismatch: Switch=1, Router=2
- [ ] PC1 in VLAN 50 (no IP initially)
- [ ] PC2 in VLAN 10 (gets IP successfully)
- [ ] Verify PC1 cannot get DHCP
- [ ] Run show interfaces trunk on both devices
- [ ] Document the mismatch
- [ ] Change router to native VLAN 1
- [ ] Verify PC1 now gets DHCP
- [ ] Document fix and verification

## Time to Setup
10 minutes (switch + router + 2 hosts)

## Difficulty
Medium — requires understanding of native VLAN and trunk behavior

## Key Learning
Native VLAN must be consistent on both ends of a trunk. Mismatches cause untagged frames to be misinterpreted.
