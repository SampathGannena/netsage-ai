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

    assert dev_lab_ids.isdisjoint(test_lab_ids)
    assert all(item["case_id"] in case_ids for item in dev + frozen_test)
    assert all(
        set(item["relevant_chunk_ids"]) <= chunk_ids
        for item in dev + frozen_test
    )
