"""Shared setup and presentation helpers for the Streamlit pages."""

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
        page_icon="⚡",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
        .stApp { background: linear-gradient(135deg, #0f172a, #1e1b4b, #0f172a); }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0f172a, #1e1b4b);
        }
        h1, h2, h3 { color: #f8fafc; }
        .stApp, [data-testid="stSidebar"] { color: #cbd5e1; }
        </style>
        """,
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
        st.caption("Administration et analyse Oracle")
        st.caption(f"LLM : {components['llm'].provider}")
        st.caption(f"RAG : {components['rag'].collection.count()} chunks")
        st.divider()
        if st.button("Rafraîchir les données", use_container_width=True):
            with st.spinner("Extraction simulée en cours..."):
                succeeded = components["extractor"].extract_all()
            if succeeded:
                st.success("Données simulées actualisées.")
            else:
                st.error("L’extraction simulée a échoué.")

        if st.button("Lancer un audit de sécurité", use_container_width=True):
            try:
                with st.spinner("Audit en cours..."):
                    auditor = SecurityAuditor(
                        llm=components["llm"],
                        rag=components["rag"],
                    )
                    st.session_state.security_results = auditor.audit_full()
                st.success("Audit terminé. Consultez la page Sécurité.")
            except (ValueError, OSError, RuntimeError, ConnectionError) as error:
                st.error(f"Échec de l’audit de sécurité : {error}")
    return components
