"""
Phase 4 Example - RAG Knowledge Base in Action

This example demonstrates:
1. Loading the 30 network cases
2. Embedding them as vectors
3. Retrieving similar cases for a given symptom
4. Displaying results with similarity scores
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from rag import CaseIngestor, CaseEmbedder, CaseRetriever, RAGIntegration
from rag.embedder import MockEmbedder


def example_retrieve_by_query():
    """Example 1: Retrieve cases by symptom query."""
    print("\n" + "="*70)
    print("EXAMPLE 1: Retrieve Cases by Symptom Query")
    print("="*70)
    
    # Load cases
    cases = CaseIngestor.load_cases("data/cases.csv")
    print(f"\n✓ Loaded {len(cases)} network troubleshooting cases")
    
    # Create embedder
    embedder = MockEmbedder(dimension=384)
    print(f"✓ Created embedder: {embedder.model_name}")
    
    # Create retriever
    retriever = CaseRetriever(embedder, cases)
    print(f"✓ Indexed all cases for similarity search")
    
    # Example queries
    queries = [
        "VLAN configuration issue with port assignment",
        "DHCP server not assigning IP addresses",
        "Access list blocking traffic incorrectly",
    ]
    
    for query in queries:
        print(f"\n{'─'*70}")
        print(f"Query: \"{query}\"")
        print(f"{'─'*70}")
        
        # Retrieve similar cases
        result = retriever.retrieve(query, k=3, threshold=0.0)
        
        print(f"\nFound {result.total_retrieved} similar cases (search: {result.search_time_ms:.1f}ms):\n")
        
        for rc in result.retrieved_cases:
            print(f"  #{rc.rank} - {rc.case.case_id}")
            print(f"      Concept: {rc.case.concept}")
            print(f"      Severity: {rc.case.severity}")
            print(f"      Symptom: {rc.case.symptom}")
            print(f"      Root Cause: {rc.case.expected_fault}")
            print()


def example_retrieve_by_case():
    """Example 2: Find similar cases to a specific case."""
    print("\n" + "="*70)
    print("EXAMPLE 2: Find Similar Cases to a Specific Case")
    print("="*70)
    
    # Load cases
    cases = CaseIngestor.load_cases("data/cases.csv")
    
    # Create embedder and retriever
    embedder = MockEmbedder(dimension=384)
    retriever = CaseRetriever(embedder, cases)
    
    # Find cases similar to C029 (Guest Isolation Breach - CRITICAL)
    case_id = "C029"
    
    print(f"\nFinding cases similar to {case_id}...")
    print(f"{'─'*70}")
    
    # Get the reference case
    ref_case = next(c for c in cases if c.case_id == case_id)
    print(f"\nReference Case: {case_id} - {ref_case.severity} Severity")
    print(f"Concept: {ref_case.concept}")
    print(f"Symptom: {ref_case.symptom}")
    print(f"Root Cause: {ref_case.expected_fault}")
    
    # Retrieve similar cases
    result = retriever.retrieve_by_case_id(case_id, k=3, threshold=0.0)
    
    print(f"\n{'─'*70}")
    print(f"Most Similar Cases:\n")
    
    for rc in result.retrieved_cases:
        sim_pct = rc.similarity_score * 100
        print(f"  #{rc.rank} - {rc.case.case_id} ({sim_pct:.0f}% similar)")
        print(f"      Concept: {rc.case.concept}")
        print(f"      Severity: {rc.case.severity}")
        print(f"      Symptom: {rc.case.symptom}")
        print(f"      Root Cause: {rc.case.expected_fault}")
        print()


def example_concept_analysis():
    """Example 3: Analyze all cases by concept."""
    print("\n" + "="*70)
    print("EXAMPLE 3: Knowledge Base Analysis by Concept")
    print("="*70)
    
    # Load cases
    cases = CaseIngestor.load_cases("data/cases.csv")
    
    # Create embedder and retriever
    embedder = MockEmbedder(dimension=384)
    retriever = CaseRetriever(embedder, cases)
    
    # Create integration
    rag = RAGIntegration(retriever)
    
    # Show all concepts
    concepts = sorted(set(c.concept for c in cases))
    
    print(f"\nNetworking Concepts in Knowledge Base ({len(concepts)} total):\n")
    
    for concept in concepts:
        concept_cases = rag.match_concepts_to_cases(concept)
        severities = {}
        for c in concept_cases:
            severities[c.severity] = severities.get(c.severity, 0) + 1
        
        severity_str = ", ".join([f"{k}: {v}" for k, v in sorted(severities.items())])
        
        print(f"  • {concept}")
        print(f"    Cases: {len(concept_cases)} | {severity_str}")
        
        # Show example case
        example = concept_cases[0]
        print(f"    Example: {example.case_id} - {example.symptom[:50]}...")
        print()


def example_severity_analysis():
    """Example 4: Severity-based filtering."""
    print("\n" + "="*70)
    print("EXAMPLE 4: Risk Assessment by Severity")
    print("="*70)
    
    # Load cases
    cases = CaseIngestor.load_cases("data/cases.csv")
    
    # Create embedder and retriever
    embedder = MockEmbedder(dimension=384)
    retriever = CaseRetriever(embedder, cases)
    
    # Create integration
    rag = RAGIntegration(retriever)
    
    # Analyze by severity
    severities = ["Critical", "High", "Medium"]
    
    print(f"\nNetSage Knowledge Base: Severity Distribution\n")
    
    for severity in severities:
        severity_cases = rag.match_severity_to_cases(severity)
        concepts = set(c.concept for c in severity_cases)
        
        print(f"  {severity.upper()} SEVERITY")
        print(f"  ├─ Cases: {len(severity_cases)}")
        print(f"  ├─ Concepts: {len(concepts)} ({', '.join(sorted(concepts))})")
        
        # Show examples
        examples = severity_cases[:2]
        for ex in examples:
            print(f"  ├─ {ex.case_id}: {ex.symptom[:50]}...")
        
        if len(severity_cases) > 2:
            print(f"  └─ +{len(severity_cases) - 2} more cases")
        
        print()


def example_rule_to_case_mapping():
    """Example 5: Map rules to relevant cases."""
    print("\n" + "="*70)
    print("EXAMPLE 5: Rule Checker Coverage Analysis")
    print("="*70)
    
    # Load cases
    cases = CaseIngestor.load_cases("data/cases.csv")
    
    # Create embedder and retriever
    embedder = MockEmbedder(dimension=384)
    retriever = CaseRetriever(embedder, cases)
    
    # Create integration
    rag = RAGIntegration(retriever)
    
    # Get mapping
    mapping = rag.get_rule_to_case_mapping()
    
    print(f"\nPhase 3 Rule Checker Coverage Analysis\n")
    
    rule_names = {
        "duplicate_ip_check": "Duplicate IP Detection",
        "wrong_subnet_mask_check": "Subnet Mask Validation",
        "gateway_mismatch_check": "Gateway IP Verification",
        "interface_down_check": "Interface Status Check",
        "missing_vlan_check": "VLAN Configuration",
        "missing_route_check": "Route Existence",
    }
    
    for rule_key, rule_name in rule_names.items():
        case_ids = mapping.get(rule_key, [])
        
        print(f"  {rule_name}")
        print(f"  └─ Detects: {len(case_ids)} cases")
        
        if case_ids:
            # Show example cases
            for case_id in case_ids[:2]:
                case = next(c for c in cases if c.case_id == case_id)
                print(f"     • {case.case_id}: {case.expected_fault[:45]}...")
            
            if len(case_ids) > 2:
                print(f"     • +{len(case_ids) - 2} more cases")
        
        print()


def main():
    """Run all examples."""
    print("\n" + "="*70)
    print("NetSage AI - PHASE 4 EXAMPLES")
    print("RAG Knowledge Base - Practical Usage")
    print("="*70)
    
    try:
        example_retrieve_by_query()
        example_retrieve_by_case()
        example_concept_analysis()
        example_severity_analysis()
        example_rule_to_case_mapping()
        
        print("\n" + "="*70)
        print("EXAMPLES COMPLETE")
        print("="*70)
        print("""
Phase 4 RAG System Successfully Demonstrated:
  ✓ Symptom-based case retrieval
  ✓ Similar case discovery
  ✓ Concept-based filtering
  ✓ Severity-based risk assessment
  ✓ Rule coverage analysis

Next Steps:
  • Phase 5: LLM Diagnosis Service - Use RAG results for LLM reasoning
  • Phase 6: Evidence Reconciliation - Compare AI vs rule results
  • Phase 7: Human Review Interface - Accept/edit/reject diagnoses

""")
        return 0
    
    except Exception as e:
        print(f"\n❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
