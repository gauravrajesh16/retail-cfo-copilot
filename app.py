"""Streamlit UI: Gemini-assisted CFO narratives and query-specific analytics charts."""
from __future__ import annotations

import logging
import time
import uuid

import pandas as pd
import plotly.express as px
import streamlit as st

from agent import ask_cfo
from config import GEMINI_API_KEY, GEMINI_MODEL
from db import available_categories, available_months, available_regions, available_stores, init_db, query_df
from semantic_catalog import discover_schema
from ui_helpers import render_optional_charts

logging.basicConfig(level=__import__("config").LOG_LEVEL)
log = logging.getLogger(__name__)

st.set_page_config(page_title="Retail CFO Copilot", page_icon="📊", layout="wide")
init_db()

st.markdown("""
<style>
.block-container {padding-top: 1.4rem; max-width: 1450px;}
.hero {padding: 1.3rem 1.5rem; border-radius: 14px; background: linear-gradient(120deg,#12243a,#1c4963); color:white; margin-bottom:1rem;}
.hero h1 {color:white; margin:0;}
.hero p {color:#d8e6f0; margin:.35rem 0 0 0;}
.muted {color:#667788; font-size:.88rem;}
</style>
""", unsafe_allow_html=True)
st.markdown('<div class="hero"><h1>📊 Retail CFO Copilot</h1><p>Gemini-powered interpretation · Validated financial tools · Evidence-grounded CFO insights</p></div>', unsafe_allow_html=True)


def render_chart(spec: dict, chart_key: str | None = None) -> None:
    """Render a query-specific chart with a message-scoped Streamlit element key."""
    if not spec or not spec.get("data"):
        return
    frame = pd.DataFrame(spec["data"])
    if frame.empty:
        return
    kind = spec.get("kind", "bar")
    x = spec.get("x")
    y = spec.get("y")
    color = spec.get("color")
    labels = {x: spec.get("x_label", x), "value": spec.get("y_label", "Value")}
    if isinstance(y, list):
        if kind == "line":
            fig = px.line(frame, x=x, y=y, color=color, markers=True, labels=labels)
        else:
            fig = px.bar(frame, x=x, y=y, barmode=spec.get("barmode", "group"),
                         color=color, labels=labels)
    elif kind == "line":
        fig = px.line(frame, x=x, y=y, color=color, markers=True, labels=labels)
    elif kind == "donut":
        fig = px.pie(frame, names=x, values=y, hole=0.52)
    else:
        fig = px.bar(frame, x=x, y=y, color=color, barmode=spec.get("barmode", "group"), labels=labels)
    fig.update_layout(height=390, margin=dict(l=12, r=12, t=58, b=55),
                      title={"text": spec.get("title", "Query analysis"), "x": 0.01},
                      legend_title_text="Series / dimension", hovermode="x unified" if kind == "line" else "closest")
    fig.update_xaxes(title_text=spec.get("x_label", x))
    fig.update_yaxes(title_text=spec.get("y_label", y))
    st.plotly_chart(
        fig,
        use_container_width=True,
        config={"displayModeBar": True, "displaylogo": False},
        key=chart_key,
    )
    if spec.get("note"):
        st.caption(spec["note"])


if "messages" not in st.session_state:
    st.session_state.messages = []
if "last_traces" not in st.session_state:
    st.session_state.last_traces = []
if "chart_render_warnings" not in st.session_state:
    st.session_state.chart_render_warnings = set()

months = available_months()
stores = available_stores()
latest = months[0] if months else None

with st.sidebar:
    st.header("AI runtime")
    if GEMINI_API_KEY:
        st.success(f"Gemini configured · {GEMINI_MODEL}")
        st.caption("For normal financial questions, Gemini interprets the request, calls validated tools, receives their results, and writes the narrative.")
    else:
        st.warning("Gemini API key not configured")
        st.caption("Recognized questions can use a clearly labelled local fallback. Broader semantic interpretation and LLM explanation are unavailable until GEMINI_API_KEY is configured.")
    st.divider()
    st.subheader("Synthetic data coverage")
    st.metric("Complete periods", len(months))
    st.metric("Stores", len(stores))
    st.caption(f"{len(available_categories())} product categories · {len(available_regions())} regions · 4 customer segments")
    st.caption(f"{len([t for t in discover_schema()['tables'] if t.startswith('fact_')])} fact tables · {len([t for t in discover_schema()['tables'] if t.startswith('dim_')])} dimensions")
    st.caption(f"Latest complete period: {latest or 'not available'}")
    st.caption("Synthetic demonstration data only · USD ($) · not actual company financials.")
    if st.button("Reset conversation", use_container_width=True):
        st.session_state.messages = []
        st.session_state.last_traces = []
        st.session_state.chart_render_warnings = set()
        st.rerun()
    st.divider()
    st.subheader("Try asking")
    examples = [
        "Why is Bengaluru Central's gross margin different from its same-format peers in October 2026?",
        "Show the gross margin trend for Bangalore Central over the available months.",
        "Compare flagship stores by gross margin in October 2026.",
        "Show the South region revenue versus plan trend by category.",
        "Break down October 2026 revenue versus plan by store in the West region.",
        "Which stores have unusually high labor, rent or utility cost rates?",
        "Model a 5% price increase in Apparel with a 3.2% volume decline.",
        "Compare S001 and S005 gross margin in October 2026.",
        "What fact and dimension tables are available, and what does each contain?",
        "Compare revenue, planned revenue, gross margin and labor cost by region and product category for October 2026.",
        "Show inventory value and on-hand units by store and category for October 2026.",
        "Run the warehouse data-quality and reconciliation checks.",
    ]
    for i, prompt in enumerate(examples):
        if st.button(prompt, key=f"example_{i}", use_container_width=True):
            st.session_state.pending_question = prompt

# Small live overview: KPI values are queried from the actual synthetic dataset.
if latest:
    totals = query_df(
        """SELECT SUM(revenue) revenue,SUM(plan_revenue) plan,
        SUM(revenue)-SUM(plan_revenue) variance,SUM(revenue)-SUM(cogs) gross_profit
        FROM store_financials WHERE month=?""", (latest,)).iloc[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Latest complete period", latest)
    c2.metric("Revenue", f"${totals.revenue:,.0f}")
    c3.metric("Revenue vs plan", f"${totals.variance:+,.0f}", f"{totals.variance/totals.plan*100:+.2f}%" if totals.plan else None)
    c4.metric("Gross profit", f"${totals.gross_profit:,.0f}")

st.subheader("Ask your financial question")
st.caption("Every normal financial answer should use Gemini tool calling when an API key is configured. Python/SQL performs the calculations; Gemini turns the returned evidence into a business explanation. The chart is generated from the same query result.")

for message_index, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            # Stable per-message identity means identical chart specs in separate chat
            # turns never collide, and each chart is replayed with the same key on reruns.
            message_id = message.setdefault("message_id", f"history-{message_index}")
            render_optional_charts(
                message.get("visualizations", []),
                render_chart,
                st.warning,
                log,
                message.get("request_id", "history-replay"),
                key_prefix=message_id,
                warned_chart_keys=st.session_state.chart_render_warnings,
            )
        if message.get("runtime_caption"):
            st.caption(message["runtime_caption"])

pending = st.session_state.pop("pending_question", None)
question = st.chat_input("Ask about profitability, revenue vs plan, cost drivers, trends or scenarios...")
if pending:
    question = pending

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        spinner_text = ("Gemini is interpreting the question and retrieving financial evidence..."
                        if GEMINI_API_KEY else "Running the local analytics fallback (Gemini is not configured)...")
        with st.spinner(spinner_text):
            started = time.perf_counter()
            prior_history = st.session_state.messages[:-1]
            try:
                # Keep model/tool execution separate from optional UI rendering. A chart error
                # must never turn a successfully generated financial answer into a failed request.
                result = ask_cfo(question, history=prior_history)
            except Exception:
                request_id = uuid.uuid4().hex[:12]
                log.exception("CFO request execution failed request_id=%s", request_id)
                safe_message = (
                    "**This question hit an unexpected application error.** "
                    f"Reference: `{request_id}`. No financial conclusion was generated. "
                    "Check the Streamlit server log for the matching traceback."
                )
                st.error(safe_message)
                st.session_state.messages.append({"role": "assistant", "content": safe_message,
                                                   "request_id": request_id})
            else:
                elapsed = time.perf_counter() - started
                answer = result.get("answer") or "The agent returned an empty response. No financial conclusion was generated."
                visuals = result.get("visualizations", []) or []
                traces = result.get("traces", []) or []

                status = result.get("status")
                if status == "provider_error":
                    runtime_caption = (f"Gemini request failed · Reference: {result.get('request_id', 'unknown')} · "
                                       f"Error type: {result.get('error_type', 'unknown')} · "
                                       f"Elapsed: {result.get('elapsed_seconds', round(elapsed, 2))}s. "
                                       "No successful financial retrieval was completed.")
                elif status == "synthesis_fallback":
                    runtime_caption = (f"Gemini · {result.get('model')} · Analytics retrieval succeeded, but Gemini synthesis failed; "
                                       "a deterministic summary of the returned evidence is shown. "
                                       f"Reference: {result.get('request_id', 'unknown')}")
                elif status == "retrieval_not_completed":
                    runtime_caption = (f"Gemini · {result.get('model')} · No successful analytics result was returned; "
                                       f"review the tool trace. Reference: {result.get('request_id', 'unknown')}")
                elif status == "configuration_required":
                    runtime_caption = "Gemini is not configured; this request did not run and no local result was generated."
                elif status == "clarification_required":
                    runtime_caption = "Clarification requested by the local semantic safety check; no model or financial tool call was needed."
                elif status == "fallback":
                    runtime_caption = "Local analytics fallback · Gemini was NOT used for this response. Configure GEMINI_API_KEY for model interpretation and narrative generation."
                elif result.get("llm_used"):
                    runtime_caption = (f"Provider: Gemini · Model: {result.get('model')} · "
                                       f"Model calls: {result.get('llm_calls', 0)} · "
                                       f"Successful analytics tools: {len([t for t in traces if t.get('status') == 'success'])} · "
                                       f"Elapsed: {result.get('elapsed_seconds', round(elapsed, 2))}s")
                elif status == "internal_error":
                    runtime_caption = f"Internal application error · Reference: {result.get('request_id', 'unknown')}"
                else:
                    runtime_caption = f"Request status: {status or 'unknown'} · Reference: {result.get('request_id', 'unknown')}"

                # Persist the answer and trace before rendering charts. Streamlit reruns can
                # then replay the answer even when a Plotly/UI component fails.
                st.session_state.last_traces = traces
                message_id = uuid.uuid4().hex
                assistant_message = {"role": "assistant", "content": answer,
                                     "visualizations": visuals,
                                     "runtime_caption": runtime_caption,
                                     "request_id": result.get("request_id", "unknown"),
                                     "message_id": message_id}
                # Persist chart data before rendering. A transient UI failure must not
                # erase it; the next Streamlit rerun can retry and redraw the same chart.
                st.session_state.messages.append(assistant_message)
                st.markdown(answer)
                render_optional_charts(
                    assistant_message.get("visualizations", []),
                    render_chart,
                    st.warning,
                    log,
                    result.get("request_id", "unknown"),
                    key_prefix=message_id,
                    warned_chart_keys=st.session_state.chart_render_warnings,
                )
                st.caption(runtime_caption)

if st.session_state.last_traces:
    with st.expander("Execution evidence and tool trace", expanded=False):
        for index, trace in enumerate(st.session_state.last_traces, 1):
            st.markdown(f"**{index}. {trace['tool']}** · {trace['status']}")
            if trace["status"] == "success":
                result_data = trace["result"]
                st.json({"arguments": trace["arguments"],
                         "evidence": result_data.get("evidence"),
                         "findings": result_data.get("findings"),
                         "returned_rows": result_data.get("returned_rows", len(result_data.get("group_breakdown", result_data.get("stores", result_data.get("anomalies", result_data.get("rows", []))))))})
            else:
                st.warning(trace.get("result", {}).get("error", "Tool execution failed."))

st.divider()
st.subheader("Data and calculation notes")
st.markdown(
    "- All monetary amounts are synthetic US dollars ($) from a deterministic multi-fact warehouse covering stores, regions, categories, customer segments and complete months.\n"
    "- Gross margin = (revenue − COGS) / revenue. Aggregated margins use total gross profit divided by total revenue.\n"
    "- Operating-profit proxy subtracts only labor, rent and utilities; it is not statutory operating income, EBIT, EBITDA or net income.\n"
    "- Anomaly screens and peer comparisons are descriptive; they do not establish causality.\n"
    "- Price scenarios assume constant unit COGS and mix; they are sensitivities, not forecasts or recommendations."
)
st.caption("Read-only decision support prototype. No journal entries, price changes, approvals or operational actions are executed.")
