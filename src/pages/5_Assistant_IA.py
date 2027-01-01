import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from dashboard_common import initialize_page


components = initialize_page("Assistant IA")
st.title("Assistant Oracle")
st.caption(
    "Interrogez la documentation Oracle et consultez les sources associées "
    "à chaque réponse."
)

suggestions = [
    "Comment optimiser une requête lente avec des index ?",
    "Quels sont les risques de sécurité Oracle les plus courants ?",
    "Comment récupérer une table supprimée par erreur ?",
    "Quelle stratégie RMAN convient à un RPO de quinze minutes ?",
]


def answer_question(question):
    context_docs = components["rag"].retrieve_context(question, top_k=3)
    context = "\n\n".join(document["document"] for document in context_docs)
    sources = components["rag"].format_sources(context_docs)
    response = components["llm"].chat(
        user_question=question,
        chat_history=st.session_state.chat_history,
        context=context,
    )
    st.session_state.chat_history.extend(
        [
            {"role": "user", "content": question},
            {
                "role": "assistant",
                "content": response,
                "sources": sources,
            },
        ]
    )


for row_start in range(0, len(suggestions), 2):
    suggestion_columns = st.columns(2)
    for column, index in zip(
        suggestion_columns,
        range(row_start, min(row_start + 2, len(suggestions))),
    ):
        suggestion = suggestions[index]
        if column.button(
            suggestion,
            key=f"suggestion_{index}",
            width="stretch",
        ):
            try:
                with st.spinner("Recherche dans les documents..."):
                    answer_question(suggestion)
            except (ValueError, RuntimeError, ConnectionError, OSError) as error:
                st.error(f"Impossible de répondre : {error}")

if st.session_state.chat_history:
    st.subheader("Conversation")
    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant":
                sources = message.get("sources", [])
                st.caption(
                    "Sources : "
                    + (", ".join(sources) if sources else "aucune source trouvée")
                )
    if st.button("Effacer la conversation"):
        st.session_state.chat_history = []
        st.rerun()
else:
    st.info("Posez une question ou choisissez une suggestion pour commencer.")

with st.form("assistant_chat_form", clear_on_submit=True):
    question = st.text_input(
        "Votre question",
        placeholder="Saisissez une question sur Oracle",
    )
    submitted = st.form_submit_button("Envoyer", type="primary")

if submitted:
    if not question.strip():
        st.warning("Saisissez une question avant de l’envoyer.")
    else:
        try:
            with st.spinner("Recherche dans les documents..."):
                answer_question(question.strip())
        except (ValueError, RuntimeError, ConnectionError, OSError) as error:
            st.error(f"Impossible de répondre : {error}")
