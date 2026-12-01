"""Sweep — Parameter sensitivity sweep across unreliability levels (0.0 to 0.4)."""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from src.dashboard.sidebar import render_sidebar
from src.dashboard.theme import (
    apply_theme,
    get_policy_color,
    get_policy_dash,
    get_policy_label,
    get_policy_marker,
)

st.set_page_config(
    page_title="Parameter Sweep | ARRRO Dashboard",
    page_icon="📈",
    layout="wide",
)

st.markdown("### 📈 **Unreliability Parameter Sweep**")
st.markdown(
    "This page visualizes policy resilience trends as edge unreliability scales from "
    "0.0 (fully reliable) to 0.4 (severe failure injection), including seed variance bands."
)

run_data = render_sidebar()

if run_data is None:
    st.info("Select a valid run from the sidebar to inspect sweep curves.")
    st.stop()

df = run_data.summary_df.copy()

if "unreliability_level" not in df.columns:
    st.warning("⚠️ The current run dataset does not contain an 'unreliability_level' column.")
    st.stop()

# Helper to build sweep chart with shaded error bands
def build_sweep_chart(
    data: df,
    metric_col: str,
    metric_label: str,
    unit: str,
    higher_is_better: bool = True,
) -> go.Figure:
    fig = go.Figure()
    policies = sorted(data["policy"].unique().tolist())

    for pol in policies:
        pol_df = data[data["policy"] == pol]
        stats = (
            pol_df.groupby("unreliability_level")[metric_col]
            .agg(mean="mean", std="std")
            .reset_index()
        )
        stats["std"] = stats["std"].fillna(0.0)

        x_vals = stats["unreliability_level"].tolist()
        y_means = stats["mean"].round(2).tolist()
        y_upper = (stats["mean"] + stats["std"]).round(2).tolist()
        y_lower = (stats["mean"] - stats["std"]).clip(lower=0.0).round(2).tolist()

        color = get_policy_color(pol)
        dash = get_policy_dash(pol)
        marker = get_policy_marker(pol)
        label = get_policy_label(pol)

        # Convert hex color to rgba for shaded band
        hex_clean = color.lstrip("#")
        r, g, b = tuple(int(hex_clean[i : i + 2], 16) for i in (0, 2, 4))
        fill_color = f"rgba({r}, {g}, {b}, 0.15)"

        # Shaded band trace (upper bound + lower bound in reverse)
        fig.add_trace(
            go.Scatter(
                x=x_vals + x_vals[::-1],
                y=y_upper + y_lower[::-1],
                fill="toself",
                fillcolor=fill_color,
                line={"color": "rgba(255,255,255,0)"},
                hoverinfo="skip",
                showlegend=False,
                name=f"{label} ±1 std",
            )
        )

        # Main policy mean line trace
        fig.add_trace(
            go.Scatter(
                x=x_vals,
                y=y_means,
                mode="lines+markers",
                name=label,
                line={"color": color, "width": 3, "dash": dash},
                marker={"symbol": marker, "size": 8},
                hovertemplate=f"<b>{label}</b><br>Unreliability: %{{x:.2f}}<br>{metric_label}: %{{y:.2f}}{unit}<extra></extra>",
            )
        )

    direction_note = "Higher is Better" if higher_is_better else "Lower is Better"
    apply_theme(
        fig,
        title=f"{metric_label} vs. Unreliability Level ({direction_note})",
        xaxis_title="Unreliability Injection Level (0.0 = 0%, 0.4 = 40%)",
        yaxis_title=f"{metric_label} ({unit})",
        height=450,
    )
    return fig


# Metric Tabs
tab_comp, tab_lat, tab_energy, tab_error, tab_static = st.tabs(
    [
        "🎯 Completion Rate",
        "⚡ Latency",
        "🔋 Energy",
        "🎯 Prediction Error",
        "🖼️ Static Figures",
    ]
)

with tab_comp:
    st.caption("Percentage of offloaded tasks that successfully concluded without failure.")
    fig_comp = build_sweep_chart(
        df,
        metric_col="completion_rate",
        metric_label="Task Completion Rate",
        unit="%",
        higher_is_better=True,
    )
    st.plotly_chart(fig_comp, use_container_width=True)

with tab_lat:
    st.caption("Average execution and communication latency per task in milliseconds.")
    fig_lat = build_sweep_chart(
        df,
        metric_col="avg_latency_ms",
        metric_label="Average Latency",
        unit=" ms",
        higher_is_better=False,
    )
    st.plotly_chart(fig_lat, use_container_width=True)

with tab_energy:
    if "total_energy_j" in df.columns:
        st.caption("Total edge cluster energy consumed during execution in Joules.")
        fig_energy = build_sweep_chart(
            df,
            metric_col="total_energy_j",
            metric_label="Total Energy Consumption",
            unit=" J",
            higher_is_better=False,
        )
        st.plotly_chart(fig_energy, use_container_width=True)
    else:
        st.info("ℹ️ Energy measurements were not recorded for this experiment run.")

with tab_error:
    if "mean_prediction_error" in df.columns:
        st.caption("Mean absolute error between predicted and actual task latency in milliseconds.")
        fig_err = build_sweep_chart(
            df,
            metric_col="mean_prediction_error",
            metric_label="Prediction Error",
            unit=" ms",
            higher_is_better=False,
        )
        st.plotly_chart(fig_err, use_container_width=True)
    else:
        st.info("ℹ️ Prediction errors were not logged for this experiment run.")

with tab_static:
    st.markdown("#### 🖼️ **Runner-Generated Static Figures**")
    if run_data.figures:
        fig_cols = st.columns(min(len(run_data.figures), 2))
        for idx, fig_path in enumerate(run_data.figures):
            with fig_cols[idx % 2]:
                st.image(
                    str(fig_path),
                    caption=f"Generated Figure: {fig_path.name}",
                    use_column_width=True,
                )
    else:
        st.info("No static PNG figures found in this run directory.")

with st.expander("🔍 View Raw Sweep Dataset"):
    st.dataframe(df, use_container_width=True)
