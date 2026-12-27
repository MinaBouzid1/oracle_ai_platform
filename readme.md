# Oracle AI Platform

An academic Oracle administration assistant that combines a Streamlit interface, Oracle data exports, LLM analysis, and retrieval-augmented generation (RAG). The simulator supports development and tests without an Oracle database.

## What it does

- **Security:** reviews exported user and system-privilege rows in batches, combines deterministic checks with LLM findings, and saves a JSON report.
- **Performance:** reads SQL statistics and optional AWR exports, then displays LLM optimization suggestions for DBA review.
- **Backup and recovery:** produces rule-based RMAN strategy suggestions and recovery guidance.
- **Oracle assistant:** searches the local knowledge base and displays retrieved document sources with each answer.
- **Simulator:** generates sample exports without connecting to Oracle. A real Oracle connection is optional for data extraction.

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

Edit `.env` for the chosen LLM provider. The example defaults to Ollama with `OLLAMA_MODEL=llama2`; start Ollama and make that model available before making LLM requests. For a hosted provider, set `LLM_PROVIDER` and the corresponding API key. Never commit `.env`.

## Run

Start the multipage app from the repository root:

```bash
streamlit run src/dashboard.py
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

## Tests

The offline suite uses simulated Oracle/LLM/RAG dependencies and temporary directories:

```bash
python -m pytest -q
```

The current suite has **27 passing tests**. GitHub Actions runs it on pushes and pull requests using Python 3.10.

## Security and limitations

- LLM-generated SQL and RMAN examples are displayed as proposals; the application does not execute them. Review and test them before any manual use.
- Keep credentials in the ignored `.env`; do not put secrets in exports, prompts, or committed files. Use a least-privilege Oracle account.
- The security checks are heuristics plus model output, not a certified Oracle security scanner. The current audit reviews user and system-privilege exports; role-grant analysis is not included. The password-profile input is currently a constructed `DEFAULT` profile.
- Chat abstains when no context is supplied and the prompt asks it not to invent unsupported facts. There is no calibrated similarity threshold for detecting a retrieved but irrelevant context.
- Retrieval scores cover only the 30-question document-ranking set. The question labels still need review; the scores do not measure answer correctness or production performance.
- The dashboard is not a substitute for a DBA, backup validation, recovery drills, or security approval. Real Oracle connectivity and privileges vary by environment.

## Next steps

Review the evaluation labels, expand role/profile coverage and retrieval tests, add a calibrated relevance/abstention policy, and validate Oracle extraction and recovery recommendations in a controlled environment.
