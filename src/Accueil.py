"""Accueil de la plateforme; les modules sont dans le répertoire pages/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard_common import initialize_page, render_home_actions
from project_paths import ORACLE_EXPORTS_DIR
from query_optimizer import QueryOptimizer


components = initialize_page("Accueil")
st.title("Tableau de bord")
st.caption(
    "Vue d’ensemble des performances, des modules Oracle et de leur état."
)

optimizer = QueryOptimizer(llm=components["llm"], rag=components["rag"])
with st.spinner("Chargement des métriques de performance..."):
    metrics = optimizer.get_performance_metrics(
        data_dir=ORACLE_EXPORTS_DIR,
        timeframe_days=7,
    )

metric_values = (
    [None, None, None, None]
    if "error" in metrics
    else [
        f"{metrics.get('total_queries', 0):,}".replace(",", " "),
        f"{metrics.get('slow_queries_count', 0):,}".replace(",", " "),
        f"{metrics.get('total_execution_time_seconds', 0):.2f} s",
        f"{metrics.get('avg_query_time_ms', 0):.0f} ms",
    ]
)
if "error" in metrics:
    st.warning(f"Métriques indisponibles : {metrics['error']}")

metric_labels = [
    "Requêtes analysées",
    "Requêtes lentes",
    "Temps total",
    "Temps moyen",
]
for column, label, value in zip(st.columns(4), metric_labels, metric_values):
    column.metric(label, value if value is not None else "—")

distribution = metrics.get("query_times_distribution", [])
if distribution:
    st.subheader("Distribution des temps de réponse")
    figure = px.histogram(
        pd.DataFrame({"Durée (ms)": distribution}),
        x="Durée (ms)",
        nbins=20,
        color_discrete_sequence=["#C74634"],
    )
    figure.update_layout(
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"color": "#1F2937", "family": "sans-serif"},
    )
    figure.update_xaxes(
        gridcolor="#E5E7EB",
        title_text="Durée (ms)",
        tickfont={"color": "#374151"},
        title_font={"color": "#1F2937"},
    )
    figure.update_yaxes(
        gridcolor="#E5E7EB",
        title_text="Nombre de requêtes",
        tickfont={"color": "#374151"},
        title_font={"color": "#1F2937"},
    )
    st.plotly_chart(figure, width="stretch")
elif "error" in metrics:
    st.info(
        "Le graphique est indisponible tant que ces métriques ne peuvent pas "
        "être calculées."
    )
else:
    st.info("Aucune donnée de durée de requête à afficher pour cette période.")

st.subheader("État des modules")
status_cards = st.columns(4)
status_cards[0].metric("Fournisseur LLM", components["llm"].provider.capitalize())
status_cards[1].metric("Passages RAG", components["rag"].collection.count())
status_cards[2].metric(
    "Mode Oracle",
    "Simulateur" if components["extractor"].use_mock else "Oracle réel",
)
status_cards[3].metric(
    "Rapport de sécurité",
    "Disponible" if st.session_state.security_results else "À lancer",
)

render_home_actions(components)
