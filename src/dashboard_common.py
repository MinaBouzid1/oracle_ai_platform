"""Shared setup and presentation helpers for the Streamlit pages."""

from pathlib import Path

import streamlit as st

from data_extractor import OracleDataExtractor
from llm_engine import LLMEngine
from rag_setup import OracleRAGSystem
from security_audit import SecurityAuditor


def _create_components():
    return {
        "llm": LLMEngine(),
        "rag": OracleRAGSystem(),
        "extractor": OracleDataExtractor(use_mock=True),
    }


def initialize_page(page_title):
    st.set_page_config(
        page_title=f"{page_title} | Oracle AI Platform",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    stylesheet = Path(__file__).with_name("dashboard.css").read_text(
        encoding="utf-8"
    )
    st.markdown(
        f"<style>{stylesheet}</style>",
        unsafe_allow_html=True,
    )

    for key, default in {
        "chat_history": [],
        "performance_metrics": None,
        "optimization_results": None,
        "security_results": None,
        "backup_strategy": None,
        "recovery_playbook": None,
    }.items():
        if key not in st.session_state:
            st.session_state[key] = default

    components = st.cache_resource(_create_components)()
    with st.sidebar:
        st.title("Oracle AI")
        st.caption("Administration de bases Oracle")
        st.caption(f"LLM : {components['llm'].provider.capitalize()}")
        st.caption(f"RAG : {components['rag'].collection.count()} passages")
        oracle_mode = (
            "Simulateur" if components["extractor"].use_mock else "Oracle réel"
        )
        st.caption(f"Mode Oracle : {oracle_mode}")
    return components


def render_home_actions(components):
    st.subheader("Actions rapides")
    refresh_column, audit_column = st.columns(2)

    if refresh_column.button("Actualiser les données", width="stretch"):
        with st.spinner("Actualisation des données simulées..."):
            succeeded = components["extractor"].extract_all()
        if succeeded:
            st.success("Données simulées actualisées.")
        else:
            st.error("L’actualisation des données simulées a échoué.")

    if audit_column.button(
        "Lancer un audit de sécurité",
        type="primary",
        width="stretch",
    ):
        try:
            with st.spinner("Audit de sécurité en cours..."):
                auditor = SecurityAuditor(
                    llm=components["llm"],
                    rag=components["rag"],
                )
                st.session_state.security_results = auditor.audit_full()
            st.success("Audit terminé. Consultez la page Sécurité.")
        except (ValueError, OSError, RuntimeError, ConnectionError) as error:
            st.error(f"Échec de l’audit de sécurité : {error}")
