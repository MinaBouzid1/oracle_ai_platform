# Oracle AI Platform

An academic Oracle administration assistant that combines a Streamlit interface, Oracle data exports, LLM analysis, and retrieval-augmented generation (RAG). The simulator supports development and tests without an Oracle database.

## What it does

- **Security:** reviews exported accounts, system privileges, role grants, and password profiles, combines deterministic checks with optional LLM findings, and saves a JSON report. The local-rules mode works without an LLM and labels reports accordingly.
- **Performance:** reads SQL statistics and optional AWR exports, then displays LLM optimization suggestions for DBA review.
- **Backup and recovery:** produces rule-based RMAN strategy suggestions and recovery guidance.
- **Oracle assistant:** searches the local knowledge base and displays retrieved document sources with each answer.
- **Simulator:** generates sample exports without connecting to Oracle. A real Oracle connection is optional for data extraction.

## Current screenshots

Captured from the running Streamlit app using simulator data:

| Home | Performance |
|---|---|
| ![Home dashboard with metrics from simulator exports](images/current-home.png) | ![Performance metrics calculated from simulator exports](images/current-performance.png) |

| Security | Oracle assistant |
|---|---|
| ![Completed local-rules security audit on simulator exports](images/current-security.png) | ![Oracle assistant ready state, with no answer generated](images/current-assistant.png) |

Screenshots were captured from the running app with simulator data. The assistant capture shows its ready state; no answer was generated.

See the [five-minute demo scenario](docs/demo.md).

## Architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph UI["Streamlit interface"]
        Home["Home dashboard"]
        Security["Security page"]
        Performance["Performance page"]
        Backup["Backup and recovery page"]
        Chat["RAG assistant page"]
    end
    subgraph App["Python application"]
        Extractor["Data extractor"]
        Auditor["Security auditor"]
        Optimizer["Query optimizer"]
        BackupLogic["Backup and recovery modules"]
        RAG["RAG retrieval"]
        LLM["LLM engine"]
        Embed["Sentence Transformers"]
    end
    subgraph Local["Local data"]
        Exports[("CSV and JSON exports")]
        Chroma[("ChromaDB")]
        Docs["Oracle knowledge documents"]
    end
    subgraph Optional["Optional services"]
        Oracle["Oracle Database"]
        Provider["Ollama or hosted LLM API"]
    end

    Home -->|"reads metrics"| Optimizer
    Security -->|"audits exports"| Auditor
    Performance -->|"analyzes SQL exports"| Optimizer
    Backup -->|"requests strategy or guide"| BackupLogic
    Chat -->|"retrieves context"| RAG
    Chat -->|"generates answers"| LLM
    Extractor -->|"writes exports"| Exports
    Extractor -.->|"optional extraction"| Oracle
    Auditor -->|"reads"| Exports
    Optimizer -->|"reads"| Exports
    Auditor -->|"uses"| RAG
    Optimizer -->|"uses"| RAG
    BackupLogic -.->|"generates recovery guidance"| LLM
    RAG -->|"embeds documents"| Embed
    RAG -->|"indexes and searches"| Chroma
    Docs -->|"source corpus"| RAG
    LLM -->|"completion requests"| Provider
```

See [ARCHITECTURE.md](./ARCHITECTURE.md) for component flows, indexing details, configuration, and limitations.

## Requirements and installation

- Python 3.10 (the version used by the GitHub Actions test workflow).
- A supported LLM provider: local Ollama, Groq, OpenAI, or Anthropic.
- Internet access on first RAG startup to download the configured embedding model, unless it is already cached.
- Oracle Database is **not** required when using the simulator.

From the repository root:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

On macOS or Linux, activate with `source venv/bin/activate` and copy the template with `cp .env.example .env`.

Edit `.env` for the chosen LLM provider. The example defaults to Ollama with `OLLAMA_MODEL=qwen2.5:7b`; start Ollama and run `ollama pull qwen2.5:7b` before making LLM requests. For a hosted provider, set `LLM_PROVIDER` and the corresponding API key. Never commit `.env`.

## Run

Start the multipage app from the repository root:

```bash
streamlit run src/Accueil.py
```

It is also possible to generate simulator exports and initialize the local vector index first:

```bash
python src/data_extractor.py --quick --mode mock
python src/rag_setup.py
```

The Windows `run.bat` and POSIX `run.sh` scripts prepare local directories and launch Streamlit. The dashboard refresh action uses the simulator. To extract from a real Oracle database, configure `ORACLE_HOST`, `ORACLE_PORT`, `ORACLE_SERVICE`, `ORACLE_USER`, and `ORACLE_PASSWORD`, then explicitly run `python src/data_extractor.py --quick --mode oracle`. Grant only the read access required by the extractor.

## Configuration

The `.env.example` template documents the supported settings:

| Setting | Purpose |
|---|---|
| `LLM_PROVIDER` | `ollama`, `groq`, `openai`, or `claude` |
| `OLLAMA_MODEL`, `GROQ_MODEL` | Model names for the corresponding provider |
| `GROQ_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Credentials for hosted providers |
| `RAG_EMBEDDING_MODEL` | Embedding model; the evaluated default is `intfloat/multilingual-e5-small` |
| `ORACLE_HOST`, `ORACLE_PORT`, `ORACLE_SERVICE`, `ORACLE_USER`, `ORACLE_PASSWORD` | Optional real Oracle connection |

## Retrieval evaluation

The evaluation script ranks source documents for 30 French questions in [eval/questions.jsonl](./eval/questions.jsonl). The expected-document labels are a draft for human review. The recorded run is in [eval/results.json](./eval/results.json).

| Model and chunking | Hit@3 | Hit@5 | MRR |
|---|---:|---:|---:|
| Historical `all-MiniLM-L6-v2` and historical paragraph chunks | 70.0% | 83.3% | 58.7% |
| `paraphrase-multilingual-MiniLM-L12-v2` and heading-aware chunks | 76.7% | 83.3% | 60.4% |
| `intfloat/multilingual-e5-small` and heading-aware chunks | 80.0% | 80.0% | 75.1% |

E5 is the configured candidate because it had the best MRR and Hit@3 among the candidates on this set; its Hit@5 was lower than the historical baseline. The baseline uses the old chunker, while both candidates use the new one, so this is not an isolated estimate of the embedding-model change. Re-run after reviewing the labels:

```bash
python eval/evaluate_retrieval.py --output eval/results.json
```

## Current evaluation results

| Evaluation | Dataset / method | Result |
|---|---|---|
| Dense retrieval | E5; 30 French ranking questions | Hit@3 80.0%; Hit@5 80.0%; MRR 75.1% |
| Hybrid candidate | Dense vs. BM25/RRF on the same set | Hybrid Hit@3 80.0%, Hit@5 83.3%, MRR 71.8%; not retained because MRR regressed from dense's 75.1% |
| Relevance cutoff | E5; 30-question holdout (15 in-scope, 15 off-topic); cutoff 0.840408 | 29/30 correct (96.7%): 14/15 in-scope accepted, 15/15 off-topic rejected |
| Oracle XE before-index baseline | Five static SELECTs; five timed runs per query | All observed plans used full table scans; medians below |
| Automated tests | `python -m pytest -q` | 52 passed; one third-party deprecation warning |

**Question-review status:** the 30-question retrieval-ranking labels are still draft and have not been confirmed as reviewed by the user. The separate relevance calibration used 30 in-scope and 30 off-topic French questions; it does not establish that the ranking labels were user-reviewed. The answer-evaluation sheet is also ungraded.

The Oracle XE timings are a local demo baseline, not production performance. No after-index measurements are available because no candidate index was manually approved and applied.

| Query | Plan observed before index | Median |
|---|---|---:|
| Q1 recent orders by status | Full scan of `ORDERS` | 16.477 ms |
| Q2 pending orders by customer | Full scan of `ORDERS` | 39.478 ms |
| Q3 North-region recent sales | Full scans of `CUSTOMERS` and `ORDERS` | 16.845 ms |
| Q4 product order counts | Full scan of `ORDER_ITEMS` | 14.445 ms |
| Q5 high-value recent orders | Full scan of `ORDERS` | 81.970 ms |

The raw Oracle plans and timings are in [eval/oracle_performance_before.json](./eval/oracle_performance_before.json). Candidate index DDLs are comments in [scripts/oracle_demo_index_candidates.sql](./scripts/oracle_demo_index_candidates.sql); the benchmark never applies them.

## Tests

The offline suite uses simulated Oracle/LLM/RAG dependencies and temporary directories:

```bash
python -m pytest -q
```

The current suite has **52 passing tests**. GitHub Actions runs it on pushes and pull requests using Python 3.10.

## Security and limitations

- LLM-generated SQL and RMAN examples are displayed as proposals; the application does not execute them. Review and test them before any manual use.
- Keep credentials in the ignored `.env`; do not put secrets in exports, prompts, or committed files. Use a least-privilege Oracle account.
- The security checks are heuristics plus model output, not a certified Oracle security scanner. Real Oracle extraction exports account roles and password-profile limits from `DBA_ROLE_PRIVS` and `DBA_PROFILES`; the simulator produces separate synthetic fixtures.
- Chat abstains when no context is supplied or retrieved chunks score below 0.840408 cosine relevance. Chroma's default squared-L2 distance on normalized embeddings is converted with `1 - distance / 2`. The cutoff was selected on 30 French calibration questions and measured on a separate 30-question holdout; run `python eval/calibrate_relevance.py` to reproduce the scores in `eval/relevance_threshold_results.json`.
- Retrieval scores cover only the 30-question document-ranking set. The question labels still need review; the scores do not measure answer correctness or production performance.
- The dashboard is not a substitute for a DBA, backup validation, recovery drills, or security approval. Real Oracle connectivity and privileges vary by environment.

