"""Task Explorer — Interactive drill-down and diagnostics for individual task decisions."""

from __future__ import annotations

import streamlit as st

from src.dashboard.sidebar import render_sidebar

st.set_page_config(
    page_title="Task Explorer | ARRRO Dashboard",
    page_icon="🔬",
    layout="wide",
)

st.markdown("### 🔬 **Task Explorer & Decision Inspector**")
st.markdown(
    "This page enables granular inspection of individual task executions, filtering by "
    "policy, outcome, task type, and assigned node."
)

run_data = render_sidebar()

if run_data is None:
    st.info("Select a valid run in the sidebar to inspect individual tasks.")
    st.stop()

tasks_df = run_data.tasks_df

if tasks_df is None or tasks_df.empty:
    st.warning(
        "⚠️ Individual task log data is unavailable for this run (`tasks.csv` not found)."
    )
    st.stop()

# Determine available columns
node_col = next(
    (c for c in ("node_id", "node", "selected_node") if c in tasks_df.columns),
    None,
)

# Filters Row
st.markdown("#### 🔍 Filter Tasks")
col_f1, col_f2, col_f3, col_f4 = st.columns(4)

filtered_df = tasks_df.copy()

with col_f1:
    if "policy" in tasks_df.columns:
        policies = ["All"] + sorted(tasks_df["policy"].dropna().unique().tolist())
        sel_policy = st.selectbox("Policy", options=policies)
        if sel_policy != "All":
            filtered_df = filtered_df[filtered_df["policy"] == sel_policy]

with col_f2:
    if "success" in tasks_df.columns:
        status_opts = ["All", "Success Only", "Failed Only"]
        sel_status = st.selectbox("Execution Status", options=status_opts)
        if sel_status == "Success Only":
            filtered_df = filtered_df[filtered_df["success"].astype(bool)]
        elif sel_status == "Failed Only":
            filtered_df = filtered_df[~filtered_df["success"].astype(bool)]

with col_f3:
    if "task_type" in tasks_df.columns:
        task_types = ["All"] + sorted(tasks_df["task_type"].dropna().unique().tolist())
        sel_ttype = st.selectbox("Task Type", options=task_types)
        if sel_ttype != "All":
            filtered_df = filtered_df[filtered_df["task_type"] == sel_ttype]

with col_f4:
    if node_col:
        nodes = ["All"] + sorted(tasks_df[node_col].dropna().unique().tolist())
        sel_node = st.selectbox("Edge Node", options=nodes)
        if sel_node != "All":
            filtered_df = filtered_df[filtered_df[node_col] == sel_node]

st.markdown(f"**Showing {len(filtered_df)} of {len(tasks_df)} tasks**")

if filtered_df.empty:
    st.info("No tasks match the active filters.")
    st.stop()

# Display interactive dataframe with selection capability
st.markdown("#### 📋 Task Selection Table")
st.caption("Select a task from the dropdown below or enter a Task ID to view its diagnostic panel.")

task_id_col = "task_id" if "task_id" in filtered_df.columns else filtered_df.columns[0]
task_ids = filtered_df[task_id_col].astype(str).tolist()

selected_task_id = st.selectbox(
    "Select Task ID to Inspect",
    options=task_ids,
    help="Select a specific task execution to view full decision and latency parameters.",
)

# Detailed Task Inspection Card
selected_row = filtered_df[filtered_df[task_id_col].astype(str) == selected_task_id].iloc[0]

st.markdown("---")
st.markdown(f"#### 🔎 **Task Detail Inspection: `{selected_task_id}`**")

c1, c2, c3, c4 = st.columns(4)

with c1:
    node_val = selected_row.get(node_col, "Unknown") if node_col else "Not logged"
    st.markdown(f"**Assigned Node:** `{node_val}`")
    if "policy" in selected_row:
        st.markdown(f"**Policy:** `{selected_row['policy']}`")

with c2:
    pred_lat = selected_row.get("predicted_latency_ms", None)
    if pred_lat is not None:
        st.markdown(f"**Predicted Latency:** `{pred_lat:.2f} ms`")
    else:
        st.markdown("**Predicted Latency:** `N/A`")

    act_lat = selected_row.get("actual_latency_ms", None)
    if act_lat is not None:
        st.markdown(f"**Actual Latency:** `{act_lat:.2f} ms`")
    else:
        st.markdown("**Actual Latency:** `N/A`")

with c3:
    is_success = bool(selected_row.get("success", True))
    status_label = "✅ Success" if is_success else "❌ Failed"
    st.markdown(f"**Outcome:** **{status_label}**")
    reason = selected_row.get("failure_reason", "Completed without error" if is_success else "Unspecified error")
    st.markdown(f"**Details / Reason:** _{reason}_")

with c4:
    # Show cost, risk, lambda ONLY if present in dataset
    cost_val = selected_row.get("performance_cost", None)
    if cost_val is not None:
        st.markdown(f"**Performance Cost:** `{cost_val}`")

    risk_val = selected_row.get("decision_risk", None)
    if risk_val is not None:
        st.markdown(f"**Decision Risk:** `{risk_val}`")

    lambda_val = selected_row.get("lambda_param", None)
    if lambda_val is not None:
        st.markdown(f"**Lambda (λ):** `{lambda_val}`")

with st.expander("🔍 View Filtered Tasks Table"):
    st.dataframe(filtered_df, use_container_width=True)
