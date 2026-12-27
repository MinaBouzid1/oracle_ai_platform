import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard_common import initialize_page
from project_paths import ORACLE_EXPORTS_DIR
from query_optimizer import QueryOptimizer


components = initialize_page("Performance")
st.title("Analyse des performances")
st.info(
    "Les recommandations SQL sont des propositions à vérifier par un DBA. "
    "La plateforme ne les exécute jamais."
)

optimizer = QueryOptimizer(llm=components["llm"], rag=components["rag"])
actions = st.columns(2)
if actions[0].button("Calculer les métriques", type="primary"):
    st.session_state.performance_metrics = optimizer.get_performance_metrics(
        data_dir=ORACLE_EXPORTS_DIR,
        timeframe_days=7,
    )

if actions[1].button("Analyser les requêtes lentes", type="primary"):
    try:
        with st.spinner("Analyse des exports disponibles..."):
            st.session_state.optimization_results = (
                optimizer.analyze_slow_queries_from_file(
                    data_dir=ORACLE_EXPORTS_DIR,
                    top_n=5,
                    threshold_elapsed=500000,
                )
            )
    except (ValueError, OSError, RuntimeError, ConnectionError) as error:
        st.error(f"Échec de l’analyse SQL : {error}")

metrics = st.session_state.performance_metrics
if metrics:
    if "error" in metrics:
        st.warning(metrics["error"])
    else:
        st.subheader("Métriques globales")
        cards = st.columns(4)
        cards[0].metric(
            "Temps total",
            f"{metrics.get('total_execution_time_seconds', 0):.2f} s",
        )
        cards[1].metric(
            "Temps moyen",
            f"{metrics.get('avg_query_time_ms', 0):.0f} ms",
        )
        cards[2].metric("Requêtes", metrics.get("total_queries", 0))
        cards[3].metric("Requêtes lentes", metrics.get("slow_queries_count", 0))

        distribution = metrics.get("query_times_distribution", [])
        if distribution:
            figure = px.histogram(
                pd.DataFrame({"Durée (ms)": distribution}),
                x="Durée (ms)",
                nbins=20,
            )
            st.plotly_chart(figure, use_container_width=True)

results = st.session_state.optimization_results
if results is not None:
    if not results:
        st.info("Aucune requête ne correspond au seuil choisi.")
    for index, result in enumerate(results, start=1):
        if "error" in result:
            st.error(result["error"])
            continue
        with st.expander(
            f"Requête {index} — {result.get('sql_id', 'sans SQL_ID')}",
            expanded=index == 1,
        ):
            st.subheader("Requête source")
            st.code(result.get("sql_text", "Texte SQL indisponible"), language="sql")
            st.subheader("Analyse")
            st.write(result.get("resume", "Analyse indisponible"))
            for recommendation in result.get("optimisations", []):
                st.markdown(f"**{recommendation.get('titre', 'Recommandation')}**")
                st.write(recommendation.get("description", ""))
                if recommendation.get("implementation"):
                    st.code(recommendation["implementation"], language="sql")
            st.warning(
                "Aucun SQL affiché ci-dessus n’a été exécuté. "
                "Vérifiez chaque proposition avant toute exécution manuelle."
            )
