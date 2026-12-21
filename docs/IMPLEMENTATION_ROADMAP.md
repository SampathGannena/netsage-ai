# Quick Implementation Roadmap

Your path to improve AI confidence from 0.52 → 0.85+

---

## ✅ Already Completed (2026-09-02)

```
✓ Created docs/IMPROVE_CONFIDENCE.md          (Full guide)
✓ Created data/knowledge/vlan_configuration.md (VLAN reference)
✓ Created data/knowledge/dhcp_troubleshooting.md (DHCP reference)
✓ Documented 3 confidence improvement levels   (Quick wins → Advanced)
✓ Groq LLM integration complete               (Working!)
✓ RAG system operational                      (Ready to enhance)
```

---

## 🚀 LEVEL 1: Enrich show_outputs (THIS WEEK - 20-30% improvement)

### Step 1: Identify One Case
```bash
# Let's improve C001 (VLAN issue)
# Currently: ~0.52 confidence
```

### Step 2: Add Detailed show outputs

Replace this:
```
show vlan brief: VLAN 10 exists, VLAN 20 missing from port Gi0/2
show interfaces: Gi0/2 up/up
```

With this:
```
show vlan brief
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------
1    default                          active    Gi0/3,Gi0/4,Gi0/5
10   VLAN0010                         active    Gi0/1,Gi0/2,Gi0/7
20   VLAN0020                         active    Gi0/8
50   VLAN0050                         unsup     (no ports)

show interfaces Gi0/2 switchport
Name              : Gi0/2
Switchport        : Enabled
Administrative Mode : static access
Operational Mode   : static access
Access Mode VLAN : 10 (VLAN0010)    ← Key detail
Trunking VLANs Enabled : ALL
Voice VLAN : none

show vlan id 20
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------
20   VLAN0020                         active    Gi0/8
```

### Step 3: Update cases.csv

```bash
# Edit data/cases.csv
# Find C001 row → expand show_outputs column with above output
```

### Step 4: Test

```bash
python src/orchestrator.py --case C001 --use-openai
# Confidence should be: 0.52 → 0.65-0.72 ✓
```

**Time:** 15 minutes per case × 30 cases = ~7.5 hours

---

## 🚀 LEVEL 2: Add More Rule Checks (NEXT 2 WEEKS - 10% improvement)

### Step 1: Create New Rules

Add to `src/rules/rule_engine.py`:

```python
class TreedVLANCheckRule(BaseRule):
    """Check if VLAN is in trunk allowed list"""
    
    def check(self, context: RuleContext) -> RuleResult:
        trunk_vlans = context.get("trunk_allowed_vlans", [])
        vlan_id = context.get("vlan_id")
        
        if vlan_id and vlan_id not in trunk_vlans:
            return RuleResult(
                rule_name="trunk_vlan_mismatch",
                status=RuleCheckStatus.FAIL,
                evidence=f"VLAN {vlan_id} not in trunk allowed list: {trunk_vlans}",
                severity="High"
            )
        return RuleResult(rule_name="trunk_vlan_mismatch", status=RuleCheckStatus.PASS)
```

### Step 2: Register in RuleEngine

```python
RULES = [
    # Existing
    DuplicateIPCheckRule(),
    WrongSubnetMaskCheckRule(),
    # New rules
    TrunkVLANCheckRule(),
    DHCPRelayCheckRule(),
    ACLBlockingCheckRule(),
    # ... 10 new rules total
]
```

### Step 3: Test

```bash
python src/orchestrator.py --case C001 --use-openai
# Confidence: 0.72 → 0.78-0.82 ✓
```

**Time:** 2 hours to add 10 rules

---

## 🚀 LEVEL 3: Integrate Knowledge Base (NEXT 4 WEEKS - 15% improvement)

### Step 1: Create KnowledgeBaseRetriever

The code is in `docs/IMPROVE_CONFIDENCE.md`. Create file:

```bash
# Create src/rag/knowledge_retriever.py
# Copy code from IMPROVE_CONFIDENCE.md section "Step 3"
```

### Step 2: Update Orchestrator

```python
# In src/orchestrator.py, replace:
diagnoser = StructuredDiagnoser(llm_client=llm_client)

# With:
from rag.knowledge_retriever import KnowledgeBaseRetriever
kb_retriever = KnowledgeBaseRetriever(
    case_retriever,
    ROOT / "data" / "knowledge"
)

# And use:
kb_results = kb_retriever.retrieve_combined(case.symptom, k=5)
diagnosis = diagnoser.diagnose_with_knowledge(
    case, 
    retrieval_result=kb_results.get("cases"),
    knowledge_base=kb_results.get("knowledge_base")
)
```

### Step 3: Test

```bash
python src/orchestrator.py --case C001 --use-openai
# Confidence: 0.82 → 0.88-0.92 ✓
```

**Time:** 3-4 hours to integrate

---

## 📊 Progress Tracking

### Week 1: Level 1 (show_outputs)
```
Mon-Wed: Enrich 10 cases (high-value ones: C001,C003,C009,C021,C029)
Thu-Fri: Enrich remaining 20 cases

Result: Confidence 0.52 → 0.70 (avg)
```

### Week 2-3: Level 2 (Rule checks)
```
Create 10 new rule validators
Register in RuleEngine
Test all rules

Result: Confidence 0.70 → 0.80 (avg)
```

### Week 4+: Level 3 (Knowledge base)
```
Create KnowledgeBaseRetriever
Add 5-10 knowledge docs
Integrate into orchestrator
Test end-to-end

Result: Confidence 0.80 → 0.88 (avg)
```

---

## 📝 Immediate Actions (Next 30 minutes)

1. **Pick your first case to enrich**
   ```bash
   # Easiest: C001 (VLAN)
   # Edit data/cases.csv, row 2
   ```

2. **Get real show outputs**
   - Open Cisco Packet Tracer
   - Open the .pkt lab for C001
   - Run `show vlan brief`, `show interfaces`, etc.
   - Copy-paste into cases.csv

3. **Test**
   ```bash
   python src/orchestrator.py --case C001 --use-openai --auto-accept
   ```

4. **Check confidence**
   ```bash
   # Look at ai_diagnoses.json
   # Find "confidence" field
   # Should improve!
   ```

---

## 💡 Pro Tips

1. **Use a .pkt file for each case**
   - More realistic show outputs
   - Better for validation
   - Easier to create enhanced data

2. **Focus on high-impact cases first**
   - C001, C003 (VLAN issues - common)
   - C009, C010 (DHCP - important)
   - C021 (ACL - security)

3. **Test incrementally**
   ```bash
   # After each enhancement
   python src/orchestrator.py --case C001 --use-openai --auto-accept
   
   # Check confidence in outputs/ai_diagnoses.json
   # If improved 0.52 → 0.60+, keep going!
   ```

4. **Leverage knowledge base for learning**
   - `data/knowledge/` docs explain issues
   - Use them when creating show outputs
   - More context = better diagnoses

---

## 🎯 Success Metrics

| Milestone | Confidence | Timeline |
|-----------|-----------|----------|
| Starting point | 0.52 | Now |
| After Level 1 | 0.70 | Week 1 |
| After Level 2 | 0.80 | Week 3 |
| After Level 3 | 0.88+ | Week 4 |

---

## 📞 Next Steps

**Today:**
- Read `docs/IMPROVE_CONFIDENCE.md` (30 min)
- Pick C001 to enhance (5 min)
- Get real show outputs (15 min)
- Update cases.csv (10 min)
- Test with: `python src/orchestrator.py --case C001 --use-openai` (2 min)

**This Week:**
- Complete Level 1 (show_outputs for 10 high-priority cases)
- Document improvements in README

**Next Weeks:**
- Implement Levels 2 & 3
- Monitor confidence scores
- Demo improved system to coordinator

---

**You've got this! 🚀**

Current state: Fully working system ✓
Next state: High-confidence AI (0.88+) ✓

Start with Level 1 today → biggest ROI!
