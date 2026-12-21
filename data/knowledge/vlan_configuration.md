# VLAN Configuration Guide

## Core Concepts

### Access Ports
- **Definition**: Ports that belong to a single VLAN
- **Traffic**: Untagged (no VLAN tags sent)
- **Use Case**: End devices (PCs, printers, servers)
- **Configuration**: `switchport access vlan <number>`
- **Verification**: `show interfaces <port> switchport`

### Trunk Ports
- **Definition**: Ports carrying multiple VLANs
- **Traffic**: Tagged with 802.1Q VLAN IDs
- **Use Case**: Switch-to-switch, switch-to-router links
- **Configuration**: `switchport mode trunk`
- **Native VLAN**: Untagged traffic on trunk defaults here
- **Verification**: `show interfaces trunk`

---

## Common VLAN Issues & Solutions

### Issue 1: Access Port Not in VLAN

**Symptom:**
```
Host on Gi0/2 cannot reach VLAN 20 resources
Other hosts in VLAN 10 work fine
Ping fails to default gateway
```

**Root Cause:** Access port assigned to wrong VLAN or VLAN doesn't exist

**Validation Steps:**
```
1. show vlan brief
   → Verify VLAN 20 exists
   
2. show interfaces Gi0/2 switchport
   → Check if switchport access vlan is 10 (wrong!)
   → Should be 20
   
3. show vlan id 20
   → Verify VLAN 20 has active ports
```

**Fix:**
```
switch# config terminal
switch(config)# interface Gi0/2
switch(config-if)# switchport access vlan 20
switch(config-if)# exit
switch# write memory
```

**Verification:**
```
show interfaces Gi0/2 switchport
Access Mode VLAN : 20 (VLAN0020)  ← Should show 20 now

Ping from host: should work now
```

---

### Issue 2: Native VLAN Mismatch on Trunk

**Symptom:**
```
PC can ping gateway initially, then connection drops
Traffic works intermittently
Spanning-tree shows VLAN as blocked
```

**Root Cause:** Native VLAN differs between trunk endpoints

**Validation Steps:**
```
1. show interfaces trunk
   Port    Mode    Native vlan
   Gi0/1   on      1           ← Switch A
   
2. On the switch port:
   show interfaces Gi0/1 switchport
   Native VLAN: 50             ← Mismatch!
   Or use show interfaces trunk for the trunk summary.

   On a router-on-a-stick, inspect the existing subinterface:
   show running-config interface Gi0/1.50
   encapsulation dot1Q 50 native
   ip address <existing-gateway-IP> <existing-mask>  ← Leave this unchanged
   
3. show spanning-tree vlan 1
   → Shows blocked state (native VLAN conflict)
```

**Fix:**
```
switch# config terminal
switch(config)# interface Gi0/1
switch(config-if)# switchport trunk native vlan 50
switch(config-if)# exit

# On a router-on-a-stick, update the existing subinterface:
router# config terminal
router(config)# interface Gi0/1.50
router(config-subif)# encapsulation dot1Q 50 native
# Keep the existing ip address line on Gi0/1.50 unchanged.
```

**Verification:**
```
show interfaces trunk
Port    Mode    Native vlan    Encapsulation  Status
Gi0/1   on      50             802.1q         trunking
```

---

### Issue 3: VLAN Not in Trunk Allowed List

**Symptom:**
```
VLAN 30 traffic cannot cross trunk
PC in VLAN 10 and VLAN 30 on different switches
VLAN 30 shows status "not connected"
```

**Root Cause:** VLAN 30 not in trunk allowed list

**Validation Steps:**
```
1. show interfaces trunk
   Port    Allowed VLANs
   Gi0/1   1-3,10,20       ← VLAN 30 missing!
   
2. show interfaces trunk
   Port    Vlans allowed on trunk
   Gi0/1   1-3,10,20
   ```

**Fix:**
```
switch# config terminal
switch(config)# interface Gi0/1
switch(config-if)# switchport trunk allowed vlan add 30
switch(config-if)# exit

# Verify:
switch# show interfaces trunk | include Gi0/1
Gi0/1    on    1-3,10,20,30    802.1q    trunking
```

---

### Issue 4: VLAN Configured But No Active Ports

**Symptom:**
```
VLAN 100 defined but hosts cannot use it
New VLAN added but status shows "not connected"
Hosts get APIPA (169.254.x.x) addresses
```

**Root Cause:** VLAN exists in database but no physical ports assigned

**Validation Steps:**
```
1. show vlan brief
   VLAN 100 Y not connected   ← No active ports!
   
2. show vlan id 100
   VLAN 100 exists but "not connected" status
   
3. show interfaces | include VLAN100
   → No output (no ports in VLAN 100)
```

**Fix:**
```
switch# config terminal
switch(config)# interface Gi0/5
switch(config-if)# switchport access vlan 100
switch(config-if)# no shutdown
switch(config-if)# exit
switch# write memory
```

**Verification:**
```
show vlan brief
VLAN 100 Y connected        ← Status changed!

show interfaces Gi0/5 switchport
Access Mode VLAN : 100
```

---

## VLAN Design Best Practices

### 1. **Native VLAN Management**
```
✅ DO:
- Set native VLAN to consistent value on both sides
- Use VLAN 1 or dedicated management VLAN
- Document native VLAN in network diagram

❌ DON'T:
- Use VLAN 1 for data traffic
- Leave native VLAN as default without verification
- Have mismatched native VLANs on trunk
```

### 2. **VLAN Naming Convention**
```
VLAN 10  → 192.168.10.0/24   (Staff network)
VLAN 20  → 192.168.20.0/24   (Server VLAN)
VLAN 30  → 192.168.30.0/24   (Guest network)
VLAN 50  → 192.168.50.0/24   (Management)
VLAN 99  → 192.168.99.0/24   (Voice)
```

### 3. **Trunk Configuration Checklist**
```
Before connecting trunk:
☑ Encapsulation: 802.1q on both sides
☑ Native VLAN: Matching on both sides
☑ Allowed VLANs: Include all needed VLANs
☑ Link up/up on both interfaces
☑ No access VLAN configured (should be N/A)
```

### 4. **VLAN Isolation**
```
✅ Security best practice:
- Separate VLANs by function
- Use ACLs between VLANs
- Guest traffic isolated from corporate
- Voice traffic in separate VLAN
```

---

## Troubleshooting Flowchart

```
Host cannot reach VLAN resources
    ↓
[Verify host has IP]
    ├─ No IP → Check DHCP (separate issue)
    └─ Has IP → Continue
    ↓
[Check port membership]
    show interfaces <port> switchport
    ├─ Wrong VLAN → Fix access VLAN
    └─ Correct VLAN → Continue
    ↓
[Check VLAN exists & active]
    show vlan brief
    ├─ VLAN status "not connected" → Assign port to VLAN
    ├─ VLAN missing → Create VLAN
    └─ VLAN connected → Continue
    ↓
[Check if inter-VLAN]
    ├─ Same VLAN → Check switch routing
    ├─ Different VLAN → Continue
    ↓
[Check trunk to router]
    show interfaces trunk
    ├─ VLAN not in allowed list → Add to trunk
    ├─ Trunk down → Check cable/config
    └─ Trunk up → Continue
    ↓
[Check router configuration]
    show ip route | show interfaces
    ├─ VLAN interface missing → Configure on router
    ├─ Interface shutdown → no shutdown
    └─ Should work now ✓
```

---

## Key Commands Reference

```bash
# View VLAN info
show vlan brief                          # All VLANs
show vlan id 10                          # Specific VLAN
show vlan name Sales                     # By VLAN name

# View interface details
show interfaces Gi0/1 switchport         # Specific switchport details
show interfaces trunk                    # All trunks

# Configure access port
interface Gi0/5
  switchport mode access
  switchport access vlan 20
  no shutdown

# Configure trunk
interface Gi0/1
  switchport mode trunk
  switchport trunk encapsulation dot1q
  switchport trunk native vlan 50
  switchport trunk allowed vlan 1-50,100
  no shutdown

# Create VLAN
vlan 100
  name Production_VLAN

# Troubleshoot
show spanning-tree vlan 10               # Check STP issues
show vlan summary                        # VLAN count
show vtp status                          # VLAN Trunking Protocol
```

---

**Last Updated:** 2026-09-02
