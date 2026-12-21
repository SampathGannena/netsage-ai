# RAG Guide - Quick Reference

## What is RAG (Retrieval-Augmented Generation)?

RAG enhances AI diagnosis by combining:
1. **Retrieval**: Find similar historical cases
2. **Context**: Pass cases to LLM
3. **Generation**: LLM generates better diagnosis

## Quick Start

```python
from src.rag import CaseIngestor, CaseEmbedder, CaseRetriever, RAGIntegration

# 1. Load cases
cases = CaseIngestor.load_cases("data/cases.csv")

# 2. Create embedder
embedder = CaseEmbedder("all-MiniLM-L6-v2")

# 3. Build retriever
retriever = CaseRetriever(embedder, cases)

# 4. Search for similar cases
result = retriever.retrieve("DHCP not working", k=5)
for case in result.retrieved_cases:
    print(f"{case.rank}. {case.case.case_id} - {case.similarity_score:.1%}")
```

## Use Cases

### 1. Symptom-based Search
```python
query = "Host cannot reach other VLAN"
result = retriever.retrieve(query, k=3)
# → Returns top 3 similar cases with scores
```

### 2. Case-based Search
```python
result = retriever.retrieve_by_case_id("C029", k=3)
# → Returns 3 cases similar to C029
```

### 3. Concept Filtering
```python
rag = RAGIntegration(retriever)
vlan_cases = rag.match_concepts_to_cases("VLAN")
# → All 4 VLAN-related cases
```

### 4. Severity Filtering
```python
critical_cases = rag.match_severity_to_cases("Critical")
# → All 6 critical severity cases
```

### 5. Rule Integration
```python
# Phase 3 gives us rule results
rule_results = RuleEngine.run_all_rules(case_id, evidence)

# Phase 4 finds similar cases
rag = RAGIntegration(retriever)
context = rag.get_recommendation_context(rule_results)

# Send to Phase 5 LLM with context
```

## Data Structures

### CaseData
```python
@dataclass
class CaseData:
    case_id: str
    symptom: str
    topology_note: str
    show_outputs: str      # Evidence
    expected_fault: str    # Root cause
    osi_layer: str
    concept: str
    severity: str
    expected_next_command: str
    expected_fix: str
```

### RetrievedCase
```python
@dataclass
class RetrievedCase:
    case: CaseData
    similarity_score: float  # 0-1
    rank: int                # 1=best
```

### RetrievalResult
```python
@dataclass
class RetrievalResult:
    query_case_id: str
    query_text: str
    retrieved_cases: List[RetrievedCase]
    total_retrieved: int
    search_time_ms: float
```

## Similarity Scoring

- **1.0**: Perfect match (identical vectors)
- **0.8+**: Very similar (same concept/symptom)
- **0.6+**: Similar (related concepts)
- **0.4+**: Somewhat similar (common fault type)
- **<0.4**: Not similar (different domain)

## Performance Tips

1. **Threshold tuning**: Higher threshold = fewer, better results
2. **k parameter**: k=3-5 usually good, higher k = more time
3. **Batch operations**: embed_cases() faster than loop of embed_case()
4. **Caching**: Save index with retriever.save() for reuse

## Integration with Phase 5 LLM

```python
# Phase 4 prepares context
similar_cases = rag.retrieve_similar_to_rules(rule_results, k=3)

# Phase 5 LLM prompt gets:
prompt = f"""
Current Issues (from Phase 3 Rules):
{rule_results}

Similar Historical Cases:
{similar_cases}

Diagnose the network issue:
...
"""

# LLM provides diagnosis with reference to cases
```

## Troubleshooting

### No Similar Cases Found
- Lower the threshold: `retriever.retrieve(query, threshold=0.2)`
- Increase k: `retriever.retrieve(query, k=10)`
- Check query: Make it more specific

### Poor Similarity Scores
- Query might be too different from cases
- Try concept-based search instead
- Use rule integration for better queries

### Performance Issues
- Use mock embedder if dependencies missing
- Cache embedded cases with save()
- Use batch operations

## Knowledge Base Stats

```
Total Cases: 30

By Concept:
  VLAN: 4 cases
  Routing: 9 cases
  Gateway: 3 cases
  DHCP: 2 cases
  DNS: 2 cases
  ACL: 2 cases
  NAT: 2 cases
  Wireless: 4 cases

By Severity:
  Critical: 6 cases (20%)
  High: 13 cases (43%)
  Medium: 11 cases (37%)

By OSI Layer:
  L1/L2: 1 case
  L2: 5 cases
  L3: 17 cases
  L4: 7 cases
```

## Next Phase Integration

Phase 5 (LLM Diagnosis) uses RAG results:
- Similar cases provide examples
- Similarity scores indicate confidence
- Case evidence provides references
- Rule failures inform LLM reasoning

```
Phase 3 (Rules)
├─ Returns: Failed rules, pass rate
│
Phase 4 (RAG)
├─ Queries: Similar cases to failures
├─ Returns: Top-k cases with scores
│
Phase 5 (LLM)
├─ Inputs: Rules + Similar cases
├─ Processes: Structured reasoning
└─ Outputs: Diagnosis with confidence
```

## Files Reference

| File | Purpose |
|------|---------|
| models.py | Data structures |
| ingest.py | Load cases from CSV |
| embedder.py | Convert text to vectors |
| retriever.py | Search for similar cases |
| integration.py | Phase 3/4 bridge |
| validate_phase4.py | Test suite |
| example_phase4.py | Usage examples |

## Common Questions

**Q: Can I add new cases?**
A: Yes, add to data/cases.csv and reload with CaseIngestor.load_cases()

**Q: Can I use different embedder?**
A: Yes, change model_name in CaseEmbedder("model-name")

**Q: Can I use different vector store?**
A: Yes, implement similar interface to CaseRetriever (currently FAISS)

**Q: What if FAISS not installed?**
A: CaseRetriever uses mock mode automatically

**Q: How to save/load index?**
A: retriever.save("path/") and CaseRetriever.load("path/", embedder)

**Q: Can I combine with keyword search?**
A: Yes, implement hybrid search (semantic + BM25)

## Related Documentation

- PHASE4_COMPLETE.md - Full technical documentation
- PHASES_1_2_3_4_COMPLETE.md - Project overview
- validate_phase4.py - Test examples
- example_phase4.py - Usage examples
