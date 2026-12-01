"""Consistent color, styling, and Plotly visualization theme for ARRRO Dashboard.

Enforces uniform policy colors, line dashes, markers, and accessible styling
across light and dark Streamlit themes.
"""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

# Canonical policy color palette
POLICY_COLORS: dict[str, str] = {
    "arrro": "#2563EB",  # Accent blue
    "arrro_full": "#2563EB",
    "vector": "#2563EB",
    "no_feedback": "#D97706",  # Distinct warm amber
    "no_risk": "#059669",  # Distinct emerald teal
    "greedy": "#475569",  # Distinct slate gray
    "baseline": "#475569",
    "resource_only": "#6B7280",
}

# Policy line styling (dash pattern)
POLICY_DASHES: dict[str, str] = {
    "arrro": "solid",
    "arrro_full": "solid",
    "vector": "solid",
    "no_feedback": "dash",
    "no_risk": "dashdot",
    "greedy": "dot",
    "baseline": "dot",
    "resource_only": "dot",
}

# Policy scatter marker symbols
POLICY_MARKERS: dict[str, str] = {
    "arrro": "circle",
    "arrro_full": "circle",
    "vector": "circle",
    "no_feedback": "square",
    "no_risk": "triangle-up",
    "greedy": "diamond",
    "baseline": "diamond",
    "resource_only": "cross",
}

# Human-readable policy display labels
POLICY_LABELS: dict[str, str] = {
    "arrro": "ARRRO (Full Method)",
    "arrro_full": "ARRRO (Full Method)",
    "vector": "ARRRO (Risk-Aware)",
    "no_feedback": "No-Feedback Ablation",
    "no_risk": "No-Risk Ablation",
    "greedy": "Greedy (Baseline)",
    "baseline": "Greedy (Baseline)",
    "resource_only": "Resource-Only Baseline",
}


def normalize_policy_name(policy: str) -> str:
    """Normalize policy string for consistent key lookup."""
    clean = str(policy).strip().lower().replace("-", "_").replace(" ", "_")
    return clean


def get_policy_color(policy: str) -> str:
    """Return the assigned hex color for a given policy name."""
    norm = normalize_policy_name(policy)
    return POLICY_COLORS.get(norm, "#6366F1")


def get_policy_dash(policy: str) -> str:
    """Return line dash style for a given policy name."""
    norm = normalize_policy_name(policy)
    return POLICY_DASHES.get(norm, "solid")


def get_policy_marker(policy: str) -> str:
    """Return marker symbol for a given policy name."""
    norm = normalize_policy_name(policy)
    return POLICY_MARKERS.get(norm, "circle")


def get_policy_label(policy: str) -> str:
    """Return presentation label for a policy."""
    norm = normalize_policy_name(policy)
    return POLICY_LABELS.get(norm, policy)


def apply_theme(
    fig: go.Figure,
    title: str = "",
    xaxis_title: str = "",
    yaxis_title: str = "",
    height: int = 420,
    show_legend: bool = True,
    barmode: str | None = None,
) -> go.Figure:
    """Apply accessible, theme-safe layout properties to a Plotly figure.

    Works seamlessly across Streamlit light and dark modes by utilizing
    neutral font colors and transparent backgrounds with subtle gridlines.
    """
    layout_kwargs: dict[str, Any] = {
        "title": {
            "text": f"<b>{title}</b>",
            "font": {"size": 15},
            "x": 0.01,
            "xanchor": "left",
        },
        "height": height,
        "margin": {"l": 50, "r": 30, "t": 60, "b": 50},
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "hovermode": "closest",
        "showlegend": show_legend,
        "legend": {
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1.0,
            "bgcolor": "rgba(0,0,0,0)",
        },
        "xaxis": {
            "title": xaxis_title,
            "showgrid": True,
            "gridcolor": "rgba(150, 150, 150, 0.2)",
            "zeroline": False,
        },
        "yaxis": {
            "title": yaxis_title,
            "showgrid": True,
            "gridcolor": "rgba(150, 150, 150, 0.2)",
            "zeroline": False,
        },
    }

    if barmode:
        layout_kwargs["barmode"] = barmode

    fig.update_layout(**layout_kwargs)
    return fig


def render_noise_badge(is_within_noise: bool) -> str:
    """Generate HTML badge markup for noise status."""
    if is_within_noise:
        return (
            '<span style="background-color: #FEF3C7; color: #92400E; '
            'padding: 3px 8px; border-radius: 9999px; font-size: 0.8rem; '
            'font-weight: 600; border: 1px solid #FCD34D;">'
            '⚠️ Within Noise'
            '</span>'
        )
    return (
        '<span style="background-color: #D1FAE5; color: #065F46; '
        'padding: 3px 8px; border-radius: 9999px; font-size: 0.8rem; '
        'font-weight: 600; border: 1px solid #6EE7B7;">'
        '✓ Statistically Distinct'
        '</span>'
    )
