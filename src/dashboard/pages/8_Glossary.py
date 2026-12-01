"""Glossary — Non-technical definitions of core edge computing and ARRRO concepts."""

from __future__ import annotations

import streamlit as st

from src.dashboard.sidebar import render_sidebar

st.set_page_config(
    page_title="Glossary | ARRRO Dashboard",
    page_icon="📖",
    layout="wide",
)

st.markdown("### 📖 **ARRRO Concept Glossary**")
st.markdown(
    "This page provides simple, plain-language definitions of core concepts used throughout "
    "the ARRRO dashboard to aid non-technical evaluators."
)

render_sidebar()

st.markdown("---")

GLOSSARY_TERMS: list[dict[str, str]] = [
    {
        "term": "Reliability",
        "tag": "Belief Score",
        "definition": (
            "How trustworthy an edge node's reported resources are. A score of 1.0 means the node "
            "consistently delivers the speed and memory it promises; lower scores indicate the node "
            "often underperforms or reports inaccurate telemetry."
        ),
    },
    {
        "term": "Uncertainty",
        "tag": "Confidence Bound",
        "definition": (
            "The degree of doubt about our reliability estimate for a node. When an edge node is newly "
            "added or hasn't reported data in a long time, uncertainty is high. As more tasks run and "
            "provide verification, uncertainty shrinks."
        ),
    },
    {
        "term": "Staleness",
        "tag": "Telemetry Freshness",
        "definition": (
            "The age of the last telemetry report received from an edge node. Resource reports that "
            "are seconds or minutes old may no longer reflect current edge loads, leading to scheduling "
            "mistakes if treated as fresh truth."
        ),
    },
    {
        "term": "Manipulation",
        "tag": "Adversarial or Faulty Reporting",
        "definition": (
            "Intentional or unintentional misreporting of capacity by an edge node (e.g., falsely claiming "
            "90% idle CPU to attract tasks). ARRRO identifies manipulation by verifying reported capacity "
            "against actual task execution latency."
        ),
    },
    {
        "term": "Lambda (λ)",
        "tag": "Risk Sensitivity Parameter",
        "definition": (
            "A tuning dial controlling risk tolerance in task placement. A low lambda prioritizes nominal "
            "speed/cost regardless of risk, while a high lambda heavily penalizes unreliable or uncertain "
            "nodes to prevent task failure."
        ),
    },
    {
        "term": "Baseline (Greedy)",
        "tag": "Comparative Standard",
        "definition": (
            "The standard scheduling policy that naively trusts all node reports at face value without "
            "accounting for unreliability or history. It serves as the baseline yardstick against which "
            "ARRRO's resilience is evaluated."
        ),
    },
    {
        "term": "Ablation",
        "tag": "Component Isolation",
        "definition": (
            "A scientific test where one specific component of ARRRO is turned off (such as removing "
            "the feedback loop or dropping the risk penalty). This proves that each individual mechanism "
            "meaningfully contributes to total performance."
        ),
    },
    {
        "term": "Completion Rate",
        "tag": "Primary Performance KPI",
        "definition": (
            "The percentage of total scheduled tasks that successfully finished within their time deadlines "
            "without crashing. Expressed directly as a percentage (e.g., 94.0 means 94.0%)."
        ),
    },
    {
        "term": "Seed",
        "tag": "Random Reproducibility",
        "definition": (
            "A starting number given to the random generator for simulated task arrivals and node faults. "
            "Running identical policies across multiple seeds ensures that observed advantages are robust "
            "and not merely lucky flukes."
        ),
    },
]

for item in GLOSSARY_TERMS:
    st.markdown(
        f"""
        <div style="background-color: rgba(241, 245, 249, 0.6); border: 1px solid rgba(226, 232, 240, 0.8);
                    border-radius: 8px; padding: 16px 20px; margin-bottom: 14px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <span style="font-size: 1.15rem; font-weight: 700; color: #1E293B;">{item['term']}</span>
                <span style="background-color: #E2E8F0; color: #475569; font-size: 0.75rem; font-weight: 600;
                             padding: 2px 8px; border-radius: 9999px;">{item['tag']}</span>
            </div>
            <p style="margin: 0; color: #334155; line-height: 1.5; font-size: 0.95rem;">{item['definition']}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
