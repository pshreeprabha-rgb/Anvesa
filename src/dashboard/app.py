"""Verdict — ARRRO Results Executive Summary and Verdict (Home Page).

Provides high-level performance comparison between ARRRO and the greedy baseline.
"""

from __future__ import annotations

import streamlit as st

from src.dashboard.sidebar import render_sidebar
from src.dashboard.stats import extract_verdict_metrics, generate_verdict_sentence
from src.dashboard.theme import render_noise_badge

st.set_page_config(
    page_title="Verdict | ARRRO Dashboard",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Page opening plain-language sentence (UX Requirement)
st.markdown("### ⚖️ **Verdict: Executive Summary**")
st.markdown(
    "This page provides an executive evaluation comparing the ARRRO reliability-aware "
    "scheduler directly against the greedy baseline under real simulated edge conditions."
)

run_data = render_sidebar()

if run_data is None:
    st.info(
        "👋 Welcome! Please select a valid experiment run in the sidebar "
        "or specify a results directory containing experiment output."
    )
    st.stop()

summary_df = run_data.summary_df
metrics = extract_verdict_metrics(summary_df)

# Plain-language comparison sentence generated from actual data
verdict_text = generate_verdict_sentence(
    total_tasks=metrics["total_tasks"],
    arrro_completed=metrics["arrro_completed"],
    baseline_completed=metrics["greedy_completed"],
    is_noise=metrics["is_completion_noise"],
)

st.markdown(
    f"""
    <div style="background-color: rgba(37, 99, 235, 0.08); border-left: 5px solid #2563EB;
                padding: 16px 20px; border-radius: 4px; margin: 18px 0; font-size: 1.15rem; line-height: 1.5;">
        <strong>Key Finding:</strong> {verdict_text}
    </div>
    """,
    unsafe_allow_html=True,
)

# Metric Cards
col1, col2, col3 = st.columns(3)

with col1:
    comp_delta = round(metrics["arrro_completion"] - metrics["greedy_completion"], 1)
    st.metric(
        label="Task Completion Rate",
        value=f"{metrics['arrro_completion']:.1f}%",
        delta=f"{comp_delta:+.1f}% vs baseline",
        help="Percentage of scheduled tasks completed successfully without failure.",
    )
    st.markdown(render_noise_badge(metrics["is_completion_noise"]), unsafe_allow_html=True)

with col2:
    lat_delta = round(metrics["arrro_latency"] - metrics["greedy_latency"], 1)
    # Lower latency is better, so invert delta color
    st.metric(
        label="Average Latency",
        value=f"{metrics['arrro_latency']:.1f} ms",
        delta=f"{lat_delta:+.1f} ms vs baseline",
        delta_color="inverse",
        help="Mean end-to-end task completion latency in milliseconds.",
    )
    st.markdown(render_noise_badge(metrics["is_latency_noise"]), unsafe_allow_html=True)

with col3:
    fail_delta = metrics["arrro_failed"] - metrics["greedy_failed"]
    st.metric(
        label="Failed Tasks",
        value=f"{metrics['arrro_failed']} / {metrics['total_tasks']}",
        delta=f"{fail_delta:+d} vs baseline",
        delta_color="inverse",
        help="Total task executions that timed out or failed due to node unreliability.",
    )

st.markdown("---")

# Run Metadata Summary
st.markdown("#### 📋 **Experiment Configuration**")
meta1, meta2, meta3, meta4 = st.columns(4)

config = run_data.experiment_config or {}
task_count = config.get("task_count", metrics["total_tasks"])
node_count = config.get("node_count", metrics["node_count"])
lambda_val = config.get("lambda_param", metrics["lambda_param"])
seeds = config.get("seeds", [metrics["seeds"]])
if isinstance(seeds, list):
    seed_str = f"{len(seeds)} seeds ({', '.join(str(s) for s in seeds[:3])}{'...' if len(seeds) > 3 else ''})"
else:
    seed_str = str(seeds)

with meta1:
    st.caption("Total Tasks Scheduled")
    st.markdown(f"**{task_count} tasks**")

with meta2:
    st.caption("Active Edge Nodes")
    st.markdown(f"**{node_count} nodes**")

with meta3:
    st.caption("Risk Sensitivity (Lambda)")
    st.markdown(f"**λ = {lambda_val:.2f}**")

with meta4:
    st.caption("Evaluation Seeds")
    st.markdown(f"**{seed_str}**")

# Collapsed Raw Table Expander (UX Requirement)
with st.expander("🔍 View Raw Summary Dataset"):
    st.dataframe(summary_df, use_container_width=True)
