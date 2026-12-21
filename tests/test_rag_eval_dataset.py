import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from rag.ingest import CaseIngestor
from rag.knowledge import KnowledgeIngestor


def test_approved_retrieval_labels_reference_existing_chunks_and_disjoint_labs():
    dataset = json.loads(
        (PROJECT_ROOT / "data" / "retrieval_eval.json").read_text(encoding="utf-8")
    )
    dev = dataset["dev"]
    frozen_test = dataset["frozen_test"]
    dev_lab_ids = {item["lab_id"] for item in dev if item["lab_id"]}
    test_lab_ids = {item["lab_id"] for item in frozen_test if item["lab_id"]}

    chunks = KnowledgeIngestor.load_project_chunks(str(PROJECT_ROOT))
    chunk_ids = {chunk.chunk_id for chunk in chunks}
    case_ids = {
        case.case_id
        for case in CaseIngestor.load_cases(str(PROJECT_ROOT / "data" / "cases.csv"))
    }
    all_queries = dev + frozen_test

    assert dev_lab_ids.isdisjoint(test_lab_ids)
    assert all(
        item["case_id"] is None or item["case_id"] in case_ids
        for item in all_queries
    )
    assert all(item["case_id"] != "C009" for item in all_queries)
    assert all(
        set(item["relevant_chunk_ids"]) <= chunk_ids
        for item in all_queries
    )


def test_c021_and_c029_retrieval_labels_are_locked_to_dev():
    dataset = json.loads(
        (PROJECT_ROOT / "data" / "retrieval_eval.json").read_text(encoding="utf-8")
    )
    dev_by_id = {item["query_id"]: item for item in dataset["dev"]}
    frozen_test = dataset["frozen_test"]

    assert all(f"D{query_id}" in dev_by_id for query_id in range(17, 31))
    assert all(
        dev_by_id[f"D{query_id}"]["case_id"] is None
        for query_id in range(17, 31)
    )
    assert all(
        dev_by_id[f"D{query_id}"]["lab_id"]
        == ("C021" if query_id <= 23 else "C029")
        for query_id in range(17, 31)
    )
    assert not any(item["lab_id"] in {"C021", "C029"} for item in frozen_test)
