import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard_common import initialize_page
from project_paths import ORACLE_EXPORTS_DIR
from query_optimizer import QueryOptimizer


components = initialize_page("Accueil")
st.title("Oracle AI Platform")
st.write("Vue d’ensemble des outils d’administration Oracle.")

optimizer = QueryOptimizer(
    llm=components["llm"],
    rag=components["rag"],
)
metrics = optimizer.get_performance_metrics(
    data_dir=ORACLE_EXPORTS_DIR,
    timeframe_days=7,
)

if "error" in metrics:
    st.warning(f"Métriques indisponibles : {metrics['error']}")
else:
    columns = st.columns(4)
    columns[0].metric(
        "Requêtes analysées",
        f"{metrics.get('total_queries', 0):,}",
    )
    columns[1].metric(
        "Requêtes lentes",
        f"{metrics.get('slow_queries_count', 0):,}",
    )
    columns[2].metric(
        "Temps total",
        f"{metrics.get('total_execution_time_seconds', 0):.1f} s",
    )
    columns[3].metric(
        "Temps moyen",
        f"{metrics.get('avg_query_time_ms', 0):.0f} ms",
    )

    distribution = metrics.get("query_times_distribution", [])
    if distribution:
        st.subheader("Distribution des temps de réponse")
        chart_data = pd.DataFrame({"Durée (ms)": distribution})
        figure = px.histogram(chart_data, x="Durée (ms)", nbins=20)
        st.plotly_chart(figure, use_container_width=True)

st.subheader("Modules")
st.markdown(
    "- **Sécurité** : audit des utilisateurs, privilèges et profils.\n"
    "- **Performance** : métriques et recommandations SQL à examiner.\n"
    "- **Sauvegardes** : recommandations RMAN et guides de restauration.\n"
    "- **Assistant IA** : questions documentaires avec citations RAG."
)

if st.session_state.security_results:
    st.info("Un rapport de sécurité est prêt dans la page Sécurité.")
