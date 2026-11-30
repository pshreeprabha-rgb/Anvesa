"""Compare Policies — Grouped comparative analysis across all offloading policies."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from src.dashboard.sidebar import render_sidebar
from src.dashboard.theme import (
    apply_theme,
    get_policy_color,
    get_policy_label,
)

st.set_page_config(
    page_title="Compare Policies | ARRRO Dashboard",
    page_icon="📊",
    layout="wide",
)

st.markdown("### 📊 **Compare Offloading Policies**")
st.markdown(
    "This page contrasts key system performance indicators across all four offloading "
    "policies at selected edge unreliability levels."
)

run_data = render_sidebar()

if run_data is None:
    st.info("Select a valid run from the sidebar to inspect policy comparisons.")
    st.stop()

df = run_data.summary_df.copy()

# Filter by unreliability level if present
unrec_levels = []
if "unreliability_level" in df.columns:
    unrec_levels = sorted(df["unreliability_level"].unique().tolist())

selected_unrec = None
if unrec_levels:
    unrec_col, _ = st.columns([2, 4])
    with unrec_col:
        selected_unrec = st.selectbox(
            "Select Unreliability Level",
            options=unrec_levels,
            format_func=lambda x: f"{float(x)*100:.0f}% Edge Failure Injection (Level {x})",
            index=min(1, len(unrec_levels) - 1),
            help="Filter observations for a specific unreliability scenario.",
        )
    sub_df = df[df["unreliability_level"] == selected_unrec]
else:
    sub_df = df

if sub_df.empty:
    st.warning("No data points available for the selected configuration.")
    st.stop()

# Aggregate metrics across seeds
grouped = (
    sub_df.groupby("policy")
    .agg(
        completion_mean=("completion_rate", "mean"),
        latency_mean=("avg_latency_ms", "mean"),
        energy_mean=(
            "total_energy_j",
            lambda x: x.mean() if "total_energy_j" in sub_df.columns else 0.0,
        ),
        prediction_error_mean=(
            "mean_prediction_error",
            lambda x: x.mean() if "mean_prediction_error" in sub_df.columns else 0.0,
        ),
    )
    .reset_index()
)

# 1. Grouped Bar Chart for Completion Rate & Latency
col_chart1, col_chart2 = st.columns(2)

with col_chart1:
    fig_comp = go.Figure()
    for _, row in grouped.iterrows():
        pol = str(row["policy"])
        color = get_policy_color(pol)
        label = get_policy_label(pol)
        fig_comp.add_trace(
            go.Bar(
                x=[label],
                y=[round(row["completion_mean"], 2)],
                name=label,
                marker_color=color,
                text=[f"{row['completion_mean']:.1f}%"],
                textposition="auto",
            )
        )
    apply_theme(
        fig_comp,
        title="Task Completion Rate by Policy (Higher is Better)",
        xaxis_title="Policy",
        yaxis_title="Completion Rate (%)",
        show_legend=False,
    )
    fig_comp.update_yaxes(range=[0, 105])
    st.plotly_chart(fig_comp, use_container_width=True)

with col_chart2:
    fig_lat = go.Figure()
    for _, row in grouped.iterrows():
        pol = str(row["policy"])
        color = get_policy_color(pol)
        label = get_policy_label(pol)
        fig_lat.add_trace(
            go.Bar(
                x=[label],
                y=[round(row["latency_mean"], 2)],
                name=label,
                marker_color=color,
                text=[f"{row['latency_mean']:.1f} ms"],
                textposition="auto",
            )
        )
    apply_theme(
        fig_lat,
        title="Average Response Latency by Policy (Lower is Better)",
        xaxis_title="Policy",
        yaxis_title="Average Latency (ms)",
        show_legend=False,
    )
    st.plotly_chart(fig_lat, use_container_width=True)

st.markdown("---")

# Sortable Table & Download
st.markdown("#### 📋 **Policy Performance Summary Table**")

display_table = grouped.copy()
display_table["Policy Name"] = display_table["policy"].apply(get_policy_label)
display_table["Completion Rate (%)"] = display_table["completion_mean"].round(2)
display_table["Average Latency (ms)"] = display_table["latency_mean"].round(2)

cols_to_show = ["Policy Name", "Completion Rate (%)", "Average Latency (ms)"]
if "total_energy_j" in sub_df.columns:
    display_table["Energy Consumption (J)"] = display_table["energy_mean"].round(2)
    cols_to_show.append("Energy Consumption (J)")
if "mean_prediction_error" in sub_df.columns:
    display_table["Prediction Error (ms)"] = display_table["prediction_error_mean"].round(2)
    cols_to_show.append("Prediction Error (ms)")

st.dataframe(
    display_table[cols_to_show].sort_values("Completion Rate (%)", ascending=False),
    use_container_width=True,
    hide_index=True,
)

# CSV Download Button
csv_data = sub_df.to_csv(index=False).encode("utf-8")
st.download_button(
    label="⬇️ Download Policy Comparison CSV",
    data=csv_data,
    file_name=f"policy_comparison_level_{selected_unrec if selected_unrec is not None else 'all'}.csv",
    mime="text/csv",
)

with st.expander("🔍 View Raw Seed-Level Rows"):
    st.dataframe(sub_df, use_container_width=True)
