"""Chat-style UI for the text-to-SQL agent. Run: streamlit run app/streamlit_app.py"""
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.agent import Agent  # noqa: E402
from src.llm import default_llm  # noqa: E402

st.set_page_config(page_title="Olist analytics agent", layout="wide")
st.title("Ask the Olist e-commerce database")
st.caption("Brazilian marketplace, 2016–2018 · 9 tables, ~100K orders · read-only SQL agent on Gemini")

EXAMPLES = [
    "What were the top 5 product categories by revenue in 2017?",
    "Which customer states have the highest share of late deliveries?",
    "How does the average review score differ for late vs on-time deliveries?",
    "What is monthly revenue in 2018?",
]


@st.cache_resource
def agent():
    return Agent(default_llm())


q = st.text_input("Question", placeholder=EXAMPLES[0])
cols = st.columns(len(EXAMPLES))
for c, ex in zip(cols, EXAMPLES):
    if c.button(ex, width="stretch"):
        q = ex

if q:
    with st.spinner("Thinking, writing and checking SQL..."):
        r = agent().run(q)
    if r.refused:
        st.warning(f"Declined: {r.refusal_reason}")
    elif r.result is None or not r.result.ok:
        st.error(f"Could not answer: {r.result.error if r.result else r.stopped}")
    else:
        df = pd.DataFrame(r.result.rows, columns=r.result.columns)
        st.success(r.insight or "Done.")
        chart = r.chart or {}
        x, y = chart.get("x"), chart.get("y")
        if chart.get("type") in ("bar", "line") and x in df.columns and y in df.columns and len(df) > 1:
            fig = (px.bar if chart["type"] == "bar" else px.line)(df, x=x, y=y)
            st.plotly_chart(fig, width="stretch")
        st.dataframe(df, width="stretch", hide_index=True)
        with st.expander("SQL"):
            st.code(r.sql, language="sql")
    with st.expander(f"Agent trace · {r.llm_calls} LLM calls · {r.input_tokens + r.output_tokens:,} tokens"):
        for s in r.steps:
            st.markdown(f"**{s.action}**")
            if s.detail:
                st.code(s.detail[:1500], language="sql" if s.action in ("run_sql", "final") else None)
            if s.observation:
                st.text(s.observation[:1500])
