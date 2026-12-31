"""Offline tests for the Oracle AI modules."""

import json
import io
import socket
import sys
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


class FakeRAG:
    def retrieve_context(self, query, top_k=5):
        return []


class FakeLLM:
    def __init__(self):
        self.security_inputs = {}

    def analyze_query(self, sql_text, plan, metrics, context=""):
        return {
            "resume": "Analyse simulée",
            "bottlenecks": [],
            "optimisations": [],
            "recommendations": [],
        }

    def assess_security(self, config_data, config_type, context=""):
        self.security_inputs.setdefault(config_type, []).append(config_data)
        return {
            "score_securite": 80,
            "niveau_risque": "faible",
            "risques": [],
            "points_positifs": [],
        }

    def detect_anomaly(self, log_entry, historical_context="", rag_context=""):
        return {
            "classification": "normal",
            "confiance": 90,
            "type_anomalie": None,
            "severite": 1,
        }

    def guide_recovery(self, scenario, details, context=""):
        return "Procédure simulée"


class FakeOracle:
    connection = None

    def get_slow_queries(self, min_elapsed_sec=1.0, limit=20):
        return pd.DataFrame(
            [
                {
                    "SQL_ID": "slow_001",
                    "SQL_TEXT": "SELECT employee_id FROM employees",
                    "TOTAL_ELAPSED_SEC": 2.0,
                    "EXECUTIONS": 2,
                    "AVG_ELAPSED_SEC": 1.0,
                    "BUFFER_GETS": 10,
                    "DISK_READS": 1,
                }
            ]
        )


class FakeEmbeddings:
    def __init__(self):
        self.encoded = []

    def encode(self, texts, normalize_embeddings=False):
        self.encoded.append(list(texts))
        return np.array([[float(len(text)), 1.0] for text in texts])


class MemoryCollection:
    def __init__(self):
        self.records = {}
        self.metadata = {}
        self.query_distance = 0.1

    def count(self):
        return len(self.records)

    def upsert(self, documents, embeddings, metadatas, ids):
        for document, embedding, metadata, doc_id in zip(
            documents, embeddings, metadatas, ids
        ):
            self.records[doc_id] = (document, embedding, metadata)

    def get(self, include):
        return {
            "ids": list(self.records),
            "metadatas": [record[2] for record in self.records.values()],
        }

    def delete(self, ids):
        for doc_id in ids:
            self.records.pop(doc_id, None)

    def modify(self, metadata):
        self.metadata = metadata

    def query(self, query_embeddings, n_results):
        records = list(self.records.values())[:n_results]
        return {
            "documents": [[record[0] for record in records]],
            "metadatas": [[record[2] for record in records]],
            "distances": [[self.query_distance for _ in records]],
        }


@pytest.fixture
def fake_components():
    return FakeLLM(), FakeRAG()


def test_mock_oracle_connection():
    from mock_oracle import MockOracle

    oracle = MockOracle()
    assert oracle.connect() is True
    oracle.disconnect()
    assert oracle.connected is False


def test_mock_oracle_output_supports_windows_cp1252():
    from mock_oracle import MockOracle

    buffer = io.BytesIO()
    cp1252_stdout = io.TextIOWrapper(buffer, encoding="cp1252")
    with redirect_stdout(cp1252_stdout):
        oracle = MockOracle()
        assert oracle.connect() is True
        oracle.get_audit_logs(limit=1)
        oracle.disconnect()
    cp1252_stdout.flush()


def test_oracle_connector_fetches_only_password_profile_limits(monkeypatch):
    from oracle_connector import OracleConnector

    connector = OracleConnector(user="demo", password="not-used")
    captured = {}
    monkeypatch.setattr(
        connector,
        "execute_query",
        lambda query: captured.update({"query": query}) or pd.DataFrame(),
    )

    connector.get_password_profiles()

    assert "FROM DBA_PROFILES" in captured["query"]
    assert "RESOURCE_TYPE = 'PASSWORD'" in captured["query"]
    assert "DBA_USERS" in captured["query"]


def test_data_extraction_writes_only_to_temporary_directory(tmp_path):
    from data_extractor import OracleDataExtractor

    export_dir = tmp_path / "exports"
    extractor = OracleDataExtractor(use_mock=True, export_dir=export_dir)

    assert extractor.extract_all() is True
    assert (export_dir / "audit_logs.csv").is_file()
    assert (export_dir / "sql_stats.csv").is_file()
    assert (export_dir / "extraction_metadata.json").is_file()
    assert (export_dir / "security_config_profiles.csv").is_file()

    metadata = json.loads((export_dir / "extraction_metadata.json").read_text())
    assert metadata["extraction_mode"] == "mock"
    profiles = pd.read_csv(export_dir / "security_config_profiles.csv")
    assert {"PROFILE", "RESOURCE_NAME", "LIMIT"} <= set(profiles.columns)


def test_quick_mock_extraction_does_not_probe_real_oracle(monkeypatch):
    import data_extractor

    calls = []

    class StubExtractor:
        def __init__(self, force_mode=None):
            calls.append(force_mode)

        def extract_all(self):
            return True

    monkeypatch.setattr(data_extractor, "OracleDataExtractor", StubExtractor)
    monkeypatch.setattr(
        sys,
        "argv",
        ["data_extractor.py", "--quick", "--mode", "mock"],
    )

    data_extractor.main()

    assert calls == ["mock"]


def test_rag_loads_and_retrieves_from_temporary_documents(tmp_path):
    from rag_setup import OracleRAGSystem

    documents_dir = tmp_path / "documents"
    documents_dir.mkdir()
    (documents_dir / "oracle_indexes.txt").write_text(
        "Index Oracle\n\nUn index B-tree accélère certaines recherches.",
        encoding="utf-8",
    )
    collection = MemoryCollection()
    embedding_model = FakeEmbeddings()
    rag = OracleRAGSystem(
        persist_directory=tmp_path / "chroma",
        collection=collection,
        embedding_model=embedding_model,
    )

    assert rag.load_documents(documents_dir) == 1
    results = rag.retrieve_context("index B-tree", top_k=1)

    assert len(results) == 1
    assert results[0]["metadata"]["source"] == "oracle_indexes.txt"
    assert embedding_model.encoded[-1][0].startswith("query: ")
    assert rag.format_sources(results) == ["oracle_indexes.txt (chunk 1)"]


def test_rag_creates_missing_collection_with_real_chromadb(
    tmp_path, monkeypatch
):
    import chromadb
    from chromadb.config import Settings

    import rag_setup
    from rag_setup import OracleRAGSystem

    documents_dir = tmp_path / "documents"
    documents_dir.mkdir()
    monkeypatch.setattr(rag_setup, "DOCUMENTS_DIR", documents_dir)
    persist_directory = tmp_path / "chroma"
    client = chromadb.PersistentClient(
        path=str(persist_directory),
        settings=Settings(anonymized_telemetry=False, allow_reset=True),
    )
    with pytest.raises(ValueError, match="does not exist"):
        client.get_collection("oracle_knowledge")

    try:
        rag = OracleRAGSystem(
            persist_directory=persist_directory,
            client=client,
            embedding_model=FakeEmbeddings(),
        )

        assert rag.collection.name == "oracle_knowledge"
        assert client.get_collection("oracle_knowledge").name == "oracle_knowledge"
    finally:
        client._system.stop()


def test_rag_does_not_hide_unrelated_collection_value_error(tmp_path):
    from rag_setup import OracleRAGSystem

    class BrokenClient:
        def get_collection(self, name):
            raise ValueError("invalid collection configuration")

        def create_collection(self, name, metadata):
            pytest.fail("Should not create a collection for unrelated errors")

    with pytest.raises(ValueError, match="invalid collection configuration"):
        OracleRAGSystem(
            persist_directory=tmp_path / "chroma",
            client=BrokenClient(),
            embedding_model=FakeEmbeddings(),
        )


@pytest.mark.parametrize(
    ("question", "score_position", "expected_result_count"),
    [
        ("Comment optimiser un index B-tree Oracle ?", "above", 1),
        ("Quels avantages offre un index Oracle ?", "at", 1),
        ("Quelle est la recette d'une tarte aux pommes ?", "below", 0),
    ],
)
def test_rag_relevance_threshold_accepts_or_rejects_context(
    tmp_path, question, score_position, expected_result_count
):
    from rag_setup import OracleRAGSystem

    collection = MemoryCollection()
    threshold = OracleRAGSystem.MIN_RELEVANCE_SCORE
    if score_position == "above":
        score = threshold + (1 - threshold) / 2
    elif score_position == "at":
        score = threshold
    else:
        score = threshold / 2
    collection.query_distance = 2 * (1 - score)
    collection.upsert(
        documents=["Un index B-tree accélère certaines recherches Oracle."],
        embeddings=[[1.0, 0.0]],
        metadatas=[{"source": "oracle_indexes.txt", "chunk_index": 0}],
        ids=["oracle-indexes"],
    )
    rag = OracleRAGSystem(
        persist_directory=tmp_path / "chroma",
        collection=collection,
        embedding_model=FakeEmbeddings(),
    )

    results = rag.retrieve_context(question, top_k=1)

    assert len(results) == expected_result_count
    if not results:
        from llm_engine import LLMEngine

        assert LLMEngine(client=object()).chat(question, []) == (
            "Je ne sais pas : le contexte documentaire ne suffit pas pour répondre."
        )


@pytest.mark.parametrize(
    ("provider", "key_name", "module_name", "client_class_name"),
    [
        ("openai", "OPENAI_API_KEY", "openai", "OpenAI"),
        ("groq", "GROQ_API_KEY", "groq", "Groq"),
        ("claude", "ANTHROPIC_API_KEY", "anthropic", "Anthropic"),
    ],
)
def test_llm_engine_initializes_real_clients_without_network(
    monkeypatch, provider, key_name, module_name, client_class_name
):
    import importlib

    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv(key_name, "test-fake-key")
    monkeypatch.setattr(
        socket.socket,
        "connect",
        lambda *args, **kwargs: pytest.fail("Client initialization made a network call"),
    )
    monkeypatch.setattr(
        socket,
        "create_connection",
        lambda *args, **kwargs: pytest.fail("Client initialization made a network call"),
    )
    from llm_engine import LLMEngine

    engine = LLMEngine()
    client_class = getattr(importlib.import_module(module_name), client_class_name)

    assert type(engine.client) is client_class


def test_llm_authentication_error_is_safe(monkeypatch):
    from llm_engine import LLMEngine

    class AuthenticationError(Exception):
        status_code = 401

    engine = LLMEngine(client=object())
    engine.max_retries = 1
    monkeypatch.setattr(
        engine,
        "_call_llm",
        lambda **_kwargs: (_ for _ in ()).throw(AuthenticationError("secret")),
    )

    with pytest.raises(RuntimeError, match="clé API configurée"):
        engine.generate("chatbot.general", variables={}, context="Oracle")


def test_ollama_configuration_does_not_require_running_server(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "llama2")
    from llm_engine import LLMEngine

    engine = LLMEngine()

    assert engine.provider == "ollama"
    assert engine.client is None
    assert engine.model == "llama2"


def test_rag_chunking_keeps_headings_and_overlaps_chunks():
    from rag_setup import OracleRAGSystem

    text = (
        "# Indexation\n\n"
        + ("alpha bravo charlie delta echo foxtrot golf hotel india juliet. " * 20)
        + "\n\n## Statistiques\n\n"
        + ("Les statistiques récentes aident l'optimiseur. " * 4)
    )
    chunks = OracleRAGSystem._split_into_chunks(
        text,
        max_length=150,
        overlap=30,
    )

    assert len(chunks) > 2
    assert all(len(chunk) <= 150 for chunk in chunks)
    assert all("Indexation" in chunk for chunk in chunks if "Statistiques" not in chunk)
    assert any("Statistiques" in chunk for chunk in chunks)
    first_words = set(chunks[0].split())
    second_words = set(chunks[1].split())
    assert len((first_words & second_words) - {"#", "Indexation"}) > 0

    oversized_token = "x" * 400
    tiny_chunks = OracleRAGSystem._split_into_chunks(
        f"# {'t' * 40}\n\n{oversized_token}",
        max_length=50,
        overlap=10,
    )
    assert all(len(chunk) <= 50 for chunk in tiny_chunks)


def test_rag_reindex_is_idempotent_and_removes_stale_chunks(tmp_path):
    from rag_setup import OracleRAGSystem

    documents_dir = tmp_path / "documents"
    documents_dir.mkdir()
    source = documents_dir / "oracle.txt"
    source.write_text(
        "## Section\n\n" + ("texte pour indexer avec overlap. " * 120),
        encoding="utf-8",
    )
    collection = MemoryCollection()
    rag = OracleRAGSystem(
        persist_directory=tmp_path / "chroma",
        collection=collection,
        embedding_model=FakeEmbeddings(),
    )

    first_count = rag.load_documents(documents_dir)
    first_ids = set(collection.records)
    assert first_count > 1
    assert rag.load_documents(documents_dir) == first_count
    assert set(collection.records) == first_ids

    source.write_text("## Section\n\nTexte mis à jour.", encoding="utf-8")
    assert rag.load_documents(documents_dir) == 1
    assert len(collection.records) == 1
    assert next(iter(collection.records.values()))[0].endswith("Texte mis à jour.")

    source.unlink()
    assert rag.load_documents(documents_dir) == 0
    assert collection.count() == 0


@pytest.mark.parametrize(
    "response",
    [
        '```json\n{"ok": true}\n```',
        'Voici le résultat :\n{"ok": true}\nFin de l’analyse.',
    ],
)
def test_llm_json_parser_accepts_fenced_or_surrounded_json(response):
    from llm_engine import LLMEngine

    engine = LLMEngine(client=object())

    assert engine._parse_json_response(response) == {"ok": True}


@pytest.mark.parametrize(
    "response",
    ["not JSON", '{"score": 42,}', '["not", "an object"]'],
)
def test_llm_json_parser_rejects_invalid_responses(response):
    from llm_engine import LLMEngine

    engine = LLMEngine(client=object())

    with pytest.raises(ValueError, match="JSON|objet"):
        engine._parse_json_response(response)


def test_security_assessment_requests_json_mode_from_groq(monkeypatch):
    from types import SimpleNamespace

    from llm_engine import LLMEngine

    response_json = json.dumps(
        {
            "score_securite": 80,
            "niveau_risque": "faible",
            "risques": [],
        }
    )
    captured = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=response_json)
                    )
                ]
            )

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions())
    )
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    engine = LLMEngine(client=fake_client)
    engine.model = "openai/gpt-oss-20b"

    result = engine.assess_security([{"USERNAME": "APP_USER"}], "users")

    assert result["score_securite"] == 80
    assert result["points_positifs"] == []
    assert captured["response_format"] == {"type": "json_object"}
    assert "Return exactly one valid JSON object" in captured["messages"][0]["content"]


def test_llm_model_not_found_is_reported_without_retries(monkeypatch):
    from llm_engine import LLMEngine

    class ModelNotFound(Exception):
        status_code = 404

    engine = LLMEngine(client=object())
    engine.model = "unknown/model"
    monkeypatch.setattr(
        engine,
        "_call_llm",
        lambda **_kwargs: (_ for _ in ()).throw(ModelNotFound()),
    )
    monkeypatch.setattr(
        "llm_engine.time.sleep",
        lambda *_args: pytest.fail("A permanent model error should not be retried"),
    )

    with pytest.raises(RuntimeError, match="unknown/model.*n'est pas disponible"):
        engine.generate("llm.test")


def test_llm_rate_limit_error_is_actionable(monkeypatch):
    from llm_engine import LLMEngine

    class RateLimitError(Exception):
        status_code = 429
        code = "rate_limit_exceeded"

    engine = LLMEngine(client=object())
    engine.max_retries = 1
    monkeypatch.setattr(
        engine,
        "_call_llm",
        lambda **_kwargs: (_ for _ in ()).throw(RateLimitError()),
    )

    with pytest.raises(RuntimeError, match="limité la requête.*quota"):
        engine.generate("llm.test")


def test_llm_security_response_validates_required_fields():
    from llm_engine import LLMEngine

    result = LLMEngine._validate_security_response(
        {
            "score_securite": 80,
            "niveau_risque": "faible",
            "risques": [],
        },
        "users",
    )
    assert result["points_positifs"] == []

    with pytest.raises(ValueError, match="score_securite"):
        LLMEngine._validate_security_response(
            {
                "score_securite": 101,
                "niveau_risque": "faible",
                "risques": [],
                "points_positifs": [],
            },
            "users",
        )


def test_security_assessment_retries_when_required_fields_are_missing(monkeypatch):
    from llm_engine import LLMEngine

    engine = LLMEngine(client=object())
    generated = [
        json.dumps({"risques": []}),
        json.dumps(
            {
                "score_securite": 75,
                "niveau_risque": "moyen",
                "risques": [],
                "points_positifs": [],
            }
        ),
    ]
    contexts = []

    def generate(_prompt_key, variables, context, **_kwargs):
        contexts.append(context)
        return generated.pop(0)

    monkeypatch.setattr(engine, "generate", generate)

    result = engine.assess_security(
        [{"GRANTEE": "APP_USER"}],
        "privileges",
        context="Contexte documentaire",
    )

    assert result["score_securite"] == 75
    assert len(contexts) == 2
    assert "FORMAT CORRECTION" in contexts[1]
    assert "score_securite" in contexts[1]


def test_llm_query_response_rejects_missing_optimizations():
    from llm_engine import LLMEngine

    with pytest.raises(ValueError, match="optimisations"):
        LLMEngine._validate_query_response(
            {"resume": "Analyse", "points_couteux": []}
        )


def test_llm_anomaly_response_rejects_unknown_classification():
    from llm_engine import LLMEngine

    with pytest.raises(ValueError, match="classification"):
        LLMEngine._validate_anomaly_response(
            {
                "classification": "unknown",
                "confiance": 50,
                "type_anomalie": None,
                "justification": "",
                "severite": 1,
                "actions_recommandees": [],
            }
        )


def test_llm_security_profile_uses_prompt_placeholder(monkeypatch):
    from llm_engine import LLMEngine

    engine = LLMEngine(client=object())
    captured = {}
    monkeypatch.setattr(
        engine,
        "generate",
        lambda prompt_key, variables, **kwargs: (
            captured.update({"prompt_key": prompt_key, "variables": variables})
            or json.dumps(
                {
                    "score_securite": 75,
                    "niveau_risque": "moyen",
                    "risques": [],
                    "points_positifs": [],
                }
            )
        ),
    )

    engine.assess_security("Profil DEFAULT", "profiles")

    assert captured["prompt_key"] == "security.analyze_profiles"
    assert "profile_data" in captured["variables"]


def test_chat_refuses_without_document_context():
    from llm_engine import LLMEngine

    engine = LLMEngine(client=object())

    assert engine.chat("Quelle est la réponse ?", [], context="") == (
        "Je ne sais pas : le contexte documentaire ne suffit pas pour répondre."
    )


def test_home_page_displays_simulator_performance_metrics(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import dashboard_common
    import project_paths
    import query_optimizer

    pd.DataFrame(
        {
            "SQL_ID": ["sql_1", "sql_2", "sql_3"],
            "ELAPSED_TIME": [100000, 700000, 900000],
        }
    ).to_csv(tmp_path / "sql_stats.csv", index=False)
    monkeypatch.setattr(project_paths, "ORACLE_EXPORTS_DIR", tmp_path)

    class HomeLLM:
        provider = "test"

    class HomeCollection:
        def count(self):
            return 0

    class HomeRAG:
        collection = HomeCollection()

    class HomeExtractor:
        use_mock = True

    class OfflineOracle:
        connection = None

    def initialize_page(_page_title):
        import streamlit as st

        st.session_state.security_results = None
        return {
            "llm": HomeLLM(),
            "rag": HomeRAG(),
            "extractor": HomeExtractor(),
        }

    monkeypatch.setattr(dashboard_common, "initialize_page", initialize_page)
    monkeypatch.setattr(query_optimizer, "OracleConnector", OfflineOracle)
    app = AppTest.from_file(
        str(Path(__file__).resolve().parent.parent / "src" / "Accueil.py")
    ).run(timeout=20)

    assert not app.exception
    metrics = {metric.label: metric.value for metric in app.get("metric")}
    assert metrics["Requêtes analysées"] == "3"
    assert metrics["Requêtes lentes"] == "2"
    assert metrics["Temps total"] == "1.70 s"


def test_performance_metrics_accept_elapsed_time_seconds(tmp_path):
    from query_optimizer import QueryOptimizer

    pd.DataFrame(
        {
            "SQL_ID": ["sql_1", "sql_2"],
            "ELAPSED_TIME_SEC": [0.25, 1.25],
        }
    ).to_csv(tmp_path / "sql_stats.csv", index=False)

    metrics = QueryOptimizer(
        llm=FakeLLM(),
        rag=FakeRAG(),
    ).get_performance_metrics(data_dir=tmp_path)

    assert "error" not in metrics
    assert metrics["total_queries"] == 2
    assert metrics["slow_queries_count"] == 1
    assert metrics["total_execution_time_seconds"] == pytest.approx(1.5)
    assert metrics["avg_query_time_ms"] == pytest.approx(750)


def test_home_page_explains_when_performance_metrics_are_unavailable(monkeypatch):
    from streamlit.testing.v1 import AppTest

    import dashboard_common
    import query_optimizer

    class HomeLLM:
        provider = "test"

    class HomeCollection:
        def count(self):
            return 0

    class HomeRAG:
        collection = HomeCollection()

    class HomeExtractor:
        use_mock = True

    class OfflineOracle:
        connection = None

    def initialize_page(_page_title):
        import streamlit as st

        st.session_state.security_results = None
        return {
            "llm": HomeLLM(),
            "rag": HomeRAG(),
            "extractor": HomeExtractor(),
        }

    monkeypatch.setattr(dashboard_common, "initialize_page", initialize_page)
    monkeypatch.setattr(query_optimizer, "OracleConnector", OfflineOracle)
    monkeypatch.setattr(
        query_optimizer.QueryOptimizer,
        "get_performance_metrics",
        lambda _self, **_kwargs: {"error": "Source indisponible"},
    )
    app = AppTest.from_file(
        str(Path(__file__).resolve().parent.parent / "src" / "Accueil.py")
    ).run(timeout=20)

    assert not app.exception
    assert "Métriques indisponibles" in app.warning[0].value
    assert "graphique est indisponible" in app.info[0].value
    assert [metric.value for metric in app.get("metric")[:4]] == ["—"] * 4


def test_security_page_displays_invalid_json_error_without_traceback(monkeypatch):
    from streamlit.testing.v1 import AppTest

    import dashboard_common
    import security_audit

    def initialize_page(_page_title):
        import streamlit as st

        st.session_state.security_results = None
        return {"llm": FakeLLM(), "rag": FakeRAG()}

    monkeypatch.setattr(dashboard_common, "initialize_page", initialize_page)
    monkeypatch.setattr(
        security_audit.SecurityAuditor,
        "audit_full",
        lambda _self, _data_dir, use_llm: (_ for _ in ()).throw(
            ValueError("La réponse du LLM ne contient pas d'objet JSON valide.")
        ),
    )
    security_page = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "pages"
        / "2_Sécurité.py"
    )
    app = AppTest.from_file(str(security_page)).run(timeout=20)
    assert not app.exception

    app.button[0].click().run(timeout=20)

    assert not app.exception
    assert any("Échec de l’audit" in error.value for error in app.error)
    assert all("Traceback" not in error.value for error in app.error)


def test_security_audit_rules_only_completes_without_calling_llm(
    tmp_path, fake_components
):
    from security_audit import SecurityAuditor

    llm, rag = fake_components
    pd.DataFrame(
        [
            {
                "USERNAME": "HR",
                "ACCOUNT_STATUS": "OPEN",
                "PROFILE": "DEFAULT",
                "CREATED": "2024-01-01",
            }
        ]
    ).to_csv(tmp_path / "security_config_users.csv", index=False)
    pd.DataFrame(
        [
            {
                "GRANTEE": "APP_USER",
                "PRIVILEGE": "ALTER SYSTEM",
                "ADMIN_OPTION": "NO",
            }
        ]
    ).to_csv(tmp_path / "security_config_privileges.csv", index=False)
    pd.DataFrame(
        [
            {
                "GRANTEE": "APP_USER",
                "GRANTED_ROLE": "DBA",
                "ADMIN_OPTION": "YES",
                "DEFAULT_ROLE": "YES",
            }
        ]
    ).to_csv(tmp_path / "user_roles.csv", index=False)
    pd.DataFrame(
        [
            {
                "PROFILE": "APP_PROFILE",
                "RESOURCE_NAME": "FAILED_LOGIN_ATTEMPTS",
                "LIMIT": "10",
            },
            {
                "PROFILE": "APP_PROFILE",
                "RESOURCE_NAME": "PASSWORD_LIFE_TIME",
                "LIMIT": "UNLIMITED",
            },
            {
                "PROFILE": "APP_PROFILE",
                "RESOURCE_NAME": "PASSWORD_VERIFY_FUNCTION",
                "LIMIT": "NULL",
            },
        ]
    ).to_csv(tmp_path / "security_config_profiles.csv", index=False)

    result = SecurityAuditor(llm=llm, rag=rag).audit_full(
        tmp_path,
        use_llm=False,
    )

    assert result["analysis_mode"] == "rules_only"
    assert result["resume"]["total_risques"] >= 6
    assert all(
        audit["nombre_lots_llm"] == 0
        for audit in result["audits"].values()
    )
    assert llm.security_inputs == {}
    assert list((tmp_path / "reports").glob("security_audit_*.json"))


def test_retrieval_evaluation_dataset_and_metrics():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
    from evaluate_retrieval import calculate_metrics, load_questions

    repository_root = Path(__file__).resolve().parent.parent
    questions = load_questions(
        repository_root / "eval" / "questions.jsonl",
        repository_root / "data" / "documents",
    )
    metrics = calculate_metrics(
        [["doc-b.txt", "doc-a.txt"], ["doc-c.txt", "doc-d.txt"]],
        ["doc-a.txt", "doc-c.txt"],
    )

    assert len(questions) == 30
    assert metrics == {"hit_at_3": 1.0, "hit_at_5": 1.0, "mrr": 0.75}


def test_hybrid_evaluation_requires_no_metric_regressions_to_keep_candidate():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
    from evaluate_hybrid_retrieval import is_non_regressive

    dense = {"hit_at_3": 0.8, "hit_at_5": 0.8, "mrr": 0.75}
    hybrid_tradeoff = {"hit_at_3": 0.8, "hit_at_5": 0.833, "mrr": 0.718}
    hybrid_improvement = {"hit_at_3": 0.8, "hit_at_5": 0.833, "mrr": 0.751}

    assert not is_non_regressive(dense, hybrid_tradeoff)
    assert is_non_regressive(dense, hybrid_improvement)


def test_oracle_demo_benchmark_contains_only_five_select_queries():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    from oracle_demo_queries import QUERIES

    assert len(QUERIES) == 5
    assert all(query.lstrip().startswith("SELECT") for query in QUERIES.values())


def test_security_audit_uses_temporary_exports_and_saves_report(
    tmp_path, fake_components
):
    from security_audit import SecurityAuditor

    llm, rag = fake_components
    pd.DataFrame(
        [
            {
                "USERNAME": "APP_USER",
                "ACCOUNT_STATUS": "OPEN",
                "PROFILE": "APP_PROFILE",
                "CREATED": "2024-01-01",
            }
        ]
    ).to_csv(tmp_path / "security_config_users.csv", index=False)
    pd.DataFrame(
        [{"GRANTEE": "APP_USER", "PRIVILEGE": "CREATE SESSION", "ADMIN_OPTION": "NO"}]
    ).to_csv(tmp_path / "security_config_privileges.csv", index=False)

    auditor = SecurityAuditor(llm=llm, rag=rag)
    result = auditor.audit_full(tmp_path)

    assert result["score_global"] == 80
    assert result["audits"]["users"]["score_securite"] == 80
    assert list((tmp_path / "reports").glob("security_audit_*.json"))


def test_security_audit_includes_exported_roles_and_password_profiles(
    tmp_path, fake_components
):
    from security_audit import SecurityAuditor

    llm, rag = fake_components
    pd.DataFrame(
        [
            {
                "USERNAME": "APP_USER",
                "ACCOUNT_STATUS": "OPEN",
                "PROFILE": "APP_PROFILE",
                "CREATED": "2024-01-01",
            }
        ]
    ).to_csv(tmp_path / "security_config_users.csv", index=False)
    pd.DataFrame(
        [{"GRANTEE": "APP_USER", "PRIVILEGE": "CREATE SESSION", "ADMIN_OPTION": "NO"}]
    ).to_csv(tmp_path / "security_config_privileges.csv", index=False)
    pd.DataFrame(
        [
            {
                "GRANTEE": "APP_USER",
                "GRANTED_ROLE": "APP_READ_ROLE",
                "ADMIN_OPTION": "NO",
                "DEFAULT_ROLE": "YES",
            },
            {
                "GRANTEE": "APP_USER",
                "GRANTED_ROLE": "DBA",
                "ADMIN_OPTION": "YES",
                "DEFAULT_ROLE": "YES",
            },
        ]
    ).to_csv(tmp_path / "user_roles.csv", index=False)
    pd.DataFrame(
        [
            {
                "PROFILE": "APP_PROFILE",
                "RESOURCE_NAME": "FAILED_LOGIN_ATTEMPTS",
                "LIMIT": "5",
            },
            {
                "PROFILE": "APP_PROFILE",
                "RESOURCE_NAME": "PASSWORD_LIFE_TIME",
                "LIMIT": "90",
            },
        ]
    ).to_csv(tmp_path / "security_config_profiles.csv", index=False)

    result = SecurityAuditor(llm=llm, rag=rag).audit_full(tmp_path)

    assert result["audits"]["roles"]["nombre_enregistrements_audites"] == 2
    assert result["audits"]["roles"]["risques"][0]["titre"].startswith(
        "Rôle Oracle sensible"
    )
    assert result["audits"]["profiles"]["nombre_enregistrements_audites"] == 2
    assert "PASSWORD_LIFE_TIME" in llm.security_inputs["profiles"][0]
    assert llm.security_inputs["roles"][0]["roles"][1]["GRANTED_ROLE"] == "DBA"


def test_security_audit_processes_every_user_and_privilege_in_batches(
    tmp_path, fake_components
):
    from security_audit import SecurityAuditor

    llm, rag = fake_components
    pd.DataFrame(
        [
            {
                "USERNAME": f"APP_USER_{index}",
                "ACCOUNT_STATUS": "OPEN",
                "PROFILE": "APP_PROFILE",
                "CREATED": "2024-01-01",
            }
            for index in range(23)
        ]
    ).to_csv(tmp_path / "security_config_users.csv", index=False)
    pd.DataFrame(
        [
            {
                "GRANTEE": f"APP_USER_{index}",
                "PRIVILEGE": "CREATE SESSION",
                "ADMIN_OPTION": "NO",
            }
            for index in range(41)
        ]
    ).to_csv(tmp_path / "security_config_privileges.csv", index=False)

    auditor = SecurityAuditor(llm=llm, rag=rag)
    users_result = auditor._audit_users(tmp_path)
    privileges_result = auditor._audit_privileges(tmp_path)

    user_batches = llm.security_inputs["users"]
    privilege_batches = llm.security_inputs["privileges"]
    assert [len(batch["users"]) for batch in user_batches] == [10, 10, 3]
    assert [len(batch["privileges"]) for batch in privilege_batches] == [20, 20, 1]
    assert users_result["nombre_enregistrements_audites"] == 23
    assert privileges_result["nombre_enregistrements_audites"] == 41


def test_security_audit_adds_deterministic_risks(fake_components):
    from security_audit import SecurityAuditor

    auditor = SecurityAuditor(llm=fake_components[0], rag=fake_components[1])
    user_findings = auditor._user_security_rules(
        [
            {
                "USERNAME": "HR",
                "ACCOUNT_STATUS": "OPEN",
                "PROFILE": "DEFAULT",
                "CREATED": "2024-01-01",
            }
        ]
    )
    privilege_findings = auditor._privilege_security_rules(
        [
            {
                "GRANTEE": "APP_USER",
                "PRIVILEGE": "ALTER SYSTEM",
                "ADMIN_OPTION": "NO",
            }
        ]
    )
    result = {"score_securite": 90, "niveau_risque": "faible", "risques": []}

    auditor._apply_deterministic_risks(result, user_findings + privilege_findings)

    assert len(result["risques"]) == 3
    assert result["score_securite"] == 59
    assert result["niveau_risque"] == "haut"


def test_security_risk_thresholds(fake_components):
    from security_audit import SecurityAuditor

    auditor = SecurityAuditor(llm=fake_components[0], rag=fake_components[1])

    assert auditor._get_risk_level(90) == "faible"
    assert auditor._get_risk_level(70) == "moyen"
    assert auditor._get_risk_level(50) == "haut"
    assert auditor._get_risk_level(30) == "critique"


def test_query_optimizer_uses_the_real_slow_query_api(tmp_path, fake_components):
    from query_optimizer import QueryOptimizer

    llm, rag = fake_components
    optimizer = QueryOptimizer(
        llm=llm,
        rag=rag,
        oracle=FakeOracle(),
        output_dir=tmp_path / "analysis",
    )

    results = optimizer.analyze_slow_queries(min_elapsed_sec=1.0, limit=2)

    assert len(results) == 1
    assert results[0]["resume"] == "Analyse simulée"
    assert results[0]["metrics"]["sql_id"] == "slow_001"
    assert not hasattr(optimizer, "extractor")


def test_query_optimizer_never_executes_generated_sql(fake_components):
    from query_optimizer import QueryOptimizer

    class SQLSuggestionLLM(FakeLLM):
        def analyze_query(self, sql_text, plan, metrics, context=""):
            return {
                "resume": "Analyse simulée",
                "optimisations": [
                    {"implementation": "DROP TABLE users"}
                ],
            }

    class TrackingOracle(FakeOracle):
        def __init__(self):
            self.executed_queries = []

        def execute_query(self, query):
            self.executed_queries.append(query)

    oracle = TrackingOracle()
    optimizer = QueryOptimizer(
        llm=SQLSuggestionLLM(),
        rag=fake_components[1],
        oracle=oracle,
    )

    analysis = optimizer.analyze_query("SELECT 1 FROM dual")

    assert analysis["optimisations"][0]["implementation"] == "DROP TABLE users"
    assert oracle.executed_queries == []


def test_query_optimizer_file_analysis_uses_actual_signature(
    tmp_path, fake_components
):
    from query_optimizer import QueryOptimizer

    pd.DataFrame(
        [
            {
                "SQL_ID": "sql_001",
                "SQL_TEXT": "SELECT * FROM employees",
                "ELAPSED_TIME": 900000,
                "EXECUTIONS": 3,
                "BUFFER_GETS": 25,
                "DISK_READS": 2,
            }
        ]
    ).to_csv(tmp_path / "sql_stats.csv", index=False)
    optimizer = QueryOptimizer(
        llm=fake_components[0],
        rag=fake_components[1],
        oracle=FakeOracle(),
        output_dir=tmp_path / "analysis",
    )

    results = optimizer.analyze_slow_queries_from_file(
        data_dir=tmp_path,
        top_n=3,
        threshold_elapsed=500000,
    )

    assert len(results) == 1
    assert results[0]["sql_id"] == "sql_001"


def test_anomaly_detector_classifies_with_fake_llm(fake_components):
    from anomaly_detector import AnomalyDetector

    detector = AnomalyDetector(llm=fake_components[0], rag=fake_components[1])
    log = pd.Series(
        {
            "TIMESTAMP": "2024-01-15 10:00:00",
            "USERNAME": "APP_USER",
            "ACTION": "SELECT",
            "OBJECT_NAME": "EMPLOYEES",
            "RETURNCODE": 0,
        }
    )

    result = detector._analyze_single_log(log, 1)

    assert result["classification"] == "normal"
    assert result["log_number"] == 1


def test_synthetic_logs_generation_is_in_memory():
    from synthetic_logs_generator import SyntheticLogsGenerator

    dataset = SyntheticLogsGenerator().generate_dataset(
        num_normal=10,
        num_suspicious=5,
    )

    assert len(dataset) == 15
    assert dataset["LABEL"].value_counts().to_dict() == {
        "normal": 10,
        "suspicious": 5,
    }


def test_backup_schedule_generation(fake_components):
    from backup_recommender import BackupRecommender

    recommender = BackupRecommender(
        llm=fake_components[0],
        rag=fake_components[1],
    )
    recommendation = recommender.recommend_strategy(
        rpo="15 minutes",
        rto="1 heure",
        db_size="100GB",
        criticality="critique",
        budget="élevé",
    )

    assert recommendation["cron_schedule"]
    assert all("cron" in job for job in recommendation["cron_schedule"])


def test_recovery_playbook_generation(fake_components):
    from recovery_guide import RecoveryGuide

    guide = RecoveryGuide(llm=fake_components[0], rag=fake_components[1])
    playbook = guide.generate_playbook("complete_restore", {})

    assert playbook["content"] == "Procédure simulée"
    assert playbook["metadata"]["risk_level"].startswith("ÉLEVÉ")
