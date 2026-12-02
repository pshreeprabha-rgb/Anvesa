"""Run and Files â€” Experiment execution launcher and raw artifact explorer."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

from src.dashboard.sidebar import render_sidebar

st.set_page_config(
    page_title="Run and Files | ARRRO Dashboard",
    page_icon="âš™ï¸",
    layout="wide",
)

st.markdown("### âš™ï¸ **Run Experiments & Artifact Explorer**")
st.markdown(
    "This page allows launching evaluation experiments via the official runner CLI "
    "and inspecting or downloading raw output artifacts."
)

run_data = render_sidebar()

# --- Section 1: Experiment Runner ---
st.markdown("---")
st.markdown("#### ðŸš€ **Launch Experiment Pipeline**")

# Discover ARRRO core project root containing src/evaluation/run_experiment.py
CANDIDATE_PROJECT_ROOTS = [
    Path.cwd(),
    Path.cwd().parent / "ARRRO-Vector",
    Path.cwd(),
]

project_root: Path | None = None
for cand in CANDIDATE_PROJECT_ROOTS:
    if (cand / "src" / "evaluation" / "run_experiment.py").is_file():
        project_root = cand.resolve()
        break

# Discover experiment YAML configs
config_dirs = [
    Path.cwd() / "configs" / "experiments",
]
if project_root:
    config_dirs.append(project_root / "configs" / "experiments")

found_configs: list[Path] = []
for c_dir in config_dirs:
    if c_dir.is_dir():
        found_configs.extend(c_dir.glob("*.yaml"))
        found_configs.extend(c_dir.glob("*.yml"))

found_configs = sorted({p.resolve(): p for p in found_configs}.values(), key=lambda p: p.name)

col_run1, col_run2 = st.columns([3, 2])

with col_run1:
    if found_configs:
        config_labels = {f"{c.name} ({c.parent.name})": c for c in found_configs}
        chosen_label = st.selectbox(
            "Select Experiment Configuration",
            options=list(config_labels.keys()),
            help="YAML file specifying node counts, seeds, unreliability, and scheduler parameters.",
        )
        selected_config_path = config_labels[chosen_label]
    else:
        st.warning("âš ï¸ No experiment configuration files found in `configs/experiments/`.")
        selected_config_path = None

with col_run2:
    st.markdown("**Runner Execution Status**")
    if project_root:
        st.success(f"Runner located: `{project_root.name}`")
    else:
        st.error(
            "Runner `src/evaluation/run_experiment.py` not detected in candidate paths. "
            "Execution is disabled."
        )

# Runner Execution State
if "is_running_experiment" not in st.session_state:
    st.session_state["is_running_experiment"] = False

btn_disabled = (
    project_root is None
    or selected_config_path is None
    or st.session_state["is_running_experiment"]
)

run_button = st.button(
    "â–¶ï¸ Run Experiment",
    disabled=btn_disabled,
    help="Executes: python -m src.evaluation.run_experiment --config <path>",
)

if run_button and project_root and selected_config_path:
    st.session_state["is_running_experiment"] = True
    st.info(f"Launching: `python -m src.evaluation.run_experiment --config {selected_config_path}`")

    # Command execution
    cmd = [
        sys.executable,
        "-m",
        "src.evaluation.run_experiment",
        "--config",
        str(selected_config_path),
    ]

    output_container = st.empty()
    collected_logs: list[str] = []

    try:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(project_root)
        process = subprocess.Popen(
            cmd,
            cwd=str(project_root),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )

        if process.stdout:
            for line in iter(process.stdout.readline, ""):
                collected_logs.append(line)
                output_container.code("".join(collected_logs[-25:]), language="text")

        process.wait()
        if process.returncode == 0:
            st.success("ðŸŽ‰ Experiment completed successfully!")
        else:
            st.error(f"âŒ Experiment exited with return code {process.returncode}")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        st.error(f"Failed to execute experiment runner: {exc}")
    finally:
        st.session_state["is_running_experiment"] = False

# --- Section 2: Experiment.json Metadata Viewer ---
st.markdown("---")
st.markdown("#### ðŸ“„ **Run Metadata (`experiment.json`)**")

if run_data and run_data.experiment_config:
    meta_df = pd.DataFrame(
        [
            {"Parameter": k, "Value": str(v)}
            for k, v in run_data.experiment_config.items()
        ]
    )
    st.dataframe(meta_df, use_container_width=True, hide_index=True)
else:
    st.info("â„¹ï¸ No `experiment.json` metadata found for the current run.")

# --- Section 3: Raw Artifact Browser & Downloads ---
st.markdown("---")
st.markdown("#### ðŸ“ **Raw File Listing & Downloads**")

if run_data and run_data.run_info.path.exists():
    run_dir = run_data.run_info.path
    files = [p for p in run_dir.rglob("*") if p.is_file()]

    if files:
        for f in sorted(files, key=lambda x: x.name):
            rel_name = f.relative_to(run_dir)
            size_kb = f.stat().st_size / 1024.0
            col_f1, col_f2 = st.columns([4, 1])
            with col_f1:
                st.markdown(f"ðŸ“„ **`{rel_name}`** ({size_kb:.1f} KB)")
            with col_f2, open(f, "rb") as file_bytes:
                st.download_button(
                    label="â¬‡ï¸ Download",
                    data=file_bytes.read(),
                    file_name=f.name,
                    key=f"dl_{rel_name}",
                )
    else:
        st.info("No files found in run directory.")
else:
    st.info("Select a valid run directory in the sidebar to browse raw files.")

