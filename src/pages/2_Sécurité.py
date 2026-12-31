import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from dashboard_common import initialize_page
from project_paths import ORACLE_EXPORTS_DIR
from security_audit import SecurityAuditor


components = initialize_page("Sécurité")
st.title("Audit de sécurité Oracle")
st.caption(
    "Analyse des comptes, privilèges système, rôles et profils de mot de passe, "
    "avec des règles locales et, en option, des compléments du modèle."
)

use_llm = st.checkbox(
    "Compléter avec l’IA locale/hébergée (nécessite un modèle configuré)",
    value=False,
)
if not use_llm:
    st.info(
        "Mode local : l’audit utilise uniquement les règles déterministes. "
        "Le modèle IA n’est pas requis."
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
                ORACLE_EXPORTS_DIR,
                use_llm=use_llm,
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
    if results.get("analysis_mode") == "rules_only":
        st.warning(
            "Ce rapport utilise uniquement les règles déterministes locales; "
            "il ne contient pas d’analyse IA et ne remplace pas une revue DBA."
        )
    score = results.get("score_global", 0)
    summary = results.get("resume", {})
    st.subheader("Synthèse")
    score_column, level_column = st.columns(2)
    score_column.metric("Score global", f"{score:.0f}/100")

    level = str(results.get("niveau_risque_global", "inconnu")).lower()
    risk_classes = {
        "faible": "risk-badge--low",
        "moyen": "risk-badge--medium",
        "haut": "risk-badge--high",
        "critique": "risk-badge--critical",
    }
    risk_labels = {
        "faible": "Faible",
        "moyen": "Moyen",
        "haut": "Élevé",
        "critique": "Critique",
    }
    level_label = risk_labels.get(level, "Inconnu")
    level_class = risk_classes.get(level, "risk-badge--unknown")
    level_column.markdown(
        f'<div class="risk-badge {level_class}">'
        f"<span>Niveau de risque</span><strong>{level_label}</strong></div>",
        unsafe_allow_html=True,
    )

    count_columns = st.columns(4)
    count_columns[0].metric(
        "Risques détectés",
        summary.get("total_risques", 0),
    )
    count_columns[1].metric("Critiques", summary.get("risques_critiques", 0))
    count_columns[2].metric("Élevés", summary.get("risques_hauts", 0))
    count_columns[3].metric("Moyens", summary.get("risques_moyens", 0))

    findings = []
    for category, audit in results.get("audits", {}).items():
        if audit.get("error"):
            continue
        for risk in audit.get("risques", []):
            severity = str(risk.get("severite", "inconnue"))
            findings.append(
                {
                    "severity": severity.lower(),
                    "Catégorie": category.replace("_", " ").title(),
                    "Sévérité": severity.capitalize(),
                    "Constat": risk.get("titre", "Risque"),
                    "Description": risk.get("description", ""),
                    "Recommandation": risk.get("recommandation", "N/A"),
                }
            )

    st.subheader("Constats")
    if findings:
        severity_filter = st.selectbox(
            "Filtrer par sévérité",
            ["Toutes", "critique", "haute", "moyenne", "faible", "inconnue"],
            format_func=lambda value: (
                "Toutes les sévérités" if value == "Toutes" else value.capitalize()
            ),
        )
        visible_findings = [
            finding
            for finding in findings
            if severity_filter == "Toutes"
            or finding["severity"] == severity_filter
        ]
        table_rows = [
            {
                column: finding[column]
                for column in (
                    "Catégorie",
                    "Sévérité",
                    "Constat",
                    "Description",
                    "Recommandation",
                )
            }
            for finding in visible_findings
        ]
        if table_rows:
            st.dataframe(
                pd.DataFrame(table_rows),
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("Aucun constat ne correspond à cette sévérité.")
    else:
        st.info("Aucun constat de risque dans les analyses complétées.")

    st.subheader("Détails des analyses")
    for category, audit in results.get("audits", {}).items():
        with st.expander(category.replace("_", " ").title()):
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
                    f"**{str(risk.get('severite', 'inconnue')).upper()} — "
                    f"{risk.get('titre', 'Risque')}**\n\n"
                    f"{risk.get('description', '')}\n\n"
                    f"Recommandation : {risk.get('recommandation', 'N/A')}"
                )
            for point in audit.get("points_positifs", []):
                st.success(point)
