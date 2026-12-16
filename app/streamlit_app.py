"""Chat-style UI for the text-to-SQL agent. Run: streamlit run app/streamlit_app.py

Live mode needs GEMINI_API_KEY (.env locally, st.secrets on Streamlit Community Cloud).
Without a key the app runs in demo mode: recorded agent answers, with the SQL re-executed live
against the read-only database.
"""
import json
import os
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Streamlit Community Cloud: read the key from st.secrets; locally it comes from .env
try:
    for k in ("GEMINI_API_KEY", "GEMINI_MODEL"):
        if k in st.secrets and not os.getenv(k):
            os.environ[k] = st.secrets[k]
except Exception:  # noqa: BLE001  (no secrets file locally)
    pass
from src.config import GEMINI_API_KEY  # noqa: E402
from src.db import run_sql  # noqa: E402

st.set_page_config(page_title="Olist analytics agent", layout="wide")
st.title("Ask the Olist e-commerce database")
st.caption("Brazilian marketplace, 2016–2018 · ~100K orders · read-only SQL agent on Gemini")

EXAMPLES = [
    "What were the top 5 product categories by revenue in 2017?",
    "Which customer states have the highest share of late deliveries?",
    "How does the average review score differ for late vs on-time deliveries?",
    "What is monthly revenue in 2018?",
    "Who are our best customers?",
]


def show_table(df: pd.DataFrame, chart: dict | None = None):
    chart = chart or {}
    x, y = chart.get("x"), chart.get("y")
    if not (x in df.columns and y in df.columns) and df.shape[1] == 2 and 1 < len(df) <= 40:
        x, y = df.columns  # simple auto-chart for label/value results
        chart = {"type": "bar"}
    if chart.get("type") in ("bar", "line") and x in df.columns and y in df.columns and len(df) > 1:
        fig = (px.bar if chart["type"] == "bar" else px.line)(df, x=x, y=y)
        st.plotly_chart(fig, width="stretch")
    st.dataframe(df, width="stretch", hide_index=True)


def demo_mode():
    st.info("Demo mode (no API key): pick a question to see the agent's recorded answer. The SQL is re-run live "
            "against the read-only database. Add GEMINI_API_KEY to ask your own questions.")
    answers = json.loads((ROOT / "demo" / "answers.json").read_text(encoding="utf-8"))
    labels = [f"[{a['tier']}] {a['question']}" for a in answers]
    a = answers[labels.index(st.selectbox("Question", labels))]
    if a.get("clarification"):
        st.info(f"Before I answer, I need to check: {a['clarification']}")
    elif a.get("refusal"):
        st.warning(f"Declined: {a['refusal']}")
    else:
        r = run_sql(a["sql"])
        if r.ok:
            show_table(pd.DataFrame(r.rows, columns=r.columns))
        else:
            st.error(r.error)
        with st.expander("SQL", expanded=True):
            st.code(a["sql"], language="sql")


def live_mode():
    from src.agent import Agent
    from src.llm import default_llm

    @st.cache_resource
    def agent():
        return Agent(default_llm())

    q = st.text_input("Question", placeholder=EXAMPLES[0])
    cols = st.columns(len(EXAMPLES))
    for c, ex in zip(cols, EXAMPLES):
        if c.button(ex, width="stretch"):
            q = ex
    if not q:
        return
    with st.spinner("Thinking, writing and checking SQL..."):
        r = agent().run(q)
    if r.clarification:
        st.info(f"Before I answer, I need to check: {r.clarification}")
    elif r.refused:
        st.warning(f"Declined: {r.refusal_reason}")
    elif r.result is None or not r.result.ok:
        st.error(f"Could not answer: {r.result.error if r.result else r.stopped}")
    else:
        st.success(r.insight or "Done.")
        show_table(pd.DataFrame(r.result.rows, columns=r.result.columns), r.chart)
        with st.expander("SQL"):
            st.code(r.sql, language="sql")
    with st.expander(f"Agent trace · {r.llm_calls} LLM calls · {r.input_tokens + r.output_tokens:,} tokens"):
        for s in r.steps:
            st.markdown(f"**{s.action}**")
            if s.detail:
                st.code(s.detail[:1500], language="sql" if s.action in ("run_sql", "final") else None)
            if s.observation:
                st.text(s.observation[:1500])


if GEMINI_API_KEY or os.getenv("GEMINI_API_KEY"):
    live_mode()
else:
    demo_mode()
