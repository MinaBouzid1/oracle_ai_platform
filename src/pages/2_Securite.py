import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import plotly.graph_objects as go
import streamlit as st

from dashboard_common import initialize_page
from project_paths import ORACLE_EXPORTS_DIR
from security_audit import SecurityAuditor


components = initialize_page("Sécurité")
st.title("Audit de sécurité Oracle")
st.write(
    "Analyse des comptes, privilèges système, rôles et profils de mot de passe, "
    "avec règles déterministes et compléments du modèle."
)

actions = st.columns(2)
if actions[0].button("Lancer un audit complet", type="primary"):
    try:
        with st.spinner("Analyse des comptes, privilèges, rôles et profils..."):
            auditor = SecurityAuditor(
                llm=components["llm"],
                rag=components["rag"],
            )
            st.session_state.security_results = auditor.audit_full(
                ORACLE_EXPORTS_DIR
            )
        st.success("Audit terminé.")
    except (ValueError, OSError, RuntimeError, ConnectionError) as error:
        st.error(f"Échec de l’audit : {error}")

if actions[1].button("Charger le dernier rapport"):
    report_files = list((Path(ORACLE_EXPORTS_DIR) / "reports").glob(
        "security_audit_*.json"
    ))
    if not report_files:
        st.warning("Aucun rapport d’audit sauvegardé.")
    else:
        latest_report = max(report_files, key=lambda path: path.stat().st_mtime)
        try:
            st.session_state.security_results = json.loads(
                latest_report.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            st.error(f"Impossible de charger le rapport : {error}")

results = st.session_state.security_results
if not results:
    st.info("Lancez un audit ou chargez un rapport existant.")
else:
    score = results.get("score_global", 0)
    summary = results.get("resume", {})
    st.subheader("Synthèse")
    score_column, risks_column = st.columns([2, 1])
    with score_column:
        figure = go.Figure(
            go.Indicator(
                mode="gauge+number",
                value=score,
                title={"text": "Score de sécurité"},
                gauge={
                    "axis": {"range": [0, 100]},
                    "steps": [
                        {"range": [0, 40], "color": "#ef4444"},
                        {"range": [40, 60], "color": "#f59e0b"},
                        {"range": [60, 80], "color": "#6366f1"},
                        {"range": [80, 100], "color": "#10b981"},
                    ],
                },
            )
        )
        figure.update_layout(height=280, margin=dict(t=40, b=10))
        st.plotly_chart(figure, use_container_width=True)
    with risks_column:
        st.metric("Risques détectés", summary.get("total_risques", 0))
        st.metric("Critiques", summary.get("risques_critiques", 0))
        st.metric("Élevés", summary.get("risques_hauts", 0))
        st.metric("Moyens", summary.get("risques_moyens", 0))

    st.subheader("Résultats par catégorie")
    for category, audit in results.get("audits", {}).items():
        with st.expander(category.title()):
            if audit.get("error"):
                st.warning(audit["error"])
                continue
            st.caption(
                f"Score : {audit.get('score_securite', 'N/A')}/100 | "
                f"Enregistrements audités : "
                f"{audit.get('nombre_enregistrements_audites', 'N/A')} | "
                f"Lots LLM : {audit.get('nombre_lots_llm', 'N/A')}"
            )
            for risk in audit.get("risques", []):
                st.warning(
                    f"**{risk.get('severite', 'inconnue').upper()} — "
                    f"{risk.get('titre', 'Risque')}**\n\n"
                    f"{risk.get('description', '')}\n\n"
                    f"Recommandation : {risk.get('recommandation', 'N/A')}"
                )
            for point in audit.get("points_positifs", []):
                st.success(point)

    for risk in summary.get("top_3_risques", []):
        st.markdown(
            f"- **{risk.get('severite', '').upper()} — "
            f"{risk.get('titre', 'Risque')}** ({risk.get('source', 'N/A')})"
        )
