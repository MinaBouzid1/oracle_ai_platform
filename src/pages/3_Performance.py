import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard_common import initialize_page
from project_paths import ORACLE_EXPORTS_DIR
from query_optimizer import QueryOptimizer


def _format_elapsed_time(metrics):
    elapsed_columns = (
        ("ELAPSED_TIME_SEC", 1, "s"),
        ("TOTAL_ELAPSED_SEC", 1, "s"),
        ("ELAPSED_TIME_MS", 1000, "s"),
        ("ELAPSED_TIME", 1_000_000, "s"),
        ("ELAPSED_TIME_MICRO", 1_000_000, "s"),
    )
    for column, divisor, unit in elapsed_columns:
        value = metrics.get(column)
        if value is not None:
            try:
                return f"{float(value) / divisor:.2f} {unit}"
            except (TypeError, ValueError):
                return "Indisponible"
    return "Indisponible"


components = initialize_page("Performance")
st.title("Analyse des performances")
st.caption(
    "Suivez les métriques et examinez les requêtes lentes ainsi que leurs pistes "
    "d’optimisation."
)
st.info(
    "Les recommandations SQL sont des propositions à vérifier par un DBA. "
    "La plateforme ne les exécute jamais."
)

optimizer = QueryOptimizer(llm=components["llm"], rag=components["rag"])
actions = st.columns(2)
if actions[0].button("Calculer les métriques", type="primary"):
    with st.spinner("Calcul des métriques de performance..."):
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
if metrics is None:
    st.info("Calculez les métriques pour afficher les indicateurs de performance.")
elif "error" in metrics:
    st.error(f"Métriques indisponibles : {metrics['error']}")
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
    else:
        st.info("Aucune distribution de temps disponible pour cette période.")

results = st.session_state.optimization_results
if results is None:
    st.info("Analysez les requêtes lentes pour afficher leur détail et les pistes proposées.")
elif not results:
    st.info("Aucune requête ne correspond au seuil choisi.")
else:
    valid_results = []
    for result in results:
        if "error" in result:
            st.error(result["error"])
        else:
            valid_results.append(result)

    if valid_results:
        st.subheader("Requêtes lentes détectées")
        query_rows = []
        for result in valid_results:
            metrics_row = result.get("metrics") or {}
            query_rows.append(
                {
                    "SQL_ID": result.get("sql_id", "Inconnu"),
                    "Exécutions": metrics_row.get("EXECUTIONS", "—"),
                    "Durée cumulée": _format_elapsed_time(metrics_row),
                    "Résumé": result.get(
                        "resume",
                        result.get("explanation", "Analyse indisponible"),
                    ),
                }
            )
        st.dataframe(
            pd.DataFrame(query_rows),
            width="stretch",
            hide_index=True,
        )

        for index, result in enumerate(valid_results, start=1):
            with st.expander(
                f"SQL_ID {result.get('sql_id', 'inconnu')}",
                expanded=index == 1,
            ):
                st.subheader("Requête SQL")
                st.code(
                    result.get("sql_text", "Texte SQL indisponible"),
                    language="sql",
                )
                st.subheader("Analyse")
                st.write(
                    result.get(
                        "resume",
                        result.get("explanation", "Analyse indisponible"),
                    )
                )
                recommendations = result.get("optimisations", [])
                if not recommendations:
                    recommendations = result.get("recommendations", [])
                if recommendations:
                    st.subheader("Pistes d’optimisation")
                    for recommendation in recommendations:
                        st.markdown(
                            f"**{recommendation.get('titre', 'Recommandation')}**"
                        )
                        st.write(recommendation.get("description", ""))
                        if recommendation.get("implementation"):
                            st.code(
                                recommendation["implementation"],
                                language="sql",
                            )
                else:
                    st.info("Aucune piste d’optimisation n’est disponible.")
                st.warning(
                    "Aucun SQL affiché ci-dessus n’a été exécuté. "
                    "Vérifiez chaque proposition avant toute exécution manuelle."
                )
