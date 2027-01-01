# Architecture and Operations

This document describes the current implementation in the repository. The system is a local Streamlit application backed by Python modules, export files, a persistent Chroma collection, and an optional LLM provider. It does not expose a separate REST API.

## Application Architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph UI["Presentation layer"]
        Home["Home dashboard"]
        Security["Security page"]
        Performance["Performance page"]
        Backup["Backup and recovery page"]
        Chat["Assistant page"]
    end
    subgraph Python["Python application layer"]
        Extractor["Data extractor"]
        Auditor["Security auditor"]
        Optimizer["Query optimizer"]
        BackupLogic["Backup and recovery modules"]
        Anomaly["Anomaly detector"]
        Retrieval["RAG retrieval"]
        Embeddings["Sentence Transformers"]
        LLM["LLM engine"]
    end
    subgraph Local["Local persistence"]
        Exports[("CSV and JSON exports")]
        Reports[("Audit and analysis reports")]
        VectorStore[("ChromaDB collection")]
        Knowledge["Oracle knowledge text files"]
    end
    subgraph Services["Optional external services"]
        Oracle["Oracle Database"]
        LLMProvider["Ollama or hosted LLM API"]
        ModelHub["Embedding model repository"]
    end

    Home -->|"reads exported metrics"| Optimizer
    Security -->|"starts audit"| Auditor
    Performance -->|"requests analysis"| Optimizer
    Backup -->|"requests strategy or guide"| BackupLogic
    Chat -->|"retrieves supporting passages"| Retrieval
    Chat -->|"asks question"| LLM
    Extractor -->|"writes exported data"| Exports
    Extractor -.->|"optional database extraction"| Oracle
    Auditor -->|"reads security exports"| Exports
    Optimizer -->|"reads SQL statistics"| Exports
    Auditor -->|"requests context"| Retrieval
    Optimizer -->|"requests context"| Retrieval
    BackupLogic -.->|"recovery text generation"| LLM
    Auditor -->|"requests structured analysis"| LLM
    Optimizer -->|"requests structured analysis"| LLM
    Auditor -->|"writes report"| Reports
    Retrieval -->|"embeds text"| Embeddings
    Retrieval -->|"upserts and searches chunks"| VectorStore
    Knowledge -->|"source corpus"| Retrieval
    Embeddings -.->|"first-run model download"| ModelHub
    LLM -->|"completion request"| LLMProvider
```

### Technology Stack Summary

| Layer | Technology | Version | Purpose |
|---|---|---:|---|
| Runtime | Python | 3.10 in CI | Application and evaluation scripts |
| UI | Streamlit | 1.65.0 pinned | Multipage dashboard |
| Visualization | Plotly | 5.18.0 pinned | Performance and security views |
| Data handling | pandas / NumPy | 2.2.0 / 1.26.4 pinned | CSV processing and embeddings |
| Oracle access | `oracledb` | 2.0.0 pinned | Optional Oracle extraction and read queries |
| Vector store | ChromaDB | 0.4.22 pinned | Persistent document chunks and vectors |
| Embedding runtime | Sentence Transformers | 2.3.1 pinned | Local document and query embeddings |
| Embedding model | `intfloat/multilingual-e5-small` | Model revision not pinned | French and multilingual semantic retrieval |
| LLM clients | Anthropic / OpenAI / Groq packages | Pinned in `requirements.txt` | Optional hosted completions |
| Local LLM | Ollama HTTP API | External installation | Local text generation |
| Configuration | `python-dotenv` / PyYAML | 1.0.1 / 6.0.1 pinned | Environment loading and prompt templates |
| Tests | pytest | 8.0.1 pinned | Offline regression tests |

### Data Storage and External Services

The canonical data root is `data/`, anchored to the repository by `src/project_paths.py`. Oracle or simulator output is stored as CSV and JSON under `data/oracle_exports/`; security reports are written under its `reports/` subdirectory. Knowledge documents are plain text files in `data/documents/`, and the persistent Chroma collection is stored in `data/chroma_db/`. These runtime data directories are local and are not source-controlled. Oracle is optional; the extractor has a `MockOracle` implementation. The LLM can use Ollama locally or one of the configured hosted providers. Sentence Transformers loads the embedding model locally and may download model artifacts on first use.

### Key Architectural Decisions

- Streamlit pages call application modules directly; there is no separate API server or message broker.
- CSV/JSON exports separate extraction from dashboard analysis and allow the simulator to operate without Oracle.
- `OracleRAGSystem` owns chunking, embedding, stable chunk IDs, Chroma upserts, and stale-chunk cleanup. `LLMEngine` centralizes provider access and prompt loading.
- The dashboard caches LLM, RAG, and simulator resources with Streamlit's resource cache. Test code injects fakes and temporary paths.
- Generated SQL, RMAN scripts, and recovery steps are presented as recommendations. They are not passed to Oracle for execution.

## Component Relationships

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart LR
    subgraph Pages["Presentation pages"]
        cHome["Home"]
        cSecurityPage["Security"]
        cPerformancePage["Performance"]
        cBackupPage["Backup and recovery"]
        cChatPage["Assistant"]
    end
    subgraph Modules["Application modules"]
        cExtractor["OracleDataExtractor"]
        cAuditor["SecurityAuditor"]
        cOptimizer["QueryOptimizer"]
        cBackup["BackupRecommender"]
        cRecovery["RecoveryGuide"]
        cAnomaly["AnomalyDetector"]
        cRAG["OracleRAGSystem"]
        cLLM["LLMEngine"]
    end
    subgraph LocalData["Local data"]
        cExports[("CSV and JSON exports")]
        cReports[("Generated reports")]
        cDocuments["Knowledge text files"]
        cChroma[("Chroma collection")]
    end

    cHome -->|"reads summary metrics"| cOptimizer
    cSecurityPage -->|"runs audit"| cAuditor
    cPerformancePage -->|"analyzes SQL exports"| cOptimizer
    cBackupPage -->|"requests backup plan"| cBackup
    cBackupPage -->|"requests recovery steps"| cRecovery
    cChatPage -->|"retrieves context"| cRAG
    cChatPage -->|"generates answer"| cLLM
    cExtractor -->|"writes exports"| cExports
    cAuditor -->|"reads users and privileges"| cExports
    cOptimizer -->|"reads SQL statistics"| cExports
    cAuditor -->|"retrieves knowledge"| cRAG
    cOptimizer -->|"retrieves tuning knowledge"| cRAG
    cAuditor -->|"requests JSON analysis"| cLLM
    cOptimizer -->|"requests JSON analysis"| cLLM
    cRecovery -->|"requests recovery guidance"| cLLM
    cRAG -->|"reads source documents"| cDocuments
    cRAG -->|"upserts and queries vectors"| cChroma
    cAuditor -->|"writes audit output"| cReports
```

### Component Inventory

| Component | Layer | Type | Responsibility |
|---|---|---|---|
| `src/Accueil.py` | Presentation | Streamlit entry point | Home page and multipage navigation |
| `src/pages/2_Sécurité.py` | Presentation | Streamlit page | Starts or loads audits and displays findings |
| `src/pages/3_Performance.py` | Presentation | Streamlit page | Displays export metrics and SQL suggestions |
| `src/pages/4_Sauvegardes.py` | Presentation | Streamlit page | Collects RPO/RTO and shows backup or recovery guidance |
| `src/pages/5_Assistant_IA.py` | Presentation | Streamlit page | Collects questions, displays answers and citations |
| `src/dashboard_common.py` | Presentation support | Shared initializer | Configures pages, cached resources, sidebar and session defaults |
| `src/data_extractor.py` | Application | Extractor | Writes Oracle or simulator data to local exports |
| `src/security_audit.py` | Application | Auditor | Batches users and privileges, applies deterministic rules, creates report |
| `src/query_optimizer.py` | Application | Analyzer | Reads SQL exports, requests analysis, returns recommendations |
| `src/anomaly_detector.py` | Application | Analyzer | Classifies audit-log entries; not currently a separate dashboard page |
| `src/backup_recommender.py` | Application | Recommender | Builds a rule-based backup strategy and RMAN examples |
| `src/recovery_guide.py` | Application | Guide generator | Produces recovery guidance for supported scenarios |
| `src/llm_engine.py` | Application | Provider adapter | Loads prompts, calls configured LLM, parses and validates structured responses |
| `src/rag_setup.py` | Application | Retrieval service | Chunks documents, creates embeddings, synchronizes and searches Chroma |
| `src/oracle_connector.py` | Integration | Database adapter | Opens optional Oracle connections and reads database data |
| `src/mock_oracle.py` | Integration | Simulator | Supplies synthetic Oracle-shaped data without a database |
| `data/documents/` | Data | Source corpus | Oracle knowledge text used by RAG |
| `data/oracle_exports/` | Data | File storage | Extracted CSV/JSON and generated reports |
| `data/chroma_db/` | Data | Vector storage | Persisted document chunks and embeddings |

## Data Flows

### Extraction and simulator

`OracleDataExtractor` chooses the simulator when explicitly requested with `use_mock=True` or `--mode mock`. CLI `--mode auto` attempts Oracle connectivity and falls back to the simulator when it is unavailable. `--mode oracle` requires `ORACLE_*` connection settings. The dashboard's refresh action explicitly constructs the extractor in simulator mode. Exports are written to the canonical `data/oracle_exports/` directory.

### Security audit

The auditor reads `security_config_users.csv` and `security_config_privileges.csv`. It sends every user in groups of at most 10 and every system privilege in groups of at most 20 to the configured LLM. Results are combined with deterministic checks for open sample accounts, open accounts on the `DEFAULT` profile, dangerous system privileges, and `ADMIN_OPTION`. Deterministic findings cap category scores; the aggregate report is saved as JSON.

The profile sub-audit currently builds a sample `DEFAULT` profile in code; it does not read a per-profile export. Role grants are not included in the audit input. Treat scores and model-generated findings as review aids, not complete compliance evidence.

### RAG indexing and retrieval

`OracleRAGSystem` reads `*.txt` files from `data/documents/`. It recognizes Markdown and numbered headings, keeps paragraphs together where possible, splits long paragraphs, and adds up to 150 characters of overlap within the 1,000-character chunk limit. Chunk IDs are deterministic hashes of the source name and chunk index. Re-indexing uses Chroma `upsert`, deletes chunks no longer represented by the source set, and records an index signature containing the corpus, chunking settings, and model.

The default model is `intfloat/multilingual-e5-small`. E5 inputs use the `passage:` prefix for documents and `query:` for questions; embeddings are normalized. Retrieval uses Chroma top-k search. The chatbot displays source filenames and chunk numbers for retrieved passages. The application returns an abstention when the context passed to the chat method is empty; it has no calibrated relevance cutoff for non-empty but irrelevant passages.

### LLM requests and SQL safety

`LLMEngine` loads prompt templates from `data/prompts.yaml` and supports Ollama, Groq, OpenAI, and Anthropic. For structured requests it asks compatible providers for JSON output, while Anthropic receives an explicit JSON-only instruction. The parser accepts a valid JSON object surrounded by Markdown fences or explanatory text, then security, query-analysis, anomaly, and backup responses receive shape and value validation. If a security result omits the optional positive-findings list, it is normalized to an empty list; a response with missing required security fields gets one corrected generation request and then fails explicitly if still invalid. Provider errors report authentication, model, quota, service, network, or request failures without exposing API keys or audit content.

Query optimization displays suggested SQL in the UI and writes analysis data to files. There is no execution path from an LLM recommendation to `OracleConnector.execute_query`. Backup examples and recovery guidance also require human review; the app does not run them.

## Configuration and Runtime

Configuration is loaded from environment variables and `.env` via `python-dotenv`. `.env.example` contains placeholders, not credentials. The principal settings are:

| Variable | Use |
|---|---|
| `LLM_PROVIDER` | `ollama`, `groq`, `openai`, or `claude` |
| `OLLAMA_MODEL` | Local Ollama model |
| `GROQ_MODEL` | Groq model |
| `GROQ_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Hosted-provider credentials |
| `RAG_EMBEDDING_MODEL` | Sentence Transformers model name |
| `ORACLE_HOST`, `ORACLE_PORT`, `ORACLE_SERVICE`, `ORACLE_USER`, `ORACLE_PASSWORD` | Optional Oracle connection |

Launch from the repository root with `streamlit run src/Accueil.py`. The dashboard uses Streamlit session state for chat and analysis results and Streamlit's resource cache for reusable LLM, RAG, and simulator instances across reruns. The offline pytest suite injects fake LLM/Oracle/RAG dependencies and uses temporary directories; CI runs it on pushes and pull requests with Python 3.10.

## Retrieval Evaluation

`eval/evaluate_retrieval.py` measures document ranking on the 30 rows in `eval/questions.jsonl`. It calculates Hit@3, Hit@5, and MRR. The current checked-in result is:

| Model and chunking | Hit@3 | Hit@5 | MRR |
|---|---:|---:|---:|
| `all-MiniLM-L6-v2`, historical paragraph splitter | 70.0% | 83.3% | 58.7% |
| `paraphrase-multilingual-MiniLM-L12-v2`, new chunker | 76.7% | 83.3% | 60.4% |
| `intfloat/multilingual-e5-small`, new chunker | 80.0% | 80.0% | 75.1% |

The candidate comparison uses the same updated chunker for both multilingual candidates. The historical baseline uses both the old model and old splitter, so baseline deltas cannot be attributed to the embedding model alone. The 30 expected-document labels are drafts awaiting human review. These measurements assess document ranking only, not answer faithfulness, operational latency, or production performance.

## Security, Limitations, and Follow-up

- Keep `.env` local and restrict Oracle credentials to the minimum read access needed. Do not include credentials in code, prompts, exports committed to Git, or screenshots.
- Review every security finding, SQL suggestion, RMAN example, and recovery procedure with a DBA. The tool is not an autonomous remediation or execution system.
- Deterministic security rules are deliberately limited; they do not replace Oracle auditing, comprehensive role-inheritance analysis, or a formal CIS/OWASP assessment. The LLM's interpretation can be incomplete or incorrect.
- Real database behavior depends on Oracle version, privileges, network policy, and exported source data. The simulator is suitable for development, not as evidence of production behavior.
- RAG uses a static text corpus, top-k vector retrieval, and no calibrated abstention threshold. Improve this after reviewing the expected-document labels and testing answer-level grounding.
- The application has no automated backup scheduler, no validation of generated RMAN scripts, and no recovery-drill execution.
- The anomaly detector exists as a Python module but is not exposed as a dedicated Streamlit page in the current dashboard.


