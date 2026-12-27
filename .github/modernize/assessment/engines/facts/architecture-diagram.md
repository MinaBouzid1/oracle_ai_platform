# Architecture Diagram

This diagram summarizes the implemented Streamlit application, its Python modules, and local or optional data services. It reflects the current repository rather than a target-state design.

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
    subgraph App["Python application layer"]
        Extractor["Data extractor"]
        Auditor["Security auditor"]
        Optimizer["Query optimizer"]
        BackupLogic["Backup and recovery modules"]
        Anomaly["Anomaly detector"]
        RAG["RAG retrieval"]
        Embed["Sentence Transformers"]
        LLM["LLM engine"]
    end
    subgraph Data["Local persistence"]
        Exports[("CSV and JSON exports")]
        Reports[("Audit and analysis reports")]
        Chroma[("ChromaDB collection")]
        Docs["Oracle knowledge text files"]
    end
    subgraph External["Optional services"]
        Oracle["Oracle Database"]
        Provider["Ollama or hosted LLM API"]
        ModelHub["Embedding model repository"]
    end

    Home -->|"reads exported metrics"| Optimizer
    Security -->|"starts audit"| Auditor
    Performance -->|"requests analysis"| Optimizer
    Backup -->|"requests plan or guide"| BackupLogic
    Chat -->|"retrieves supporting passages"| RAG
    Chat -->|"asks question"| LLM
    Extractor -->|"writes exported data"| Exports
    Extractor -.->|"optional database extraction"| Oracle
    Auditor -->|"reads security exports"| Exports
    Optimizer -->|"reads SQL statistics"| Exports
    Auditor -->|"requests context"| RAG
    Optimizer -->|"requests context"| RAG
    BackupLogic -.->|"recovery text generation"| LLM
    Auditor -->|"requests structured analysis"| LLM
    Optimizer -->|"requests structured analysis"| LLM
    Auditor -->|"writes report"| Reports
    RAG -->|"embeds documents"| Embed
    RAG -->|"upserts and searches chunks"| Chroma
    Docs -->|"source corpus"| RAG
    Embed -.->|"first-run model download"| ModelHub
    LLM -->|"completion request"| Provider
```

### Technology Stack Summary

| Layer | Technology | Version | Purpose |
|---|---|---|---|
| Runtime | Python | 3.10 in CI | Application modules and scripts |
| Presentation | Streamlit | 1.31.0 pinned | Multipage dashboard |
| Visualization | Plotly | 5.18.0 pinned | Interactive charts |
| Data handling | pandas and NumPy | 2.2.0 and 1.26.4 pinned | CSV processing and vectors |
| Oracle access | `oracledb` | 2.0.0 pinned | Optional database extraction |
| Vector storage | ChromaDB | 0.4.22 pinned | Persistent chunks and embeddings |
| Embedding runtime | Sentence Transformers | 2.3.1 pinned | Local vector generation |
| Embedding model | `intfloat/multilingual-e5-small` | Model revision not pinned | Multilingual semantic retrieval |
| Hosted LLM clients | Anthropic, OpenAI, Groq | Pinned in `requirements.txt` | Optional hosted completion APIs |
| Local LLM | Ollama HTTP API | External installation | Local text generation |
| Configuration | python-dotenv and PyYAML | 1.0.1 and 6.0.1 pinned | Environment and prompt loading |

### Data Storage and External Services

The app stores generated CSV and JSON exports under `data/oracle_exports/`, reports under its `reports/` directory, source documents under `data/documents/`, and the persistent vector index under `data/chroma_db/`. The `MockOracle` simulator supplies data without Oracle. Real Oracle extraction and LLM providers are optional integrations. Sentence Transformers loads a local model and may download its artifacts on first use.

### Key Architectural Decisions

- Streamlit pages invoke Python modules directly; there is no separate API server or message broker.
- File exports keep simulator and Oracle extraction separate from later analysis.
- The RAG module owns chunking, E5 input prefixes, Chroma synchronization, and stale-chunk cleanup; LLM-generated SQL and RMAN examples are not executed.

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
    subgraph Persistence["Local data"]
        cExports[("CSV and JSON exports")]
        cReports[("Generated reports")]
        cDocuments["Knowledge text files"]
        cChroma[("Chroma collection")]
    end

    cHome -->|"reads summary metrics"| cOptimizer
    cSecurityPage -->|"runs audit"| cAuditor
    cPerformancePage -->|"analyzes SQL exports"| cOptimizer
    cBackupPage -->|"requests strategy"| cBackup
    cBackupPage -->|"requests recovery steps"| cRecovery
    cChatPage -->|"retrieves context"| cRAG
    cChatPage -->|"generates answer"| cLLM
    cExtractor -->|"writes exports"| cExports
    cAuditor -->|"reads user and privilege rows"| cExports
    cOptimizer -->|"reads SQL statistics"| cExports
    cAuditor -->|"retrieves knowledge"| cRAG
    cOptimizer -->|"retrieves tuning knowledge"| cRAG
    cAuditor -->|"requests structured analysis"| cLLM
    cOptimizer -->|"requests structured analysis"| cLLM
    cRecovery -->|"requests recovery text"| cLLM
    cRAG -->|"reads source documents"| cDocuments
    cRAG -->|"upserts and queries vectors"| cChroma
    cAuditor -->|"writes audit output"| cReports
```

### Component Inventory

| Component | Layer | Type | Responsibility |
|---|---|---|---|
| `src/dashboard.py` | Presentation | Streamlit entry point | Home page and multipage navigation |
| `src/pages/1_Accueil.py` | Presentation | Streamlit page | Reads available performance summary metrics |
| `src/pages/2_Securite.py` | Presentation | Streamlit page | Starts or loads a security report |
| `src/pages/3_Performance.py` | Presentation | Streamlit page | Displays export metrics and SQL suggestions |
| `src/pages/4_Sauvegardes.py` | Presentation | Streamlit page | Collects RPO/RTO and shows backup or recovery guidance |
| `src/pages/5_Assistant_IA.py` | Presentation | Streamlit page | Collects questions and displays answers with citations |
| `src/dashboard_common.py` | Presentation support | Shared initializer | Configures pages, cached resources, sidebar and session defaults |
| `src/data_extractor.py` | Application | Extractor | Writes Oracle or simulator output to local exports |
| `src/security_audit.py` | Application | Auditor | Batches accounts and privileges and creates a report |
| `src/query_optimizer.py` | Application | Analyzer | Reads SQL exports and requests performance suggestions |
| `src/anomaly_detector.py` | Application | Analyzer | Classifies audit-log entries; no dedicated dashboard page |
| `src/backup_recommender.py` | Application | Recommender | Builds rule-based backup strategies and RMAN examples |
| `src/recovery_guide.py` | Application | Guide generator | Produces guidance for supported recovery scenarios |
| `src/llm_engine.py` | Application | Provider adapter | Loads prompts, calls LLMs, parses and validates JSON |
| `src/rag_setup.py` | Application | Retrieval service | Chunks, embeds, synchronizes, and searches knowledge documents |
| `src/oracle_connector.py` | Integration | Database adapter | Opens optional Oracle connections and reads database data |
| `src/mock_oracle.py` | Integration | Simulator | Supplies Oracle-shaped synthetic data |
| `data/documents/` | Data | Source corpus | Plain-text Oracle references for RAG |
| `data/oracle_exports/` | Data | File storage | Extracted data and generated reports |
| `data/chroma_db/` | Data | Vector storage | Persistent chunks and embeddings |
