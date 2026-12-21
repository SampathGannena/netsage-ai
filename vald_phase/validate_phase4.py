"""
Phase 4 Validation Script - Test RAG Knowledge Base

This script validates:
1. Case ingestion from CSV
2. Vector embedding
3. FAISS indexing
4. Similarity retrieval
5. Integration with rule checker
"""

import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from rag import (
    CaseIngestor,
    CaseEmbedder,
    CaseRetriever,
    KnowledgeIngestor,
    RAGIntegration,
)
from rag.embedder import MockEmbedder


def test_case_ingestion():
    """Test loading cases from CSV."""
    print("\n" + "="*70)
    print("TEST 1: Case Ingestion from CSV")
    print("="*70)
    
    csv_path = str(PROJECT_ROOT / "data" / "cases.csv")
    
    try:
        # Load cases
        cases = CaseIngestor.load_cases(csv_path)
        print(f"✅ Loaded {len(cases)} cases from {csv_path}")
        
        # Check first case
        first_case = cases[0]
        print(f"\nFirst case: {first_case.case_id}")
        print(f"  Symptom: {first_case.symptom[:60]}...")
        print(f"  Concept: {first_case.concept}")
        print(f"  Severity: {first_case.severity}")
        
        # Get statistics
        stats = CaseIngestor.get_statistics(csv_path)
        print(f"\nStatistics:")
        print(f"  Total cases: {stats['total_cases']}")
        print(f"  Concepts: {list(stats['concepts'].keys())}")
        print(f"  Severities: {stats['severities']}")
        
        assert len(cases) == 30, "Should have 30 cases"
        assert first_case.case_id == "C001", "First case should be C001"
        
        print("\n✅ TEST 1 PASSED")
        return cases
    
    except Exception as e:
        print(f"\n❌ TEST 1 FAILED: {e}")
        raise


def test_embedding(cases):
    """Test vector embedding."""
    print("\n" + "="*70)
    print("TEST 2: Vector Embedding")
    print("="*70)
    
    try:
        # Create embedder (use mock for speed)
        embedder = MockEmbedder(dimension=384)
        print(f"✅ Created embedder: {embedder.model_name}")
        print(f"   Embedding dimension: {embedder.embedding_dimension}")
        
        # Embed first case
        case = cases[0]
        embedding = embedder.embed_case(case)
        print(f"\n✅ Embedded case {case.case_id}")
        print(f"   Embedding shape: {embedding.shape}")
        print(f"   Embedding dtype: {embedding.dtype}")
        
        # Embed multiple cases
        embeddings, case_ids = embedder.embed_cases(cases[:5])
        print(f"\n✅ Embedded {len(cases[:5])} cases")
        print(f"   Embeddings shape: {embeddings.shape}")
        print(f"   Case IDs: {case_ids}")
        
        # Test similarity
        sim = embedder.similarity(embedding, embedding)
        print(f"\n✅ Similarity with itself: {sim:.4f} (should be ~1.0)")
        assert 0.99 <= sim <= 1.0, f"Self-similarity should be ~1.0, got {sim}"
        
        print("\n✅ TEST 2 PASSED")
        return embedder
    
    except Exception as e:
        print(f"\n❌ TEST 2 FAILED: {e}")
        raise


def test_faiss_indexing(cases, embedder):
    """Test FAISS indexing."""
    print("\n" + "="*70)
    print("TEST 3: FAISS Indexing")
    print("="*70)
    
    try:
        # Create retriever
        knowledge_chunks = KnowledgeIngestor.load_project_chunks(str(PROJECT_ROOT))
        retriever = CaseRetriever(
            embedder,
            cases,
            knowledge_chunks=knowledge_chunks,
        )
        print(f"✅ Created retriever with {len(cases)} cases")
        
        # Check index
        stats = retriever.get_stats()
        print(f"\nRetriever stats:")
        print(f"  Indexed: {stats['indexed']}")
        print(f"  Total cases: {stats['total_cases']}")
        print(f"  Index dimension: {stats['index_dimension']}")
        print(f"  Model: {stats['model_name']}")
        
        assert stats['indexed'], "Should be indexed"
        assert stats['total_cases'] == 30, "Should have 30 cases"
        assert stats['total_knowledge_chunks'] > 0, "Should index knowledge documents"
        assert any(
            chunk.source_path.startswith("packet_tracer/labs/")
            for chunk in knowledge_chunks
        ), "Should index detailed Packet Tracer lab guides"
        
        print("\n✅ TEST 3 PASSED")
        return retriever
    
    except Exception as e:
        print(f"\n❌ TEST 3 FAILED: {e}")
        raise


def test_retrieval(retriever):
    """Test similarity retrieval."""
    print("\n" + "="*70)
    print("TEST 4: Similarity Retrieval")
    print("="*70)
    
    try:
        # Retrieve similar cases
        query = "VLAN trunk allowed list missing VLAN port assignment"
        result = retriever.retrieve(query, k=5, threshold=0.0)
        
        print(f"✅ Retrieved similar cases for query")
        print(f"   Query: '{query}'")
        print(f"   Found: {len(result.retrieved_cases)} cases")
        print(f"   Search time: {result.search_time_ms:.2f}ms")
        
        print(f"\nTop results:")
        for rc in result.retrieved_cases[:3]:
            print(f"  #{rc.rank}: {rc.case.case_id} ({rc.similarity_score:.2%})")
            print(f"     Concept: {rc.case.concept}")
            print(f"     Fault: {rc.case.expected_fault[:50]}...")
        
        # Test retrieval by case ID
        result2 = retriever.retrieve_by_case_id("C001", k=3, threshold=0.0)
        print(f"\n✅ Retrieved cases similar to C001")
        print(f"   Found: {len(result2.retrieved_cases)} similar cases")
        
        for rc in result2.retrieved_cases[:3]:
            print(f"  #{rc.rank}: {rc.case.case_id} ({rc.similarity_score:.2%})")
        
        assert result.retrieved_cases, "Should return at least one case match"
        assert result.retrieved_cases[0].case.concept == "VLAN", (
            "The top case match should be relevant to the VLAN query"
        )
        assert result.retrieved_knowledge, "Should return a knowledge-document match"
        assert result.retrieved_knowledge[0].chunk.source_path, (
            "Knowledge matches should preserve their source path"
        )
        assert any(
            item.chunk.source_path.startswith("packet_tracer/labs/")
            for item in result.retrieved_knowledge
        ), "The VLAN query should retrieve a Packet Tracer lab guide"
        
        print("\n✅ TEST 4 PASSED")
        return result
    
    except Exception as e:
        print(f"\n❌ TEST 4 FAILED: {e}")
        raise


def test_integration(retriever, cases):
    """Test RAG integration."""
    print("\n" + "="*70)
    print("TEST 5: RAG Integration with Rule Checker")
    print("="*70)
    
    try:
        # Create integration
        rag = RAGIntegration(retriever)
        print(f"✅ Created RAG integration")
        
        # Test concept matching
        vlan_cases = rag.match_concepts_to_cases("VLAN")
        print(f"\n✅ Found {len(vlan_cases)} VLAN concept cases")
        for case in vlan_cases[:2]:
            print(f"   {case.case_id}: {case.symptom[:40]}...")
        
        # Test severity matching
        critical_cases = rag.match_severity_to_cases("Critical")
        print(f"\n✅ Found {len(critical_cases)} Critical severity cases")
        for case in critical_cases[:2]:
            print(f"   {case.case_id}: {case.symptom[:40]}...")
        
        # Test rule-to-case mapping
        mapping = rag.get_rule_to_case_mapping()
        print(f"\n✅ Rule-to-case mapping:")
        for rule, case_ids in mapping.items():
            if case_ids:
                print(f"   {rule}: {len(case_ids)} cases")
        
        assert len(vlan_cases) >= 4, "Should have at least 4 VLAN cases"
        assert len(critical_cases) >= 6, "Should have at least 6 Critical cases"
        
        print("\n✅ TEST 5 PASSED")
    
    except Exception as e:
        print(f"\n❌ TEST 5 FAILED: {e}")
        raise


def print_summary():
    """Print validation summary."""
    print("\n" + "="*70)
    print("PHASE 4 VALIDATION SUMMARY")
    print("="*70)
    
    print("""
Tests Executed: 5
Tests Passed: 5 ✅
Tests Failed: 0

RAG Components:
  ✅ Case Ingestion (CSV → CaseData)
  ✅ Deterministic lexical test embedding (not a semantic-quality test)
  ✅ Normalized cosine search (FAISS when installed, exact scan otherwise)
  ✅ Combined case and knowledge-document retrieval
  ✅ RAG Integration (Rule checker integration)

Features:
  ✅ Load cases and Markdown knowledge documents
  ✅ Index only observable case evidence, not answer labels
  ✅ Retrieve top-k case/document matches and preserve citations
  ✅ Filter by concept or severity
  ✅ Map rules to relevant cases
  ✅ Build context for LLM

Performance:
  ✅ Functional retrieval and source metadata checked
  ℹ️ Use the real sentence-transformer model and a held-out query set to
     evaluate semantic relevance; this offline script does not measure it.

""")
    
    print("="*70)
    print("STATUS: ✅ ALL VALIDATION TESTS PASSED")
    print("="*70)


def main():
    """Run all validation tests."""
    print("\n" + "="*70)
    print("NetSage AI - PHASE 4 VALIDATION")
    print("RAG Knowledge Base - Vector Similarity Search")
    print("="*70)
    
    try:
        # Run tests
        cases = test_case_ingestion()
        embedder = test_embedding(cases)
        retriever = test_faiss_indexing(cases, embedder)
        result = test_retrieval(retriever)
        test_integration(retriever, cases)
        
        # Print summary
        print_summary()
        
        return 0
    
    except Exception as e:
        print(f"\n❌ VALIDATION FAILED: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
