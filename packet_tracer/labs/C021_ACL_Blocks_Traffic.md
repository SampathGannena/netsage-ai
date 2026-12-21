# Lab C021 — ACL Blocks Required Traffic

## Case Reference
- **Case ID**: C021
- **Concept**: ACL
- **Severity**: High
- **OSI Layer**: Layer 4
- **Difficulty**: Medium
- **Setup Time**: 10 minutes

## Symptom
SMTP traffic from clients blocked; other protocols work (SSH, HTTP pass through)

## Topology Diagram

```
┌──────────────────────────────────────────────────────────────┐
│                    Inside Network (VLAN 10)                 │
│                                                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐       │
│  │   Host PC1   │  │   Host PC2   │  │   Host PC3   │       │
│  │ 192.168.10.5 │  │192.168.10.10 │  │192.168.10.15 │       │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘       │
│         │                 │                 │               │
│         └─────────────────┼─────────────────┘               │
│                           │                                 │
│                        Gi0/1                                │
│                           │                                 │
│                    ┌──────┴──────┐                          │
│                    │   Switch   │                          │
│                    │    SW1     │                          │
│                    └──────┬──────┘                          │
│                         Gi0/5                               │
│                           │                                 │
└───────────────────────────┼───────────────────────────────┘
                            │
                         Gi0/0
                            │
                    ┌──────┴──────┐
                    │   Router   │
                    │     R1     │
                    │ ACL 101    │
                    │ Applied ➜  │
                    │ Inbound    │
                    └──────┬──────┘
                         Gi0/1
                            │
┌───────────────────────────┼───────────────────────────────┐
│                    Outside Network (VLAN 20)               │
│                                                             │
│  ┌──────────────────────────────────────────────────────┐ │
│  │         Internet / Mail Server                        │ │
│  │         172.16.1.50 (Mail)                           │ │
│  │         172.16.1.100 (Web Server)                    │ │
│  │         172.16.1.200 (SSH Server)                    │ │
│  └──────────────────────────────────────────────────────┘ │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Network Configuration

### Router R1

```
Interface Gi0/0 (Inside, toward SW1):
  IP: 192.168.10.1 / 255.255.255.0
  Status: up

Interface Gi0/1 (Outside, toward Internet):
  IP: 172.16.1.1 / 255.255.255.0
  Status: up

Access Control List 101 (BROKEN):

access-list 101 deny tcp any any eq 25
access-list 101 permit tcp any any eq 443
access-list 101 permit tcp any any eq 80
access-list 101 permit tcp any any eq 22
access-list 101 permit icmp any any
access-list 101 deny ip any any

Applied: interface Gi0/0, inbound direction

Policy:
  ❌ DENY:  TCP port 25 (SMTP - mail)
  ✓  ALLOW: TCP port 443 (HTTPS - web)
  ✓  ALLOW: TCP port 80 (HTTP - web)
  ✓  ALLOW: TCP port 22 (SSH)
  ✓  ALLOW: ICMP (ping)
  ❌ DENY:  Everything else (implicit deny)
```

## Cisco Configuration (Running-config excerpt)

```cisco
access-list 101 deny tcp any any eq 25
access-list 101 permit tcp any any eq 443
access-list 101 permit tcp any any eq 80
access-list 101 permit tcp any any eq 22
access-list 101 permit icmp any any
access-list 101 deny ip any any

interface GigabitEthernet0/0
 ip address 192.168.10.1 255.255.255.0
 ip access-group 101 in
!
```

## Why This Fails

**Line 1 of ACL 101 denies TCP port 25 (SMTP):**

When client attempts to reach mail server (172.16.1.50:25):
1. Packet arrives at Gi0/0 from inside (192.168.10.5)
2. Destination: 172.16.1.50 port 25
3. ACL evaluates from top:
   - Line 1: `deny tcp any any eq 25` → MATCH
   - Packet is DROPPED
4. Response never reaches mail server
5. Mail client times out

But other protocols work:
- Telnet (SSH port 22) → Line 4 allows → SUCCESS
- Web (HTTP/HTTPS) → Line 2/3 allow → SUCCESS

## Reproducing the Symptom

### Step 1: Configure Mail/Web Servers

```
Mail Server:     172.16.1.50
  SMTP: port 25
  
Web Server:      172.16.1.100
  HTTP: port 80
  HTTPS: port 443
  
SSH Server:      172.16.1.200
  SSH: port 22
```

### Step 2: Configure Clients for SMTP

```
PC1: 192.168.10.5
  Mail Client: Outlook/Thunderbird
  SMTP Server: 172.16.1.50:25
  
PC2: 192.168.10.10
  Web Browser: Firefox
  Web Server: 172.16.1.100
  
PC3: 192.168.10.15
  SSH Client: PuTTY
  SSH Server: 172.16.1.200:22
```

### Step 3: Test Protocols

**SMTP (Mail) Test:**
```
PC1> telnet 172.16.1.50 25
  Connecting to 172.16.1.50:25...
  
  [Timeout - no response]
  → FAILED: ACL blocks SMTP port 25
```

**HTTP (Web) Test:**
```
PC2> browser: http://172.16.1.100
  GET / HTTP/1.1
  Host: 172.16.1.100
  
  HTTP/1.1 200 OK
  → SUCCESS: ACL allows HTTP port 80
```

**SSH Test:**
```
PC3> PuTTY: 172.16.1.200:22
  SSH-2.0-OpenSSH_7.4
  → SUCCESS: ACL allows SSH port 22
```

## Diagnostic Commands

### Command: show access-list 101

```
Extended IP access list 101
    10 deny tcp any any eq smtp
    20 permit tcp any any eq https
    30 permit tcp any any eq www
    40 permit tcp any any eq ssh
    50 permit icmp any any
    60 deny ip any any
```

**Evidence**: Line 10 explicitly denies TCP port 25 (SMTP).

### Command: show access-list 101 (detailed)

```
Extended IP access list 101
    10 deny tcp any any eq smtp [match count: 3, epoch: 1]
    20 permit tcp any any eq https [match count: 15, epoch: 1]
    30 permit tcp any any eq www [match count: 47, epoch: 1]
    40 permit tcp any any eq ssh [match count: 8, epoch: 1]
    50 permit icmp any any [match count: 0, epoch: 1]
    60 deny ip any any [match count: 5, epoch: 1]
```

**Evidence**: 
- Line 10 has 3 matches (SMTP blocked 3 times)
- Lines 20/30 have many matches (HTTP/HTTPS working)
- Line 40 has 8 matches (SSH working)
- Line 60 has 5 matches (other blocked)

### Command: show interfaces GigabitEthernet0/0 access lists

```
Interface GigabitEthernet0/0
  Inbound access list is 101
  Outbound access list is not set
```

**Evidence**: ACL 101 is applied inbound on Gi0/0.

### Command: show running-config | include access-list

```
access-list 101 deny tcp any any eq smtp
access-list 101 permit tcp any any eq https
access-list 101 permit tcp any any eq www
access-list 101 permit tcp any any eq ssh
access-list 101 permit icmp any any
access-list 101 deny ip any any
```

**Evidence**: SMTP denied by first ACL line.

## Root Cause

**ACL 101 explicitly denies TCP traffic on port 25 (SMTP).**

The first line of the ACL matches any TCP traffic to port 25 and drops it. This blocks all SMTP traffic before it reaches the mail server.

## Fix Steps

### Option 1: Remove the SMTP Deny Line (Simple)

```cisco
Router> configure terminal
Router(config)# no access-list 101 deny tcp any any eq 25
Router(config)# exit
Router# copy running-config startup-config
```

This removes the problematic line. The remaining lines allow SMTP:
```
access-list 101 permit tcp any any eq 443
access-list 101 permit tcp any any eq 80
access-list 101 permit tcp any any eq 22
access-list 101 permit icmp any any
access-list 101 deny ip any any
```

Actually, the newer lines don't specifically permit SMTP. Let me correct...

### Option 2: Add Explicit SMTP Permit Before the Deny (Better)

Actually, looking at the ACL, we need to add SMTP to permitted ports:

```cisco
Router> configure terminal
Router(config)# no access-list 101
Router(config)# access-list 101 permit tcp any any eq 25
Router(config)# access-list 101 permit tcp any any eq 443
Router(config)# access-list 101 permit tcp any any eq 80
Router(config)# access-list 101 permit tcp any any eq 22
Router(config)# access-list 101 permit icmp any any
Router(config)# access-list 101 deny ip any any
Router(config)# exit
Router# copy running-config startup-config
```

Recreate ACL with SMTP allowed (line 1 changed from deny to permit).

### Option 3: Use Named ACLs for Clarity

```cisco
Router> configure terminal
Router(config)# ip access-list extended INSIDE_OUT
Router(config-ext-nacl)# no 10
Router(config-ext-nacl)# 10 permit tcp any any eq smtp
Router(config-ext-nacl)# 20 permit tcp any any eq https
Router(config-ext-nacl)# 30 permit tcp any any eq www
Router(config-ext-nacl)# 40 permit tcp any any eq ssh
Router(config-ext-nacl)# 50 permit icmp any any
Router(config-ext-nacl)# 100 deny ip any any
Router(config-ext-nacl)# exit
Router# interface GigabitEthernet0/0
Router(config-if)# no ip access-group 101 in
Router(config-if)# ip access-group INSIDE_OUT in
Router(config-if)# exit
Router# copy running-config startup-config
```

## Verification

### After Fix: SMTP Test

```
PC1> telnet 172.16.1.50 25
  Connecting to 172.16.1.50:25...
  Connected to 172.16.1.50.
  
  220 mail.example.com ESMTP Postfix
  quit
  221 Bye
  → SUCCESS: SMTP port 25 now accessible
```

### After Fix: show access-list 101

```
Extended IP access list 101
    10 permit tcp any any eq smtp [match count: 10, epoch: 1]
    20 permit tcp any any eq https [match count: 15, epoch: 1]
    30 permit tcp any any eq www [match count: 47, epoch: 1]
    40 permit tcp any any eq ssh [match count: 8, epoch: 1]
    50 permit icmp any any [match count: 0, epoch: 1]
    100 deny ip any any [match count: 5, epoch: 1]
```

**Verification**: 
- Line 10 changed to PERMIT
- Match count increases (SMTP now working)

### After Fix: Mail Client Test

```
Outlook/Thunderbird:
  Connecting to 172.16.1.50:25
  SMTP connected successfully
  Authentication: SUCCESS
  Send test email: SUCCESS
  → Mail client can send emails
```

## Lab Completion Checklist

- [ ] Router with Gi0/0 (inside) and Gi0/1 (outside)
- [ ] ACL 101 with deny SMTP line first
- [ ] ACL applied inbound on Gi0/0
- [ ] Mail, Web, and SSH servers configured
- [ ] Clients configured for each protocol
- [ ] Verify SMTP test fails (times out)
- [ ] Verify HTTP/HTTPS/SSH tests succeed
- [ ] Run show access-list 101
- [ ] Document the deny rule
- [ ] Modify ACL to permit SMTP
- [ ] Verify SMTP test now succeeds
- [ ] Show updated ACL with permit
- [ ] Verify HTTP/HTTPS/SSH still work

## Time to Setup
10 minutes (router + 2 interfaces + ACL + servers/clients)

## Difficulty
Medium — requires understanding ACL order and port numbers

## Key Learning
ACL rules are evaluated top-to-bottom; the first match is applied. More specific rules must come before more general ones. Explicit permits should precede implicit denies.
