import json
import sys
import warnings
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from ai.models import DiagnosisRequest
from ai.diagnoser import MockLLMClient, StructuredDiagnoser
from rag.embedder import MockEmbedder
from rag.evaluation import RetrievalEvaluationQuery, evaluate_retrieval
from rag.ingest import CaseIngestor
from rag.integration import RAGIntegration
from rag.knowledge import KnowledgeIngestor
from rag.models import CaseData, KnowledgeChunk, RetrievedKnowledge, RetrievalResult
from rag.bm25 import tokenize_network_text
from rag.retriever import CaseRetriever
from rag.reranker import CrossEncoderReranker
from rules.models import AllRulesResult, RuleCheckStatus, RuleResult


def make_case(case_id, symptom, expected_fault):
    return CaseData(
        case_id=case_id,
        symptom=symptom,
        topology_note="Switch to router",
        show_outputs="Observed interface and VLAN output",
        expected_fault=expected_fault,
        osi_layer="Layer 2",
        concept="VLAN",
        severity="High",
        expected_next_command="show vlan brief",
        expected_fix="Correct the VLAN membership",
    )


def test_real_cases_csv_accepts_additional_columns():
    cases = CaseIngestor.load_cases(str(PROJECT_ROOT / "data" / "cases.csv"))

    assert len(cases) == 30
    assert cases[0].case_id == "C001"
    assert cases[0].config_snippet
    assert cases[0].config_snippet in cases[0].to_embedding_text()
    assert cases[0].related_artifacts == [
        "data/knowledge/C001_VLAN_fault.pkt"
    ]


def test_embedding_text_excludes_answer_labels_and_mock_vectors_are_stable():
    first = make_case("C001", "VLAN port cannot reach gateway", "Wrong access VLAN")
    second = make_case("C002", "VLAN port cannot reach gateway", "Missing route")
    embedder = MockEmbedder()

    assert "Wrong access VLAN" not in first.to_embedding_text()
    assert np.array_equal(embedder.embed_case(first), embedder.embed_case(second))
    assert np.array_equal(
        embedder.embed_text("VLAN port cannot reach gateway"),
        MockEmbedder().embed_text("VLAN port cannot reach gateway"),
    )


def test_retrieval_ranks_matching_case_and_excludes_query_case():
    target = make_case("C001", "VLAN trunk allowed list omits VLAN 30", "Missing VLAN")
    unrelated = make_case("C002", "DHCP relay does not reach server", "Missing helper address")
    related = make_case("C003", "Trunk VLAN not allowed between switches", "Allowed VLAN missing")
    retriever = CaseRetriever(
        MockEmbedder(),
        [target, unrelated, related],
        use_faiss=False,
    )

    results = retriever.retrieve(
        "VLAN trunk allowed list missing VLAN",
        k=2,
        threshold=0.0,
    )
    leave_one_out = retriever.retrieve_by_case_id("C001", k=2)

    assert results.retrieved_cases[0].case.case_id in {"C001", "C003"}
    assert all(result.case.case_id != "C001" for result in leave_one_out.retrieved_cases)
    assert "Missing VLAN" not in leave_one_out.query_text


def test_rules_only_retrieval_excludes_active_case_and_lab_before_top_k():
    current = make_case("C001", "VLAN access port issue", "Wrong access VLAN")
    other = make_case("C002", "VLAN trunk issue", "Missing allowed VLAN")
    lab_chunk = KnowledgeChunk(
        chunk_id="active-lab",
        source_path="packet_tracer/labs/LAB-001.md",
        title="Active Lab",
        section="VLAN",
        content="Failed VLAN rule evidence about an access VLAN mismatch",
        case_id="LAB-001",
    )
    case_lab_chunk = KnowledgeChunk(
        chunk_id="case-lab",
        source_path="packet_tracer/labs/C001.md",
        title="Current Case Lab",
        section="VLAN",
        content="Current C001 case VLAN evidence",
        case_id="C001",
    )
    general_chunk = KnowledgeChunk(
        chunk_id="general-guide",
        source_path="vlan_guide.md",
        title="VLAN Guide",
        section="General",
        content="General VLAN troubleshooting checks and verification commands",
    )
    retriever = CaseRetriever(
        MockEmbedder(),
        [current, other],
        [lab_chunk, case_lab_chunk, general_chunk],
        use_faiss=False,
    )
    rules = AllRulesResult(
        case_id=current.case_id,
        total_rules=1,
        passed=0,
        failed=1,
        unknown=0,
        results=[
            RuleResult(
                rule_name="missing_vlan_check",
                status=RuleCheckStatus.FAIL,
                evidence="VLAN access VLAN mismatch observed",
            )
        ],
    )
    integration = RAGIntegration(retriever)

    result = integration.retrieve_similar_to_rules(
        rules,
        k=1,
        active_case=current,
        lab_ids={"LAB-001"},
    )
    rewritten_rules_result = RAGIntegration(
        retriever,
        query_rewrite=True,
    ).retrieve_similar_to_rules(
        rules,
        k=1,
        active_case=current,
        lab_ids={"LAB-001"},
    )
    context = integration.get_recommendation_context(
        rules,
        k=1,
        active_case=current,
        lab_ids={"LAB-001"},
    )
    backward_compatible_result = integration.retrieve_similar_to_rules(rules, k=3)

    assert result.retrieved_cases
    assert result.retrieved_cases[0].case.case_id == "C002"
    assert result.retrieved_knowledge
    assert result.retrieved_knowledge[0].chunk.chunk_id == "general-guide"
    assert all(item.case.case_id != "C001" for item in result.retrieved_cases)
    assert all(
        item.chunk.case_id != "LAB-001"
        for item in result.retrieved_knowledge
    )
    assert all(
        item["chunk"]["case_id"] != "LAB-001"
        for item in context["knowledge_sources"]
    )
    assert all(
        item.case.case_id != "C001"
        for item in backward_compatible_result.retrieved_cases
    )
    assert all(
        item.case.case_id != "C001"
        for item in rewritten_rules_result.retrieved_cases
    )
    assert all(
        item.chunk.case_id != "C001"
        for item in backward_compatible_result.retrieved_knowledge
    )
    assert all(
        item.chunk.case_id not in {"C001", "LAB-001"}
        for item in rewritten_rules_result.retrieved_knowledge
    )


def test_case_query_rewrite_keeps_original_and_deduplicates_focused_queries():
    case = make_case("C001", "same observed evidence", "Expected fault")
    case.show_outputs = "same observed evidence"
    case.config_snippet = " SAME OBSERVED EVIDENCE "
    rules = AllRulesResult(
        case_id="C001",
        total_rules=2,
        passed=0,
        failed=1,
        unknown=1,
        results=[
            RuleResult(
                rule_name="missing_vlan_check",
                status=RuleCheckStatus.FAIL,
                evidence="same observed evidence",
            ),
            RuleResult(
                rule_name="missing_route_check",
                status=RuleCheckStatus.UNKNOWN,
                evidence="Do not include unknown checks as failure queries.",
            ),
        ],
    )
    retriever = CaseRetriever(MockEmbedder())
    baseline = RAGIntegration(retriever, query_rewrite=False)
    rewritten = RAGIntegration(retriever, query_rewrite=True)

    assert RAGIntegration(retriever).query_rewrite is False
    original_query = (
        f"{case.to_embedding_text()}\n"
        "missing_vlan_check: same observed evidence"
    )
    queries = rewritten.build_queries_for_case(case, rules)

    assert baseline.build_queries_for_case(case, rules) == [original_query]
    assert queries[0] == original_query
    assert queries.count("same observed evidence") == 1
    assert "missing_vlan_check: same observed evidence" in queries
    assert not any("missing_route_check" in query for query in queries)
    assert "Expected fault" not in "\n".join(queries)
    normalized_queries = [" ".join(query.split()).casefold() for query in queries]
    assert len(normalized_queries) == len(set(normalized_queries))


def test_rewritten_case_retrieval_excludes_active_case_and_lab_for_every_query():
    current = make_case("C001", "needle marker route", "Active fault")
    other = make_case("C002", "needle marker route fallback", "Other fault")
    active_case_chunk = KnowledgeChunk(
        chunk_id="active-case-lab",
        source_path="packet_tracer/labs/C001.md",
        title="Active case lab",
        section="VLAN",
        content="needle marker route",
        case_id="C001",
    )
    active_lab_chunk = KnowledgeChunk(
        chunk_id="active-lab",
        source_path="packet_tracer/labs/LAB-001.md",
        title="Active lab",
        section="VLAN",
        content="needle marker route",
        case_id="LAB-001",
    )
    general_chunk = KnowledgeChunk(
        chunk_id="general-guide",
        source_path="vlan_guide.md",
        title="VLAN Guide",
        section="General",
        content="General VLAN troubleshooting checks and verification commands",
    )
    rules = AllRulesResult(
        case_id=current.case_id,
        total_rules=1,
        passed=0,
        failed=1,
        unknown=0,
        results=[
            RuleResult(
                rule_name="missing_vlan_check",
                status=RuleCheckStatus.FAIL,
                evidence="needle marker route",
            )
        ],
    )

    for use_faiss in (False, True):
        for search_mode in ("vector", "bm25", "hybrid"):
            retriever = CaseRetriever(
                MockEmbedder(),
                [current, other],
                [active_case_chunk, active_lab_chunk, general_chunk],
                use_faiss=use_faiss,
                search_mode=search_mode,
            )
            result = RAGIntegration(
                retriever,
                query_rewrite=True,
            ).retrieve_for_case(
                current,
                rules,
                k=1,
                lab_ids={"LAB-001"},
            )

            assert result.retrieved_cases
            assert result.retrieved_knowledge
            assert all(
                item.case.case_id != "C001"
                for item in result.retrieved_cases
            )
            assert all(
                item.chunk.case_id not in {"C001", "LAB-001"}
                for item in result.retrieved_knowledge
            )


def test_ad_hoc_dev_queries_d5_to_d30_are_unchanged_by_case_query_rewrite():
    dataset = json.loads(
        (PROJECT_ROOT / "data" / "retrieval_eval.json").read_text(
            encoding="utf-8"
        )
    )
    ad_hoc_queries = [
        item
        for item in dataset["dev"]
        if 5 <= int(item["query_id"][1:].split("-")[0]) <= 30
    ]
    cases = CaseIngestor.load_cases(str(PROJECT_ROOT / "data" / "cases.csv"))
    chunks = KnowledgeIngestor.load_project_chunks(str(PROJECT_ROOT))
    retriever = CaseRetriever(
        MockEmbedder(),
        cases,
        chunks,
        use_faiss=False,
        search_mode="hybrid",
    )
    baseline = RAGIntegration(retriever, query_rewrite=False)
    rewritten = RAGIntegration(retriever, query_rewrite=True)

    assert len(ad_hoc_queries) == 26
    for item in ad_hoc_queries:
        exclude_ids = (
            {item["case_id"]} if item.get("case_id") is not None else set()
        )
        before = baseline.retrieve_ad_hoc(
            item["query_text"],
            k=5,
            exclude_ids=exclude_ids,
        )
        after = rewritten.retrieve_ad_hoc(
            item["query_text"],
            k=5,
            exclude_ids=exclude_ids,
        )

        assert [
            (match.case.case_id, match.similarity_score)
            for match in before.retrieved_cases
        ] == [
            (match.case.case_id, match.similarity_score)
            for match in after.retrieved_cases
        ]
        assert [
            (match.chunk.chunk_id, match.similarity_score)
            for match in before.retrieved_knowledge
        ] == [
            (match.chunk.chunk_id, match.similarity_score)
            for match in after.retrieved_knowledge
        ]


def test_markdown_chunks_are_bounded_and_retrieval_preserves_citations():
    source = KnowledgeChunk(
        chunk_id="abc123",
        source_path="vlan_guide.md",
        title="VLAN Guide",
        section="Trunk Ports",
        content="Verify the allowed VLAN list on both trunk endpoints.",
    )
    retriever = CaseRetriever(
        MockEmbedder(),
        knowledge_chunks=[source],
        use_faiss=False,
    )

    result = retriever.retrieve("check trunk allowed VLAN list", k=1)
    serialized = result.to_dict()["knowledge_results"][0]["chunk"]

    assert serialized["source_path"] == "vlan_guide.md"
    assert serialized["section"] == "Trunk Ports"


def test_markdown_ingestion_splits_long_sections_and_keeps_source():
    chunks = KnowledgeIngestor.load_chunks(
        str(PROJECT_ROOT / "data" / "knowledge"),
        max_chars=500,
    )

    assert chunks
    assert all(len(chunk.content) <= 500 for chunk in chunks)
    assert {chunk.source_path for chunk in chunks} >= {
        "dhcp_troubleshooting.md",
        "vlan_configuration.md",
    }


def test_project_ingestion_includes_labs_and_links_packet_tracer_artifacts():
    chunks = KnowledgeIngestor.load_project_chunks(str(PROJECT_ROOT))
    lab_chunks = [
        chunk
        for chunk in chunks
        if chunk.source_path.startswith("packet_tracer/labs/")
    ]
    c001_chunks = [
        chunk for chunk in lab_chunks if "C001" in chunk.source_path
    ]

    assert lab_chunks
    assert c001_chunks
    assert all(
        "data/knowledge/C001_VLAN_fault.pkt" in chunk.related_artifacts
        for chunk in c001_chunks
    )
    assert all(chunk.case_id == "C001" for chunk in c001_chunks)
    assert all(len(chunk.content) <= 1200 for chunk in chunks)


def test_vlan_lab_search_returns_the_matching_packet_tracer_guide():
    chunks = KnowledgeIngestor.load_project_chunks(str(PROJECT_ROOT))
    retriever = CaseRetriever(
        MockEmbedder(),
        knowledge_chunks=chunks,
        use_faiss=False,
    )

    result = retriever.retrieve(
        "C001 VLAN access port is in default VLAN 1 instead of VLAN 10",
        k=5,
    )

    assert result.retrieved_knowledge
    assert result.retrieved_knowledge[0].chunk.source_path == (
        "packet_tracer/labs/C001_VLAN_Access_Port_Mismatch.md"
    )
    assert "data/knowledge/C001_VLAN_fault.pkt" in (
        result.retrieved_knowledge[0].chunk.related_artifacts
    )
    assert "Packet Tracer artifacts (not parsed)" in str(result)

    leave_one_out = retriever.retrieve(
        "C001 VLAN access port is in default VLAN 1 instead of VLAN 10",
        k=20,
        exclude_ids={"C001"},
    )
    assert all(
        item.chunk.case_id != "C001"
        for item in leave_one_out.retrieved_knowledge
    )


def test_network_tokenizer_preserves_addresses_interfaces_and_acl_numbers():
    tokens = tokenize_network_text(
        "ACL 150 blocks 192.168.100.0/24 on Gi0/1.50; check "
        "GigabitEthernet 0/0 and VLAN 100."
    )

    assert "192.168.100.0/24" in tokens
    assert "gi0/1.50" in tokens
    assert "gigabitethernet0/0" in tokens
    assert "vlan100" in tokens
    assert "acl150" in tokens
    assert "150" in tokens


def test_rrf_uses_k_60_and_rewards_consensus():
    fused = CaseRetriever._reciprocal_rank_fusion(
        [(0, 0.9), (1, 0.8), (2, 0.7)],
        [(1, 0.9), (2, 0.8), (0, 0.7)],
        limit=3,
    )

    assert fused[0][0] == 1
    assert np.isclose(fused[0][1], (1 / 62) + (1 / 61))


def test_retrieve_many_fuses_rankings_with_rrf_and_repeats_exclusions(monkeypatch):
    chunks = [
        KnowledgeChunk(
            chunk_id=chunk_id,
            source_path="guide.md",
            title=chunk_id,
            section="Shared",
            content=chunk_id,
        )
        for chunk_id in ("A", "B", "C")
    ]
    chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    retriever = CaseRetriever(
        MockEmbedder(),
        knowledge_chunks=chunks,
        use_faiss=False,
        search_mode="vector",
    )
    ranks = {
        "query one": ("A", "B", "C"),
        "query two": ("B", "A", "C"),
        "query three": ("B", "C", "A"),
    }
    calls = []

    def retrieve_stub(query_text, k, threshold, exclude_ids):
        calls.append((query_text, set(exclude_ids or set()), k))
        matches = [
            RetrievedKnowledge(chunk_by_id[chunk_id], 1.0, rank)
            for rank, chunk_id in enumerate(ranks[query_text][:k], 1)
        ]
        return RetrievalResult(
            query_case_id="QUERY",
            query_text=query_text,
            retrieved_cases=[],
            total_retrieved=len(matches),
            retrieved_knowledge=matches,
        )

    monkeypatch.setattr(retriever, "retrieve", retrieve_stub)
    result = retriever.retrieve_many(
        list(ranks),
        k=1,
        exclude_ids={"C001", "LAB-001"},
    )

    assert result.retrieved_knowledge[0].chunk.chunk_id == "B"
    assert calls == [
        (query, {"C001", "LAB-001"}, 60) for query in ranks
    ]


def test_all_retrieval_modes_exclude_active_case_and_lab_before_top_k():
    active_case = make_case("C001", "needle marker route", "Active fault")
    other_case = make_case("C002", "needle marker fallback", "Other fault")
    active_lab_chunk = KnowledgeChunk(
        chunk_id="active-lab",
        source_path="lab.md",
        title="Active lab",
        section="Needle",
        content="needle marker route",
        case_id="C001",
    )
    remaining_chunk = KnowledgeChunk(
        chunk_id="remaining-guide",
        source_path="guide.md",
        title="Guide",
        section="Needle",
        content="needle marker fallback",
    )

    for use_faiss in (False, True):
        for search_mode in ("vector", "bm25", "hybrid"):
            retriever = CaseRetriever(
                MockEmbedder(),
                [active_case, other_case],
                [active_lab_chunk, remaining_chunk],
                use_faiss=use_faiss,
                search_mode=search_mode,
            )
            result = retriever.retrieve(
                "needle marker route",
                k=1,
                exclude_ids={"C001"},
            )

            assert result.retrieved_cases[0].case.case_id == "C002"
            assert result.retrieved_knowledge[0].chunk.chunk_id == "remaining-guide"


def test_reranker_receives_only_exclusion_filtered_hybrid_pool():
    current = make_case("C001", "VLAN access port issue", "Wrong access VLAN")
    chunks = [
        KnowledgeChunk(
            chunk_id="active-case-chunk",
            source_path="case.md",
            title="Active case",
            section="VLAN",
            content="Must not reach the cross encoder",
            case_id="C001",
        ),
        KnowledgeChunk(
            chunk_id="active-lab-chunk",
            source_path="lab.md",
            title="Active lab",
            section="VLAN",
            content="Must not reach the cross encoder",
            case_id="LAB-001",
        ),
    ]
    chunks.extend(
        KnowledgeChunk(
            chunk_id=f"guide-{index}",
            source_path="guide.md",
            title=f"Guide {index}",
            section="VLAN",
            content=f"Networking verification command {index}",
        )
        for index in range(35)
    )
    rules = AllRulesResult(
        case_id=current.case_id,
        total_rules=0,
        passed=0,
        failed=0,
        unknown=0,
        results=[],
    )

    class SpyReranker:
        max_length = 128

        def __init__(self):
            self.query_text = None
            self.passages = []

        def score(self, query_text, passages):
            self.query_text = query_text
            self.passages = list(passages)
            return [float(index) for index in range(len(passages))], 0, 1.0

        def warm_up(self):
            pass

    for use_faiss in (False, True):
        retriever = CaseRetriever(
            MockEmbedder(),
            [current],
            chunks,
            use_faiss=use_faiss,
            search_mode="hybrid",
        )
        reranker = SpyReranker()
        integration = RAGIntegration(
            retriever,
            rerank=True,
            reranker=reranker,
        )
        result = integration.retrieve_for_case(
            current,
            rules,
            k=5,
            lab_ids={"LAB-001"},
        )

        assert integration.rerank_enabled
        assert reranker.query_text == current.to_embedding_text()
        assert len(reranker.passages) == 30
        assert any(
            passage.startswith("Guide ")
            and "\nVLAN\nNetworking verification command " in passage
            for passage in reranker.passages
        )
        assert all(
            "Must not reach the cross encoder" not in passage
            for passage in reranker.passages
        )
        assert all(
            match.chunk.case_id not in {"C001", "LAB-001"}
            for match in result.retrieved_knowledge
        )


def test_cross_encoder_reports_pairs_over_maximum_input_length():
    class Tokenizer:
        model_max_length = 128

        def __call__(self, query, passage, **kwargs):
            token_count = len(query.split()) + len(passage.split())
            return {"input_ids": list(range(token_count))}

    class Model:
        max_length = 4
        tokenizer = Tokenizer()

        def predict(self, pairs, **kwargs):
            return np.zeros(len(pairs))

    reranker = CrossEncoderReranker(model=Model())
    scores, over_limit_count, _ = reranker.score(
        "short query",
        ["short passage", "a passage with several more tokens"],
    )

    assert len(scores) == 2
    assert over_limit_count == 1


def test_reranker_load_failure_warns_and_falls_back_to_hybrid(monkeypatch):
    def fail_loading(self, model=None):
        raise OSError("model unavailable")

    monkeypatch.setattr(CrossEncoderReranker, "__init__", fail_loading)
    retriever = CaseRetriever(
        MockEmbedder(),
        knowledge_chunks=[],
        use_faiss=False,
        search_mode="hybrid",
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        integration = RAGIntegration(retriever, rerank=True)

    assert not integration.rerank_enabled
    assert integration.reranker is None
    assert any("falling back to hybrid" in str(item.message) for item in caught)


def test_diagnosis_request_accepts_symptom_without_topology_or_cli_output():
    request = DiagnosisRequest(
        symptom="Users cannot reach the server",
        topology_note="",
        show_outputs="",
    )

    assert request.symptom


def test_rule_aware_retrieval_and_diagnosis_prompt_include_cited_knowledge():
    current = make_case(
        "C001",
        "Host in VLAN 10 cannot reach VLAN 20",
        "Access port is assigned to the wrong VLAN",
    )
    guide = KnowledgeChunk(
        chunk_id="guide-1",
        source_path="vlan_configuration.md",
        title="VLAN Configuration",
        section="Access Port Not in VLAN",
        content="Check switchport access VLAN membership: ```show vlan brief```.",
    )
    retriever = CaseRetriever(
        MockEmbedder(),
        [current],
        knowledge_chunks=[guide],
        use_faiss=False,
    )
    rules = AllRulesResult(
        case_id=current.case_id,
        total_rules=1,
        passed=0,
        failed=1,
        unknown=0,
        results=[
            RuleResult(
                rule_name="missing_vlan_check",
                status=RuleCheckStatus.FAIL,
                evidence="The access port VLAN does not match the intended VLAN.",
            )
        ],
    )
    retrieval = RAGIntegration(retriever).retrieve_for_case(current, rules)
    diagnoser = StructuredDiagnoser(MockLLMClient())

    prompt = diagnoser.build_prompt(current, retrieval, rules)
    diagnosis = diagnoser.diagnose(current, retrieval, rules)

    assert "vlan_configuration.md" in prompt
    assert "Access Port Not in VLAN" in prompt
    assert any("vlan_configuration.md" in item for item in diagnosis.evidence)
    assert diagnosis.requires_human_review is True


def test_mock_diagnoser_uses_knowledge_when_rules_are_unknown():
    current = make_case(
        "C001",
        "Host on VLAN 10 cannot reach VLAN 20",
        "Wrong access VLAN",
    )
    guide = KnowledgeChunk(
        chunk_id="guide-1",
        source_path="vlan_configuration.md",
        title="VLAN Configuration",
        section="Access Port Not in VLAN",
        content="Verify the access-port VLAN using `show interfaces switchport`.",
    )
    retriever = CaseRetriever(
        MockEmbedder(),
        [current],
        knowledge_chunks=[guide],
        use_faiss=False,
    )
    rules = AllRulesResult(
        case_id=current.case_id,
        total_rules=1,
        passed=0,
        failed=0,
        unknown=1,
        results=[
            RuleResult(
                rule_name="missing_vlan_check",
                status=RuleCheckStatus.UNKNOWN,
                evidence="Insufficient command output.",
            )
        ],
    )
    retrieval = RAGIntegration(retriever).retrieve_for_case(current, rules)

    diagnosis = StructuredDiagnoser(MockLLMClient()).diagnose(
        current,
        retrieval,
        rules,
    )

    assert diagnosis.concept == "VLAN"
    assert diagnosis.severity == "Medium"
    assert "retrieved guidance" in diagnosis.root_cause
    assert any("vlan_configuration.md" in item for item in diagnosis.evidence)


def test_retrieval_evaluator_reports_recall_and_mrr_by_corpus():
    case = make_case("C001", "VLAN trunk allowed list is missing VLAN 30", "Missing VLAN")
    chunk = KnowledgeChunk(
        chunk_id="vlan-guide-chunk",
        source_path="vlan.md",
        title="VLAN",
        section="Trunks",
        content="A trunk allowed VLAN list controls which VLANs cross the link.",
    )
    retriever = CaseRetriever(
        MockEmbedder(),
        [case],
        knowledge_chunks=[chunk],
        use_faiss=False,
    )

    metrics = evaluate_retrieval(
        retriever,
        [
            RetrievalEvaluationQuery(
                query_text="VLAN trunk allowed list missing VLAN",
                relevant_case_ids={"C001"},
                relevant_chunk_ids={"vlan-guide-chunk"},
                exclude_case_ids=set(),
            )
        ],
        k=1,
    )

    assert metrics["case_recall_at_k"] == 1.0
    assert metrics["case_hit_at_k"] == 1.0
    assert metrics["case_mrr"] == 1.0
    assert metrics["knowledge_recall_at_k"] == 1.0
    assert metrics["knowledge_hit_at_k"] == 1.0
    assert metrics["knowledge_mrr"] == 1.0


def test_retrieval_evaluator_separates_chunk_recall_from_query_hit_rate():
    chunks = [
        KnowledgeChunk(
            chunk_id=f"relevant-{index}",
            source_path="guide.md",
            title="Network Guide",
            section="Shared Evidence",
            content="shared network evidence",
        )
        for index in range(3)
    ]
    retriever = CaseRetriever(
        MockEmbedder(),
        knowledge_chunks=chunks,
        use_faiss=False,
        search_mode="vector",
    )

    metrics = evaluate_retrieval(
        retriever,
        [
            RetrievalEvaluationQuery(
                query_text="shared network evidence",
                relevant_chunk_ids={chunk.chunk_id for chunk in chunks},
            )
        ],
        k=2,
    )

    assert np.isclose(metrics["knowledge_recall_at_k"], 2 / 3)
    assert metrics["knowledge_hit_at_k"] == 1.0
    source_metrics = metrics["knowledge_per_source"]["guide.md"]
    assert np.isclose(source_metrics["recall_at_k"], 2 / 3)
    assert source_metrics["hit_at_k"] == 1.0
    assert source_metrics["mrr"] == 1.0
    assert source_metrics["labeled_chunk_count"] == 3.0
    assert source_metrics["found_chunk_count"] == 2.0


def test_saved_index_round_trips_and_checks_embedding_model(tmp_path):
    case = make_case("C001", "VLAN trunk does not allow VLAN 30", "Missing VLAN")
    embedder = MockEmbedder()
    retriever = CaseRetriever(embedder, [case], use_faiss=False)
    retriever.save(str(tmp_path))

    loaded = CaseRetriever.load(str(tmp_path), MockEmbedder())
    results = loaded.retrieve("VLAN trunk missing allowed VLAN", k=1)

    assert retriever.search_mode == "hybrid"
    assert loaded.search_mode == "hybrid"
    assert results.retrieved_cases[0].case.case_id == "C001"

    metadata_path = tmp_path / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata.pop("search_mode")
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    legacy_loaded = CaseRetriever.load(str(tmp_path), MockEmbedder())
    assert legacy_loaded.search_mode == "hybrid"

    with np.testing.assert_raises_regex(ValueError, "Embedding model mismatch"):
        CaseRetriever.load(str(tmp_path), MockEmbedder(model_name="different", dimension=384))
