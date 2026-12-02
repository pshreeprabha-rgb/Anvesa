"""Ablations — Isolation analysis comparing ARRRO against ablated variants."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from src.dashboard.sidebar import render_sidebar
from src.dashboard.stats import generate_ablation_sentence
from src.dashboard.theme import (
    apply_theme,
    get_policy_color,
    normalize_policy_name,
)

st.set_page_config(
    page_title="Ablation Analysis | ARRRO Dashboard",
    page_icon="🧩",
    layout="wide",
)

st.markdown("### 🧩 **Component Ablation Studies**")
st.markdown(
    "This page isolates the impact of individual ARRRO mechanisms by comparing the full "
    "method against stripped-down ablation variants (No-Feedback and No-Risk)."
)

run_data = render_sidebar()

if run_data is None:
    st.info("Select a valid run in the sidebar to inspect ablation benchmarks.")
    st.stop()

df = run_data.summary_df.copy()
df["norm_policy"] = df["policy"].apply(normalize_policy_name)

# Extract mean metrics per policy
policy_means = (
    df.groupby("norm_policy")
    .agg(
        completion=("completion_rate", "mean"),
        latency=("avg_latency_ms", "mean"),
    )
    .to_dict(orient="index")
)

arrro_stats = policy_means.get("arrro") or policy_means.get("arrro_full") or policy_means.get("vector")

if not arrro_stats:
    st.warning("⚠️ Full ARRRO policy data is not present in this run dataset.")
    st.stop()

arrro_comp = arrro_stats["completion"]
arrro_lat = arrro_stats["latency"]

col_abl1, col_abl2 = st.columns(2)

# 1. Ablation: No-Feedback
with col_abl1:
    st.markdown("#### 1️⃣ **Ablation: Execution Feedback Loop**")
    no_fb_stats = policy_means.get("no_feedback")
    if no_fb_stats:
        fb_comp = no_fb_stats["completion"]
        fb_lat = no_fb_stats["latency"]

        sentence_fb = generate_ablation_sentence(
            component="feedback",
            metric_name="task completion rate",
            arrro_val=arrro_comp,
            ablated_val=fb_comp,
            unit="%",
        )
        st.markdown(
            f"""
            <div style="background-color: rgba(217, 119, 6, 0.08); border-left: 4px solid #D97706;
                        padding: 12px 16px; border-radius: 4px; margin-bottom: 14px;">
                <strong>Ablation Insight:</strong> {sentence_fb}
            </div>
            """,
            unsafe_allow_html=True,
        )

        fig_fb = go.Figure()
        fig_fb.add_trace(
            go.Bar(
                x=["ARRRO (Full)", "No-Feedback Ablation"],
                y=[round(arrro_comp, 1), round(fb_comp, 1)],
                marker_color=[get_policy_color("arrro"), get_policy_color("no_feedback")],
                text=[f"{arrro_comp:.1f}%", f"{fb_comp:.1f}%"],
                textposition="auto",
            )
        )
        apply_theme(
            fig_fb,
            title="Impact of Feedback Loop on Task Completion",
            xaxis_title="Variant",
            yaxis_title="Completion Rate (%)",
            height=320,
            show_legend=False,
        )
        fig_fb.update_yaxes(range=[0, 105])
        st.plotly_chart(fig_fb, use_container_width=True)
    else:
        st.info("ℹ️ 'no_feedback' ablation data was not logged in this run.")

# 2. Ablation: No-Risk Awareness
with col_abl2:
    st.markdown("#### 2️⃣ **Ablation: Risk-Aware Penalty (λ)**")
    no_risk_stats = policy_means.get("no_risk")
    if no_risk_stats:
        risk_comp = no_risk_stats["completion"]
        risk_lat = no_risk_stats["latency"]

        sentence_risk = generate_ablation_sentence(
            component="risk awareness",
            metric_name="task completion rate",
            arrro_val=arrro_comp,
            ablated_val=risk_comp,
            unit="%",
        )
        st.markdown(
            f"""
            <div style="background-color: rgba(5, 150, 105, 0.08); border-left: 4px solid #059669;
                        padding: 12px 16px; border-radius: 4px; margin-bottom: 14px;">
                <strong>Ablation Insight:</strong> {sentence_risk}
            </div>
            """,
            unsafe_allow_html=True,
        )

        fig_risk = go.Figure()
        fig_risk.add_trace(
            go.Bar(
                x=["ARRRO (Full)", "No-Risk Ablation"],
                y=[round(arrro_comp, 1), round(risk_comp, 1)],
                marker_color=[get_policy_color("arrro"), get_policy_color("no_risk")],
                text=[f"{arrro_comp:.1f}%", f"{risk_comp:.1f}%"],
                textposition="auto",
            )
        )
        apply_theme(
            fig_risk,
            title="Impact of Risk Awareness on Task Completion",
            xaxis_title="Variant",
            yaxis_title="Completion Rate (%)",
            height=320,
            show_legend=False,
        )
        fig_risk.update_yaxes(range=[0, 105])
        st.plotly_chart(fig_risk, use_container_width=True)
    else:
        st.info("ℹ️ 'no_risk' ablation data was not logged in this run.")

with st.expander("🔍 View Raw Ablation Summary"):
    st.dataframe(df, use_container_width=True)
