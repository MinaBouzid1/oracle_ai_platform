import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from backup_recommender import BackupRecommender
from dashboard_common import initialize_page
from recovery_guide import RecoveryGuide


components = initialize_page("Sauvegardes")
st.title("Sauvegardes et restauration")
st.caption(
    "Définissez vos objectifs de reprise pour obtenir une stratégie de "
    "sauvegarde ou un guide de restauration."
)
tab_backup, tab_recovery = st.tabs(
    ["Stratégie de sauvegarde", "Guide de restauration"]
)

with tab_backup:
    with st.form("backup_form"):
        first_column, second_column = st.columns(2)
        with first_column:
            rpo = st.selectbox(
                "Objectif de perte de données (RPO)",
                ["15 minutes", "1 heure", "4 heures", "1 jour"],
            )
            rto = st.selectbox(
                "Objectif de reprise (RTO)",
                ["1 heure", "4 heures", "8 heures", "1 jour"],
            )
            database_size = st.text_input("Taille de la base", "100GB")
        with second_column:
            criticality = st.selectbox(
                "Criticité", ["critique", "haute", "moyenne", "faible"]
            )
            budget_values = ["illimite", "eleve", "moyen", "limite"]
            budget_labels = {
                "illimite": "Illimité",
                "eleve": "Élevé",
                "moyen": "Moyen",
                "limite": "Limité",
            }
            budget = st.selectbox(
                "Budget",
                budget_values,
                format_func=lambda value: budget_labels[value],
            )
            volume_values = ["tres eleve", "eleve", "moyen", "faible"]
            volume_labels = {
                "tres eleve": "Très élevé",
                "eleve": "Élevé",
                "moyen": "Moyen",
                "faible": "Faible",
            }
            transaction_volume = st.selectbox(
                "Volume de transactions",
                volume_values,
                format_func=lambda value: volume_labels[value],
            )
        submit_strategy = st.form_submit_button(
            "Générer une recommandation",
            type="primary",
        )

    if submit_strategy:
        try:
            with st.spinner("Préparation de la stratégie de sauvegarde..."):
                recommender = BackupRecommender(
                    llm=components["llm"],
                    rag=components["rag"],
                )
                st.session_state.backup_strategy = (
                    recommender.recommend_strategy(
                        rpo=rpo,
                        rto=rto,
                        db_size=database_size,
                        criticality=criticality,
                        budget=budget,
                        transaction_volume=transaction_volume,
                    )
                )
        except (ValueError, RuntimeError, ConnectionError) as error:
            st.error(f"Échec de la recommandation : {error}")

    strategy = st.session_state.backup_strategy
    if strategy:
        st.subheader("Stratégie recommandée")
        st.markdown(f"**{strategy.get('strategie_recommandee', 'Stratégie')}**")
        st.write(strategy.get("justification", ""))
        st.subheader("Paramètres")
        details = st.columns(3)
        details[0].metric("Type", strategy.get("type_backup", "N/A"))
        details[1].metric("Rétention", strategy.get("retention", "N/A"))
        details[2].metric("Coût estimé", strategy.get("cout_estime", "N/A"))
        if strategy.get("stockage"):
            st.write(f"**Stockage suggéré :** {strategy['stockage']}")
        frequencies = strategy.get("frequence", {})
        if frequencies:
            st.subheader("Fréquence des sauvegardes")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Type": kind.replace("_", " ").title(),
                            "Fréquence": frequency,
                        }
                        for kind, frequency in frequencies.items()
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
        scripts = strategy.get("scripts", {})
        if scripts:
            st.warning(
                "Les scripts RMAN sont fournis à titre de recommandation et "
                "ne sont pas exécutés par la plateforme."
            )
            st.subheader("Scripts RMAN proposés")
            for name, script in scripts.items():
                with st.expander(name.replace("_", " ").title()):
                    st.code(script, language="sql")
    elif not submit_strategy:
        st.info("Renseignez les objectifs de reprise pour préparer une stratégie.")

with tab_recovery:
    scenario_map = {
        "Restauration complète après crash": (
            "complete_restore",
            {
                "has_rman_backups": True,
                "has_archive_logs": True,
                "last_backup_date": "2024-01-15",
                "target": "latest",
            },
        ),
        "Récupération à un instant donné (PITR)": (
            "point_in_time",
            {
                "target_time": "2024-01-15 14:30:00",
                "tablespaces": ["USERS"],
                "has_archive_logs": True,
            },
        ),
        "Récupération de table": (
            "table_recovery",
            {
                "table_name": "EMPLOYEES",
                "action": "DROP",
                "incident_time": "2024-01-15 10:00:00",
                "flashback_enabled": True,
            },
        ),
        "Récupération de tablespace": (
            "tablespace_recovery",
            {
                "tablespace_name": "USERS",
                "reason": "corruption",
                "has_backup": True,
            },
        ),
    }
    scenario = st.selectbox("Scénario", list(scenario_map))
    if st.button("Générer le guide", type="primary"):
        scenario_key, details = scenario_map[scenario]
        try:
            with st.spinner("Préparation du guide de restauration..."):
                guide = RecoveryGuide(
                    llm=components["llm"],
                    rag=components["rag"],
                )
                st.session_state.recovery_playbook = guide.generate_playbook(
                    scenario_key,
                    details,
                )
        except (ValueError, RuntimeError, ConnectionError) as error:
            st.error(f"Échec de la génération du guide : {error}")

    playbook = st.session_state.recovery_playbook
    if playbook:
        st.subheader("Synthèse du guide")
        metadata = playbook.get("metadata", {})
        columns = st.columns(3)
        columns[0].metric(
            "Durée estimée",
            metadata.get("estimated_duration", "N/A"),
        )
        columns[1].metric("Niveau de risque", metadata.get("risk_level", "N/A"))
        columns[2].metric(
            "Prérequis",
            len(metadata.get("prerequisites", [])),
        )
        st.subheader("Prérequis")
        prerequisites = metadata.get("prerequisites", [])
        if prerequisites:
            for prerequisite in prerequisites:
                st.write(f"- {prerequisite}")
        else:
            st.info("Aucun prérequis particulier n’a été indiqué.")
        st.subheader("Procédure proposée")
        st.text_area(
            "Procédure proposée",
            playbook.get("content", "Contenu indisponible"),
            height=400,
        )
        st.warning(
            "Vérifiez le guide avec un DBA et validez l’environnement avant "
            "d’exécuter une procédure de restauration."
        )
    else:
        st.info("Choisissez un scénario pour préparer un guide de restauration.")
