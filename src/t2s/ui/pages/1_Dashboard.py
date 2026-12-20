"""Metrics dashboard: accuracy, cost per query, latency and failure types."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import plotly.express as px
import streamlit as st

from t2s.metrics.failure_types import DESCRIPTIONS, FailureType
from t2s.ui.backend import Backend

st.set_page_config(page_title="Dashboard", page_icon=":bar_chart:", layout="wide")


@st.cache_resource
def backend() -> Backend:
    return Backend()


be = backend()
st.title("Quality and cost dashboard")

c1, c2 = st.columns(2)
window = c1.selectbox("Time window", ["All time", "Last 24 hours", "Last 7 days"])
source = c2.selectbox("Source", ["all", "eval", "api", "ui", "mcp"])
hours = {"All time": None, "Last 24 hours": 24, "Last 7 days": 24 * 7}[window]
m = be.metrics(hours=hours, source=None if source == "all" else source)

if not m["queries"]:
    st.info("No questions recorded yet. Ask something on the main page or run `python evals/run_evals.py`.")
    st.stop()


def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


k = st.columns(5)
k[0].metric("Questions", f"{m['queries']:,}")
k[1].metric("Execution accuracy", pct(m["execution_accuracy"]), help=f"Share of {m['judged_queries']} checked answers that matched the trusted result.")
k[2].metric("SQL ran OK", pct(m["execution_success_rate"]))
k[3].metric("Cost per query", f"${(m['avg_cost_usd'] or 0):.4f}", help=f"p95 ${(m['p95_cost_usd'] or 0):.4f}; total ${m['total_cost_usd']:.2f}")
k[4].metric("Latency", f"{(m['avg_latency_ms'] or 0) / 1000:.1f}s", help=f"p95 {(m['p95_latency_ms'] or 0) / 1000:.1f}s")

left, right = st.columns(2)
with left:
    st.subheader("Failure types")
    if m["failure_types"]:
        fdf = pd.DataFrame({"failure": list(m["failure_types"]), "count": list(m["failure_types"].values())})
        st.plotly_chart(px.bar(fdf, x="count", y="failure", orientation="h"), use_container_width=True)
        with st.expander("What each failure means"):
            for f in fdf["failure"]:
                try:
                    st.markdown(f"**{f}**: {DESCRIPTIONS[FailureType(f)]}")
                except (ValueError, KeyError):
                    st.markdown(f"**{f}**")
    else:
        st.success("No failures recorded.")
with right:
    st.subheader("Verification")
    if m["verification"]:
        vdf = pd.DataFrame({"status": list(m["verification"]), "count": list(m["verification"].values())})
        st.plotly_chart(px.pie(vdf, names="status", values="count", hole=0.5), use_container_width=True)

st.subheader("Models compared")
bm = pd.DataFrame(m["by_model"])
if not bm.empty:
    bm["accuracy"] = bm["accuracy"].map(pct)
    bm["success_rate"] = bm["success_rate"].map(pct)
    bm["avg_cost"] = bm["avg_cost"].map(lambda x: f"${(x or 0):.4f}")
    bm["avg_latency"] = bm["avg_latency"].map(lambda x: f"{(x or 0) / 1000:.1f}s")
    st.dataframe(bm, use_container_width=True, hide_index=True)

evals = pd.DataFrame(be.eval_runs())
if not evals.empty:
    st.subheader("Eval runs")
    evals["started"] = evals["started"].map(lambda t: dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M"))
    st.plotly_chart(
        px.scatter(evals, x="cost", y="accuracy", color="model", size="n", hover_data=["eval_run_id", "started"],
                   labels={"cost": "Total cost ($)", "accuracy": "Execution accuracy"}),
        use_container_width=True,
    )
    st.dataframe(evals, use_container_width=True, hide_index=True)

st.subheader("Recent questions")
runs = pd.DataFrame(be.runs(limit=300))
if not runs.empty:
    runs["time"] = runs["ts"].map(lambda t: dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S"))
    cols = ["time", "source", "db_id", "question", "verification", "failure_type", "cost_usd", "latency_ms", "model", "sql"]
    st.dataframe(runs[[c for c in cols if c in runs]], use_container_width=True, hide_index=True)
