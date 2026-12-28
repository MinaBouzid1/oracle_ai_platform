# Five-minute simulator demo

## Prepare before the demo

From a clean checkout, install the pinned packages and prepare local data:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python src/data_extractor.py --quick --mode mock
python src/rag_setup.py
streamlit run src/dashboard.py
```

The first RAG setup may download `intfloat/multilingual-e5-small`. Configure and
start the selected LLM provider before demonstrating generated audits,
recommendations, or chat responses. The simulator and dashboard metrics do not
need an Oracle database.

## Run of show

| Time | Demo |
|---|---|
| 0:00–1:00 | Open **Accueil**. Point out that the dashboard is reading the simulator's SQL statistics and showing query counts, response-time metrics, and the distribution chart. |
| 1:00–2:00 | Open **Performance** and select **Calculer les métriques**. Explain that SQL suggestions are review-only; the application does not execute them. |
| 2:00–3:00 | Open **Sécurité**. Show the audit entry point and explain that account, system-privilege, role-grant, and password-profile exports are analyzed. Run the audit only when an LLM provider is configured. |
| 3:00–4:00 | Open **Sauvegardes et restauration**. Choose an RPO/RTO and submit a recommendation. Emphasize that the RMAN examples are proposals and are not run by the app. |
| 4:00–5:00 | Open **Assistant IA**. Ask an Oracle question, review the cited sources, then try an unrelated question to demonstrate the relevance-based abstention. This step requires a configured LLM provider. |

## Optional Oracle XE benchmark

The Oracle XE setup is separate from the five-minute simulator flow. Copy
`.env.example` to `.env.oracle-demo`, set unique 16–30-character alphanumeric
values for `ORACLE_SYSTEM_PASSWORD`, `DEMO_OWNER_PASSWORD`, and
`APP_READONLY_PASSWORD`, then start XE with:

```powershell
docker compose --env-file .env.oracle-demo up -d
```

The app account is read-only. The five benchmark queries are static SELECTs;
the benchmark records an explain plan and repeated timings but never applies
index DDL. Review [the candidate index statements](../scripts/oracle_demo_index_candidates.sql)
and manually apply only an index you approve before capturing an `after` run.
Never use an LLM-generated statement as benchmark input.
