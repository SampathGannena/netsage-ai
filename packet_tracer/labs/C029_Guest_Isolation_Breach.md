# Lab C029 — Guest Wireless Isolation Breach

## Case Reference
- **Case ID**: C029
- **Concept**: Wireless Security / VLAN Isolation
- **Severity**: Critical (Security Risk)
- **OSI Layer**: Layer 3 (Routing/VLAN)
- **Difficulty**: Hard
- **Setup Time**: 15 minutes

## Symptom
Guest Wi-Fi clients can reach internal file server (should be isolated)

## Topology Diagram

```
┌──────────────────────────────────────────────────────────────────┐
│                    Internal Network (VLAN 10)                    │
│                                                                   │
│  ┌──────────────┐  ┌──────────────────────┐                     │
│  │  Host PC1    │  │ File Server          │                     │
│  │ 192.168.10.5 │  │ 192.168.10.100       │                     │
│  │ Employee     │  │ (Financial Records)  │                     │
│  └──────┬───────┘  └────────┬─────────────┘                     │
│         │                    │                                   │
│         └────────┬───────────┘                                   │
│                  │                                               │
│               Gi0/1                                              │
│                  │                                               │
│           [Access VLAN 10]                                       │
│                  │                                               │
│           ┌──────┴──────┐                                        │
│           │   Switch   │                                        │
│           │    SW1     │                                        │
│           └──────┬──────┘                                        │
│                Gi0/5                                             │
│                  │                                               │
│            [TRUNK VLAN 10, 100]                                  │
│                  │                                               │
└──────────────────┼───────────────────────────────────────────────┘
                   │
                Gi0/0
                   │
        ┌──────────┴──────────┐
        │      Router        │
        │        R1          │
        │  NO ACL BETWEEN    │
        │  VLANS             │ ❌ SECURITY ISSUE
        │  Default route     │
        │  allows everything │
        └──────────┬──────────┘
                   │
                Gi0/1
                   │
┌──────────────────┼───────────────────────────────────────────────┐
│                  │      Guest Network (VLAN 100)                 │
│              (VLAN 100)                                          │
│                  │                                               │
│        ┌─────────┴────────┐                                     │
│        │ Access Point     │                                     │
│        │ AP-1             │                                     │
│        │ SSID: GuestNet   │                                     │
│        │ VLAN 100         │                                     │
│        └────────┬─────────┘                                     │
│                 │   ↕️  WiFi                                     │
│                 │                                               │
│  ┌──────────────────────────────────────────────────────┐      │
│  │   Guest Client (Laptop)                             │      │
│  │   192.168.100.50                                    │      │
│  │   Connected to "GuestNet"                           │      │
│  │   Can reach 192.168.10.100 ❌ (SECURITY BREACH)     │      │
│  └──────────────────────────────────────────────────────┘      │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

## Network Configuration

### Switch SW1

```
VLAN Configuration:
  VLAN 10: Internal network (employees)
    Ports: Gi0/1 (to employees)
    
  VLAN 100: Guest network (WiFi guests)
    Ports: (none - handled by router)

Trunk Interface (Gi0/5 to Router):
  Mode: Trunk
  Allowed VLANs: 10, 100
  Native VLAN: 1
  Status: connected, passing both VLANs
```

### Router R1

```
Interface Gi0/0 (toward Switch):
  Mode: Trunk (802.1q)
  Allowed VLANs: 10, 100
  
Interface VLAN 10 (Internal):
  IP: 192.168.10.1 / 255.255.255.0
  Gateway for internal hosts
  
Interface VLAN 100 (Guest):
  IP: 192.168.100.1 / 255.255.255.0
  Gateway for guest clients
  DHCP Server: YES
  Pool: 192.168.100.50-192.168.100.200

Routing:
  ❌ NO ACL between VLAN 10 and VLAN 100
  ❌ NO access-list applied
  ✓ Default route allows everything
  Result: All inter-VLAN traffic permitted
```

### Access Point (AP-1)

```
Configuration:
  SSID: GuestNet
  VLAN: 100
  Security: WPA2 (wireless security OK)
  DHCP: Enabled
  
Association:
  Guest laptops connect to GuestNet
  Assigned to VLAN 100 (192.168.100.x)
  Can reach gateway 192.168.100.1
```

## Cisco Configuration (Running-config excerpt)

```cisco
! Switch SW1

vlan 10
 name Internal
!
vlan 100
 name Guest
!
interface GigabitEthernet0/1
 switchport access vlan 10
 switchport mode access
!
interface GigabitEthernet0/5
 switchport trunk encapsulation dot1q
 switchport trunk allowed vlan 10,100
 switchport mode trunk
!

! Router R1

interface GigabitEthernet0/0
 no ip address
 switchport trunk encapsulation dot1q
 switchport trunk allowed vlan 10,100
 switchport mode trunk
!
interface Vlan10
 ip address 192.168.10.1 255.255.255.0
!
interface Vlan100
 ip address 192.168.100.1 255.255.255.0
!
! ❌ NO ACCESS CONTROL LIST ❌
! ❌ DEFAULT ROUTE ALLOWS ALL ❌
```

## Why This Is Critical

**Guests can access internal file server:**

1. Guest laptop connects to "GuestNet" (VLAN 100)
2. Gets DHCP lease: 192.168.100.50
3. Wants to access internal server
4. Sends packet to 192.168.10.100
5. Packet reaches router:
   - Source: 192.168.100.50 (guest)
   - Destination: 192.168.10.100 (internal)
6. Router has routes for both VLANs
7. **NO ACL blocks inter-VLAN traffic** ❌
8. Router forwards packet to VLAN 10
9. Internal server responds
10. Guest gets access to confidential data

**Security Impact:**
- Financial records accessible to guests
- Intellectual property exposed
- Compliance violation (PCI-DSS, HIPAA, etc.)
- Potential data theft or sabotage

## Reproducing the Vulnerability

### Step 1: Set Up Network

```
Internal Network:
  Server: 192.168.10.100 (Finance data)
  Employee: 192.168.10.5
  
Guest Network (WiFi):
  AP: VLAN 100
  Guest Laptop: 192.168.100.50 (DHCP)
```

### Step 2: Test Guest Access to Internal Server

**On Guest Laptop:**
```
C:\> ping 192.168.10.100
  Reply from 192.168.10.100: bytes=32 time=2ms TTL=64
  Reply from 192.168.10.100: bytes=32 time=2ms TTL=64
  → SUCCESS: Guest can ping internal server ❌ SECURITY BREACH
```

**Access File Server:**
```
C:\> net use \\192.168.10.100\Finance
  The command completed successfully
  
  C:\> dir \\192.168.10.100\Finance
    2024-06-01  10:30 AM    financial_2024.xlsx
    2024-06-01  11:45 AM    payroll_data.csv
    → Guest can see internal file shares ❌
```

**Access Web Server (if present):**
```
C:\> curl http://192.168.10.100/admin
  HTTP/1.1 200 OK
  <html>Admin Panel...</html>
  → Guest can access internal web apps ❌
```

## Diagnostic Commands

### Command: show access-list

```
Displays access control lists...
(Empty - no ACLs configured)
```

**Evidence**: No ACLs block inter-VLAN traffic. Guest-to-internal routing is unrestricted.

### Command: show ip route

```
Codes: C - connected, S - static, R - RIP, M - mobile, B - BGP
       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area
       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2
       E1 - OSPF external type 1, E2 - OSPF external type 2
       i - IS-IS, su - IS-IS summary, L1 - IS-IS level-1, L2 - IS-IS level-2
       ia - IS-IS inter area, * - candidate default, U - per-user static route
       o - ODR, P - periodic downloaded static route, H - nssa-external, l - MPLS label
       + - replicated route, % - next hop override

Gateway of last resort is not set

     192.168.10.0/24 is variably subnetted, 2 subnets, 2 masks
C       192.168.10.0/24 is directly connected, Vlan10
C       192.168.100.0/24 is directly connected, Vlan100
```

**Evidence**: Router knows both networks and can route between them. No ACL prevents the routing.

### Command: show running-config | include access-list

```
(Empty output - no ACLs configured)
```

**Evidence**: Confirms no ACL is in place.

### Command: show interfaces vlan 10

```
Vlan10 is up, line protocol is up
  Hardware is EtherSVI, address is 0021.1c69.c001 (bia 0021.1c69.c001)
  Internet address is 192.168.10.1 255.255.255.0
  MTU 1500 bytes, BW 1000000 Kbit/sec
  Encapsulation ARPA, loopback not set
  ARP type: ARPA, ARP Timeout 04:00:00
  Last input never, output 00:00:01, output hang never
  Last clearing of "show interface" counters never
  Input queue: 0/75/0/0 (size/max/drops/flushes); Total output drops: 0
  Queuing strategy: fifo
  Output queue: 0/40 (size/max)
```

**Evidence**: VLAN 10 interface is up and routing packets.

## Root Cause

**NO ACL between VLAN 10 (Internal) and VLAN 100 (Guest).**

The router has routes for both VLANs and forwards traffic by default. Without an ACL to deny guest-to-internal traffic, guests can access any internal resource.

## Fix Steps

### Step 1: Create Deny ACL (Guest → Internal)

```cisco
Router> configure terminal
Router(config)# access-list 150 deny ip 192.168.100.0 0.0.0.255 192.168.10.0 0.0.0.255
Router(config)# access-list 150 permit ip any any
Router(config)# exit
```

This creates an ACL that:
- **Denies**: Guest VLAN 100 → Internal VLAN 10
- **Permits**: All other traffic

### Step 2: Apply ACL to VLAN 10 Inbound

```cisco
Router> configure terminal
Router(config)# interface vlan 10
Router(config-if)# ip access-group 150 in
Router(config-if)# exit
Router(config)# exit
Router# copy running-config startup-config
```

This prevents any traffic FROM VLAN 100 (guests) to VLAN 10 (internal) from being processed by VLAN 10.

### Alternative Fix: Apply Outbound on VLAN 100

```cisco
Router> configure terminal
Router(config)# interface vlan 100
Router(config-if)# ip access-group 150 out
Router(config-if)# exit
```

Blocks outbound guest traffic destined for internal network.

### Step 3: Test Isolation

```
C:\> ping 192.168.10.100
  Reply from 192.168.100.1: Destination host unreachable
  → BLOCKED: Guest cannot reach internal server ✓
```

## Verification

### After Fix: Ping Test

```
Guest Laptop> ping 192.168.10.100
  No response from 192.168.10.100
  Destination unreachable
  → Guest-to-Internal blocked ✓
```

### After Fix: File Share Access

```
Guest Laptop> net use \\192.168.10.100\Finance
  Error 53: The computer name cannot be found
  → Access denied ✓
```

### After Fix: show access-list 150

```
Standard IP access list 150
    10 deny ip 192.168.100.0 0.0.0.255 192.168.10.0 0.0.0.255 [match count: 2]
    20 permit ip any any [match count: 1456]
```

**Verification**: 2 denied attempts (our tests), 1456 other traffic permitted.

### After Fix: Internal Connectivity Still Works

```
Employee PC1> ping 192.168.10.100
  Reply from 192.168.10.100: bytes=32 time<1ms TTL=64
  → Internal communication ✓ (not blocked by ACL)
```

## Lab Completion Checklist

- [ ] Switch configured with VLAN 10 (internal) and VLAN 100 (guest)
- [ ] Router with trunk to switch
- [ ] Router VLAN 10 interface: 192.168.10.1
- [ ] Router VLAN 100 interface: 192.168.100.1
- [ ] Access point configured for VLAN 100 (guest WiFi)
- [ ] File server on 192.168.10.100 (internal)
- [ ] Guest laptop gets DHCP (192.168.100.x)
- [ ] Employee PC on 192.168.10.5
- [ ] ❌ Verify guest can ping internal server (vulnerability)
- [ ] ❌ Verify guest can access file server (vulnerability)
- [ ] Create ACL 150 denying VLAN 100 → VLAN 10
- [ ] Apply ACL to VLAN 10 inbound
- [ ] ✓ Verify guest CANNOT ping internal server
- [ ] ✓ Verify internal users can still reach server
- [ ] Document vulnerability and fix

## Time to Setup
15 minutes (switch + router + AP + servers + clients)

## Difficulty
Hard — requires understanding VLAN isolation, ACLs, and wireless configuration

## Key Learning
VLANs provide broadcast isolation but NOT security isolation. Inter-VLAN traffic must be explicitly controlled with ACLs. Guest/internal networks must have an ACL preventing cross-VLAN access. Default-allow policies are dangerous in multi-tenant environments.

## Security Implications

**Impact of this vulnerability:**
- Confidential data exposure
- Regulatory violation (PCI-DSS Level 1)
- Potential legal liability
- Compliance audit failure

**Best Practice:**
- Always configure ACLs between trust boundaries (guest ↔ internal)
- Use principle of least privilege (default deny, explicit permit)
- Audit and test VLAN isolation regularly
