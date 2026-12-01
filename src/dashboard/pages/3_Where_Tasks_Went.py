"""Where Tasks Went — Spatial node allocation and failure distribution heatmaps."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.dashboard.sidebar import render_sidebar
from src.dashboard.theme import apply_theme, get_policy_label

st.set_page_config(
    page_title="Where Tasks Went | ARRRO Dashboard",
    page_icon="🗺️",
    layout="wide",
)

st.markdown("### 🗺️ **Where Tasks Went: Node Allocation Heatmaps**")
st.markdown(
    "This page reveals node selection behavior and failure distributions across edge "
    "nodes for each offloading policy."
)

run_data = render_sidebar()

if run_data is None:
    st.info("Select a valid run in the sidebar to view task allocation distributions.")
    st.stop()

tasks_df = run_data.tasks_df

if tasks_df is None or tasks_df.empty:
    st.warning(
        "⚠️ Detailed task assignment data is unavailable for this run (`tasks.csv` not found)."
    )
    st.stop()

# Check for valid node column
node_cols = [c for c in tasks_df.columns if c in ("node_id", "node", "selected_node")]
if not node_cols:
    st.error(
        "⚠️ Cannot generate allocation heatmaps: Missing valid node column "
        "('node_id', 'node', or 'selected_node') in `tasks.csv`."
    )
    st.stop()

node_col = node_cols[0]

if "policy" not in tasks_df.columns:
    st.error("⚠️ Missing 'policy' column in `tasks.csv`.")
    st.stop()

# 1. Heatmap: Policy x Node Task Counts
count_matrix = pd.crosstab(tasks_df["policy"], tasks_df[node_col])
# Format policy labels
y_labels = [get_policy_label(p) for p in count_matrix.index]
x_labels = [str(col) for col in count_matrix.columns]

col1, col2 = st.columns(2)

with col1:
    fig_counts = go.Figure(
        data=go.Heatmap(
            z=count_matrix.values,
            x=x_labels,
            y=y_labels,
            colorscale="Blues",
            colorbar={"title": "Tasks"},
            text=count_matrix.values,
            texttemplate="%{text}",
            textfont={"size": 12},
        )
    )
    apply_theme(
        fig_counts,
        title="Total Tasks Allocated per Node (Policy × Node)",
        xaxis_title="Edge Node Identifier",
        yaxis_title="Policy",
        height=380,
    )
    st.plotly_chart(fig_counts, use_container_width=True)

# 2. Heatmap: Policy x Node Failures
with col2:
    if "success" in tasks_df.columns:
        # Failure count: count where success is False
        failed_tasks = tasks_df[~tasks_df["success"].astype(bool)]
        if not failed_tasks.empty:
            fail_matrix = pd.crosstab(failed_tasks["policy"], failed_tasks[node_col])
            # Reindex to match full count matrix dimensions
            fail_matrix = fail_matrix.reindex(
                index=count_matrix.index, columns=count_matrix.columns, fill_value=0
            )
        else:
            fail_matrix = pd.DataFrame(
                0, index=count_matrix.index, columns=count_matrix.columns
            )

        fig_failures = go.Figure(
            data=go.Heatmap(
                z=fail_matrix.values,
                x=x_labels,
                y=y_labels,
                colorscale="Reds",
                colorbar={"title": "Failures"},
                text=fail_matrix.values,
                texttemplate="%{text}",
                textfont={"size": 12},
            )
        )
        apply_theme(
            fig_failures,
            title="Failed Tasks per Node (Policy × Node)",
            xaxis_title="Edge Node Identifier",
            yaxis_title="Policy",
            height=380,
        )
        st.plotly_chart(fig_failures, use_container_width=True)
    else:
        st.info("ℹ️ Task success/failure status ('success' column) not logged in this run.")

with st.expander("🔍 View Raw Task Allocation Dataset"):
    st.dataframe(tasks_df, use_container_width=True)
