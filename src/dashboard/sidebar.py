"""Sidebar module shared across all pages in the ARRRO Dashboard.

Provides run picking, auto-refresh polling, wording toggle, and status indicators.
"""

from __future__ import annotations

import time
from pathlib import Path

import streamlit as st

from src.dashboard.data import (
    DashboardDataError,
    RunData,
    RunInfo,
    list_runs,
    load_run,
)


def _get_default_search_dirs() -> list[Path]:
    """Find default experiment search directories."""
    cwd = Path.cwd()
    candidates = [
        cwd / "data" / "sample_run",
        cwd / "data",
        cwd / "results",
        cwd.parent / "results",
        Path("C:/Users/Prathiksha/OneDrive/Desktop/ARRRO-Vector/data/sample"),
        Path("C:/Users/Prathiksha/OneDrive/Desktop/ARRRO-new/outputs/results"),
    ]
    existing = [p.resolve() for p in candidates if p.exists()]
    return existing if existing else [cwd]


def get_current_max_mtime(run_path: Path) -> float:
    """Get the latest modification timestamp among files in a run directory."""
    if not run_path.exists():
        return 0.0
    mtimes: list[float] = [run_path.stat().st_mtime]
    for ext in ("*.csv", "*.json", "*.png", "*.yaml"):
        for f in run_path.glob(ext):
            try:
                mtimes.append(f.stat().st_mtime)
            except OSError:
                pass
    return max(mtimes) if mtimes else 0.0


def render_sidebar() -> RunData | None:
    """Render the consistent ARRRO sidebar across all dashboard pages.

    Returns:
        Loaded RunData instance, or None if no valid run is selected.
    """
    st.sidebar.markdown("## 🧭 **ARRRO Navigation**")

    # Session state initialization
    if "wording_mode" not in st.session_state:
        st.session_state["wording_mode"] = "plain"
    if "last_loaded_time" not in st.session_state:
        st.session_state["last_loaded_time"] = time.time()
    if "cached_run_mtime" not in st.session_state:
        st.session_state["cached_run_mtime"] = 0.0
    if "custom_results_dir" not in st.session_state:
        st.session_state["custom_results_dir"] = str(Path.cwd() / "data")

    # Wording toggle
    wording = st.sidebar.radio(
        "Display Mode",
        options=["Plain Language", "Technical"],
        index=0 if st.session_state["wording_mode"] == "plain" else 1,
        help="Switch between accessible non-technical summaries and technical metrics.",
    )
    st.session_state["wording_mode"] = (
        "plain" if wording == "Plain Language" else "technical"
    )

    st.sidebar.markdown("---")

    # Results Directory Input
    results_dir_input = st.sidebar.text_input(
        "Results Directory",
        value=st.session_state["custom_results_dir"],
        help="Path to folder containing ARRRO experiment run directories.",
    )
    st.session_state["custom_results_dir"] = results_dir_input
    results_path = Path(results_dir_input)

    # If the specified path doesn't have runs, check fallback sample directories
    runs = list_runs(results_path)
    if not runs:
        for candidate in _get_default_search_dirs():
            found = list_runs(candidate)
            if found:
                runs = found
                results_path = candidate
                break

    if not runs:
        st.sidebar.warning("⚠️ No experiment runs found in directory.")
        st.sidebar.info(
            "Expected run folders containing `summary.csv`, `tasks.csv`, or `experiment.json`."
        )
        return None

    # Run picker
    run_options = {
        f"{r.run_id} ({r.formatted_time})": r
        for r in runs
    }
    run_labels = list(run_options.keys())

    saved_run_id = st.session_state.get("selected_run_id", "")
    default_idx = 0
    for idx, (label, r_info) in enumerate(run_options.items()):
        if r_info.run_id == saved_run_id:
            default_idx = idx
            break

    selected_label = st.sidebar.selectbox(
        "Select Experiment Run",
        options=run_labels,
        index=default_idx,
        help="Runs are ordered newest first based on directory modification time.",
    )

    selected_run_info: RunInfo = run_options[selected_label]
    st.session_state["selected_run_id"] = selected_run_info.run_id

    # Auto-refresh and polling
    st.sidebar.markdown("---")
    auto_refresh = st.sidebar.toggle(
        "Auto-refresh (5s poll)",
        value=True,
        help="Check every ~5 seconds for updated files or new runs and refresh.",
    )

    # Time indicator
    elapsed = int(time.time() - st.session_state["last_loaded_time"])
    if elapsed < 60:
        time_text = f"Updated {elapsed} seconds ago"
    else:
        mins = elapsed // 60
        time_text = f"Updated {mins} minute{'s' if mins > 1 else ''} ago"
    st.sidebar.caption(f"⏱️ {time_text}")

    # File modification check
    current_mtime = get_current_max_mtime(selected_run_info.path)
    if st.session_state["cached_run_mtime"] == 0.0:
        st.session_state["cached_run_mtime"] = current_mtime
    elif current_mtime > st.session_state["cached_run_mtime"]:
        st.session_state["cached_run_mtime"] = current_mtime
        st.session_state["last_loaded_time"] = time.time()
        st.rerun()

    # Streamlit fragment for polling if auto-refresh enabled
    if auto_refresh:
        _render_poll_fragment(selected_run_info.path)

    # Load data
    try:
        run_data = load_run(selected_run_info.path)
        return run_data
    except (DashboardDataError, OSError, ValueError, KeyError) as e:
        st.sidebar.error(f"Error loading run: {e}")
        return None


@st.fragment(run_every="5s")
def _render_poll_fragment(run_path: Path) -> None:
    """Non-busy 5-second polling fragment to monitor file changes."""
    current_mtime = get_current_max_mtime(run_path)
    cached_mtime = st.session_state.get("cached_run_mtime", 0.0)
    if cached_mtime > 0 and current_mtime > cached_mtime:
        st.session_state["cached_run_mtime"] = current_mtime
        st.session_state["last_loaded_time"] = time.time()
        st.rerun()
