"""Reliability Over Time — Per-node belief trust scores and epistemic uncertainty."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from src.dashboard.sidebar import render_sidebar
from src.dashboard.theme import apply_theme

st.set_page_config(
    page_title="Reliability Tracking | ARRRO Dashboard",
    page_icon="🛡️",
    layout="wide",
)

st.markdown("### 🛡️ **Reliability & Uncertainty Over Time**")
st.markdown(
    "This page monitors how ARRRO dynamically updates per-node reliability estimates "
    "and uncertainty bounds based on real execution feedback."
)

run_data = render_sidebar()

if run_data is None:
    st.info("Select a valid run in the sidebar to view reliability tracking.")
    st.stop()

rel_df = run_data.reliability_df

# Check whether reliability estimates were recorded
has_reliability = (
    rel_df is not None
    and not rel_df.empty
    and "reliability" in rel_df.columns
    and "node_id" in rel_df.columns
)

if not has_reliability:
    st.info("This run did not log reliability estimates.")
    st.stop()

# Node selector
nodes = sorted(rel_df["node_id"].unique().tolist())
selected_nodes = st.multiselect(
    "Filter Nodes to Display",
    options=nodes,
    default=nodes[: min(4, len(nodes))],
    help="Select edge nodes to display on trust and uncertainty progression curves.",
)

if not selected_nodes:
    st.warning("Please select at least one edge node to display.")
    st.stop()

filtered_rel = rel_df[rel_df["node_id"].isin(selected_nodes)]

x_col = "step" if "step" in filtered_rel.columns else (
    "timestamp" if "timestamp" in filtered_rel.columns else filtered_rel.columns[0]
)

# 1. Reliability (Trust Score) Chart
col1, col2 = st.columns(2)

with col1:
    fig_rel = go.Figure()
    for node in selected_nodes:
        node_data = filtered_rel[filtered_rel["node_id"] == node]
        fig_rel.add_trace(
            go.Scatter(
                x=node_data[x_col],
                y=node_data["reliability"],
                mode="lines+markers",
                name=f"Node {node}",
                line={"width": 2},
                marker={"size": 6},
                hovertemplate=f"<b>Node {node}</b><br>Step: %{{x}}<br>Reliability: %{{y:.3f}}<extra></extra>",
            )
        )
    apply_theme(
        fig_rel,
        title="Node Reliability Score B(i,r,t) (Higher is More Trustworthy)",
        xaxis_title="Simulation Step / Timestamp",
        yaxis_title="Estimated Reliability [0.0 - 1.0]",
        height=400,
    )
    fig_rel.update_yaxes(range=[0, 1.05])
    st.plotly_chart(fig_rel, use_container_width=True)

# 2. Uncertainty Chart
with col2:
    if "uncertainty" in filtered_rel.columns:
        fig_unc = go.Figure()
        for node in selected_nodes:
            node_data = filtered_rel[filtered_rel["node_id"] == node]
            fig_unc.add_trace(
                go.Scatter(
                    x=node_data[x_col],
                    y=node_data["uncertainty"],
                    mode="lines+markers",
                    name=f"Node {node}",
                    line={"width": 2, "dash": "dash"},
                    marker={"size": 6},
                    hovertemplate=f"<b>Node {node}</b><br>Step: %{{x}}<br>Uncertainty: %{{y:.3f}}<extra></extra>",
                )
            )
        apply_theme(
            fig_unc,
            title="Epistemic Uncertainty U(i,r,t) (Lower Indicates Higher Confidence)",
            xaxis_title="Simulation Step / Timestamp",
            yaxis_title="Uncertainty [0.0 - 1.0]",
            height=400,
        )
        fig_unc.update_yaxes(range=[0, 1.05])
        st.plotly_chart(fig_unc, use_container_width=True)
    else:
        st.info("Uncertainty estimates were not logged for this run.")

with st.expander("🔍 View Raw Reliability Data"):
    st.dataframe(filtered_rel, use_container_width=True)
