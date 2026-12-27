"""Accueil de la plateforme; les modules sont dans le répertoire pages/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard_common import initialize_page
from project_paths import ORACLE_EXPORTS_DIR
from query_optimizer import QueryOptimizer


components = initialize_page("Accueil")
st.title("Oracle AI Platform")
st.write(
    "Plateforme d’assistance à l’administration Oracle avec analyse de "
    "performance, audit de sécurité et base documentaire RAG."
)

optimizer = QueryOptimizer(llm=components["llm"], rag=components["rag"])
metrics = optimizer.get_performance_metrics(
    data_dir=ORACLE_EXPORTS_DIR,
    timeframe_days=7,
)

if "error" in metrics:
    st.warning(f"Métriques indisponibles : {metrics['error']}")
else:
    columns = st.columns(4)
    columns[0].metric("Requêtes analysées", f"{metrics.get('total_queries', 0):,}")
    columns[1].metric("Requêtes lentes", f"{metrics.get('slow_queries_count', 0):,}")
    columns[2].metric(
        "Temps total",
        f"{metrics.get('total_execution_time_seconds', 0):.2f} s",
    )
    columns[3].metric(
        "Temps moyen",
        f"{metrics.get('avg_query_time_ms', 0):.0f} ms",
    )

    distribution = metrics.get("query_times_distribution", [])
    if distribution:
        st.subheader("Distribution des temps de réponse")
        figure = px.histogram(
            pd.DataFrame({"Durée (ms)": distribution}),
            x="Durée (ms)",
            nbins=20,
        )
        st.plotly_chart(figure, use_container_width=True)

st.subheader("État des modules")
status_columns = st.columns(4)
status_columns[0].metric("LLM", components["llm"].provider)
status_columns[1].metric("Chunks RAG", components["rag"].collection.count())
status_columns[2].metric("Mode Oracle", "Simulateur")
status_columns[3].metric(
    "Rapport sécurité",
    "Disponible" if st.session_state.security_results else "À lancer",
)

st.markdown(
    "Utilisez la navigation Streamlit pour ouvrir **Sécurité**, "
    "**Performance**, **Sauvegardes** ou **Assistant IA**."
)
