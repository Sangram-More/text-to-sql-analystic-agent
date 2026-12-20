"""Streamlit UI: ask a question, see the answer, the SQL, the rows and a verification badge.

Run:  streamlit run src/t2s/ui/app.py
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from t2s.config import get_settings
from t2s.llm.factory import PROVIDERS
from t2s.ui.backend import Backend

st.set_page_config(page_title="Ask your data", page_icon=":mag:", layout="wide")


@st.cache_resource
def backend() -> Backend:
    return Backend()


be = backend()
s = get_settings()

BADGES = {
    "verified": ("Verified", "Matches the result of a trusted query.", "success"),
    "differs": ("Differs from trusted answer", "A trusted query asks this question and returned a different result.", "warning"),
    "unverified": ("Unverified", "No trusted query asks this exact question, so the answer was not cross-checked.", "info"),
}

with st.sidebar:
    st.header("Settings")
    dbs = be.databases()
    ids = [d["db_id"] for d in dbs]
    db_id = st.selectbox("Database", ids, index=ids.index(s.default_db) if s.default_db in ids else 0)
    st.caption(next((d["description"] for d in dbs if d["db_id"] == db_id), ""))
    with st.expander("Model"):
        provider = st.selectbox("Provider", ["(default)", *PROVIDERS])
        model = st.text_input("Model name", placeholder=s.llm_model)
    st.caption(f"Backend: {be.mode}" + (f" ({be.url})" if be.mode == "api" else ""))
    st.divider()
    st.subheader("Try a trusted question")
    examples = be.golden(db_id, limit=12)
    for ex in examples[:8]:
        if st.button(ex["question"][:90], key=f"ex-{ex['id']}", use_container_width=True):
            st.session_state["question"] = ex["question"]
            st.session_state["evidence"] = ex.get("evidence") or ""

st.title("Ask your data")
st.caption("Plain-English questions, answered with read-only SQL you can inspect.")

question = st.text_area("Question", key="question", height=80, placeholder="Which 5 countries' customers placed the most order value?")
evidence = st.text_input("Hint (optional)", key="evidence", help="Define business terms, e.g. 'revenue = price * (1 - discount)'.")
go = st.button("Ask", type="primary", disabled=not (question or "").strip())

if go:
    with st.spinner("Writing SQL, running it and checking the answer..."):
        try:
            st.session_state["result"] = be.ask(
                question.strip(), db_id, evidence, None if provider == "(default)" else provider, model or None
            )
        except Exception as e:
            st.session_state["result"] = None
            st.error(f"Request failed: {e}")

r = st.session_state.get("result")
if r:
    v = r.get("verification") or {"status": "unverified"}
    label, help_text, kind = BADGES.get(v["status"], BADGES["unverified"])
    getattr(st, kind)(f"**{label}**: {help_text}")

    st.subheader("Answer")
    st.write(r["answer"])
    if not r["success"]:
        st.error(f"{r['failure_type']}: {r.get('error') or ''}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Rows", r["row_count"])
    c2.metric("Cost", f"${r['cost_usd']:.4f}")
    c3.metric("Time", f"{r['latency_ms'] / 1000:.1f}s")
    c4.metric("Attempts", len(r["attempts"]))

    st.subheader("SQL that ran")
    st.code(r["sql"] or "-", language="sql")

    if r["columns"]:
        st.subheader("Result")
        df = pd.DataFrame(r["rows"], columns=r["columns"])
        st.dataframe(df, use_container_width=True, hide_index=True)
        if r["truncated"]:
            st.caption("Showing the first rows only; the full result was larger.")
        num = df.select_dtypes("number").columns
        if 1 < len(df) <= 50 and len(df.columns) >= 2 and len(num) >= 1 and df.columns[0] not in num:
            st.bar_chart(df.set_index(df.columns[0])[num[0]])

    with st.expander("How it was checked"):
        if v.get("golden_id"):
            st.write(f"Closest trusted question ({v['golden_id']}, similarity {v.get('similarity')}): {v.get('golden_question')}")
            st.code(v.get("golden_sql") or "", language="sql")
        st.write(v.get("detail", ""))
        if r["examples_used"]:
            st.write("Trusted examples shown to the model: " + ", ".join(r["examples_used"]))
    with st.expander("Attempts"):
        for i, a in enumerate(r["attempts"], 1):
            st.markdown(f"**Attempt {i}**" + (f": {a['failure_type']}" if a.get("failure_type") else ""))
            if a.get("sql"):
                st.code(a["sql"], language="sql")
            if a.get("error"):
                st.caption(a["error"][:500])
    st.caption(f"Model: {r['provider']}/{r['model']} · tokens in {r['input_tokens']:,} / out {r['output_tokens']:,}")
