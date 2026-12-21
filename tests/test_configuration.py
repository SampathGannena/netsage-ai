import json
import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import orchestrator
import rag.embedder as embedder_module
from ai.diagnoser import GroqLLMClient, MockLLMClient, StructuredDiagnoser
from rag.diagnosis_logging import DiagnosisRunLogger
from rag.embedder import get_embedder


def test_dotenv_loader_parses_comments_quotes_and_process_precedence(
    tmp_path, monkeypatch, capsys
):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# full-line comment",
                "",
                "UNQUOTED_VALUE=  value with spaces  ",
                "SINGLE_QUOTED='single value'",
                'DOUBLE_QUOTED="double value"',
                "PROCESS_OVERRIDE=from-file",
                "not-an-assignment",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("UNQUOTED_VALUE", raising=False)
    monkeypatch.delenv("SINGLE_QUOTED", raising=False)
    monkeypatch.delenv("DOUBLE_QUOTED", raising=False)
    monkeypatch.setenv("PROCESS_OVERRIDE", "from-process")

    orchestrator.load_dotenv_if_present(env_file)

    assert os.environ["UNQUOTED_VALUE"] == "value with spaces"
    assert os.environ["SINGLE_QUOTED"] == "single value"
    assert os.environ["DOUBLE_QUOTED"] == "double value"
    assert os.environ["PROCESS_OVERRIDE"] == "from-process"
    assert capsys.readouterr().out == ""


def test_dotenv_loader_silently_ignores_missing_file(tmp_path, monkeypatch):
    monkeypatch.delenv("MISSING_ENV_FILE_VALUE", raising=False)

    orchestrator.load_dotenv_if_present(tmp_path / ".missing.env")

    assert "MISSING_ENV_FILE_VALUE" not in os.environ


def test_dotenv_groq_config_routes_legacy_and_neutral_flags_without_network(
    tmp_path, monkeypatch, capsys
):
    for key in (
        "LLM_PROVIDER",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "LLM_MODEL",
        "OPENAI_API_KEY",
        "LLM_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_PROVIDER='groq'\n"
        'GROQ_API_KEY="test-only-not-a-real-key"\n'
        "LLM_MODEL='test-groq-model'\n",
        encoding="utf-8",
    )

    orchestrator.load_dotenv_if_present(env_file)

    legacy_flag_client = orchestrator._build_llm_client(
        use_openai=True,
        use_live_llm=False,
    )
    neutral_flag_client = orchestrator._build_llm_client(
        use_openai=False,
        use_live_llm=True,
    )
    assert isinstance(legacy_flag_client, GroqLLMClient)
    assert legacy_flag_client.model == "test-groq-model"
    assert isinstance(neutral_flag_client, GroqLLMClient)
    assert isinstance(
        orchestrator._build_llm_client(False, False),
        MockLLMClient,
    )
    assert capsys.readouterr().out == ""


def test_phase5_metadata_and_jsonl_use_resolved_live_provider_without_key(
    tmp_path, monkeypatch
):
    for key in (
        "LLM_PROVIDER",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "OPENAI_API_KEY",
        "LLM_API_KEY",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LLM_PROVIDER=groq\n"
        "GROQ_API_KEY=test-only-not-a-real-key\n"
        "GROQ_MODEL=diagnostic-model\n",
        encoding="utf-8",
    )
    orchestrator.load_dotenv_if_present(env_file)
    client = orchestrator._build_llm_client(True, False)
    diagnoser = StructuredDiagnoser(client)

    metadata = orchestrator._phase5_model_metadata(
        diagnoser,
        "custom-embedding-model",
        auto_accept=False,
    )
    auto_accepted_metadata = orchestrator._phase5_model_metadata(
        diagnoser,
        "custom-embedding-model",
        auto_accept=True,
    )
    log_path = tmp_path / "diagnosis_runs.jsonl"
    DiagnosisRunLogger(log_path).append(
        {"request_id": "test-request", **metadata}
    )
    serialized = log_path.read_text(encoding="utf-8")
    record = json.loads(serialized)

    assert record["llm_provider"] == "groq"
    assert record["llm_model"] == "diagnostic-model"
    assert record["embedding_model"] == "custom-embedding-model"
    assert record["is_mock_llm"] is False
    assert record["failure_analysis_eligible"] is True
    assert auto_accepted_metadata["failure_analysis_eligible"] is False
    assert "test-only-not-a-real-key" not in serialized


def test_embedder_honors_environment_override_and_default_fallback(
    monkeypatch,
):
    class RecordingEmbedder:
        DEFAULT_MODEL = "all-MiniLM-L6-v2"

        def __init__(self, model_name):
            self.model_name = model_name

    monkeypatch.setattr(embedder_module, "CaseEmbedder", RecordingEmbedder)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    assert get_embedder().model_name == "all-MiniLM-L6-v2"

    monkeypatch.setenv("EMBEDDING_MODEL", "custom/network-embedder")
    assert get_embedder().model_name == "custom/network-embedder"
    assert get_embedder(model_name="explicit-model").model_name == "explicit-model"

    monkeypatch.setenv("EMBEDDING_MODEL", "")
    assert get_embedder().model_name == "all-MiniLM-L6-v2"
