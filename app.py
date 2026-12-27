import json

import streamlit as st

from guards import guard
from mock_llm import FALLBACK, REFUSAL
from rag import answer, build_store


@st.cache_resource
def get_store(strategy):
    return build_store(strategy)


with open("outputs/rag_choice.json", encoding="utf-8") as f:
    CHOICE = json.load(f)

st.title("Airtel Care Desk")
if "history" not in st.session_state:
    st.session_state.history = []

question = st.text_input("Ask the care desk", key="question")
if st.button("Ask", key="ask"):
    decision = guard(question)
    if decision != "allow":
        st.warning(f"Blocked: {decision}")
        outcome = f"Blocked: {decision}"
    else:
        reply = answer(get_store(CHOICE["strategy"]), question, CHOICE["k"], CHOICE["threshold"])
        if reply in (FALLBACK, REFUSAL):
            st.error(reply)
        else:
            st.success(reply)
        outcome = reply
    st.session_state.history.append((question, outcome))

st.sidebar.title("History")
for q, o in st.session_state.history:
    st.sidebar.markdown(f"**{q}**\n\n{o}")
    st.sidebar.divider()
    