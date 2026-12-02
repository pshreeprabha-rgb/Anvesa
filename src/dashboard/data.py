"""Data access and loading layer for the ARRRO results dashboard.
ALL file reading, schema validation, and run discovery logic resides here.
Pages must NEVER parse CSV, JSON, or YAML files directly.
"""
from __future__ import annotations

import datetime
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st


class DashboardDataError(Exception):
    """Base exception for dashboard data access errors."""
class MissingFileError(DashboardDataError):
    """Raised when an essential experiment file is missing."""
class MissingColumnError(DashboardDataError):
    """Raised when required columns are missing in a dataset."""
@dataclass
class RunInfo:
    """Metadata describing an experiment run directory."""
    run_id: str
    path: Path
    modified_time: float
    formatted_time: str
    has_summary: bool = False
    has_tasks: bool = False
    has_config: bool = False
    has_events: bool = False
@dataclass
class RunData:
    """In-memory loaded data for a specific experiment run."""
    run_info: RunInfo
    summary_df: pd.DataFrame
    tasks_df: pd.DataFrame | None = None
    experiment_config: dict[str, Any] | None = None
    figures: list[Path] = field(default_factory=list)
    reliability_df: pd.DataFrame | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
REQUIRED_SUMMARY_COLUMNS: set[str] = {
    "policy",
    "completion_rate",
    "avg_latency_ms",
}
COLUMN_ALIASES: dict[str, str] = {
    "avg_latency": "avg_latency_ms",
    "latency_ms": "avg_latency_ms",
    "success_rate": "completion_rate",
    "completed_pct": "completion_rate",
    "fail_rate": "failure_rate",
    "node": "node_id",
    "selected_node": "node_id",
    "cost": "performance_cost",
    "risk": "decision_risk",
    "lambda": "lambda_param",
    "lambda_val": "lambda_param",
}
def _safe_read_file(
    file_path: Path,
    mode: str = "r",
    max_retries: int = 3,
    retry_delay: float = 0.1,
) -> str:
    """Read a file safely handling Windows file locks and sync delays."""
    for attempt in range(max_retries):
        try:
            with open(file_path, mode, encoding="utf-8") as f:
                return f.read()
        except (PermissionError, OSError) as e:
            if attempt == max_retries - 1:
                raise DashboardDataError(
                    f"File locked or inaccessible: {file_path}. Error: {e}"
                ) from e
            time.sleep(retry_delay * (2**attempt))
    return ""
def _safe_read_csv(
    file_path: Path,
    max_retries: int = 3,
    retry_delay: float = 0.1,
) -> pd.DataFrame:
    """Read CSV file safely with retry handling and column normalization."""
    for attempt in range(max_retries):
        try:
            df = pd.read_csv(file_path)
            rename_map = {}
            for col in df.columns:
                clean_col = str(col).strip()
                rename_map[col] = COLUMN_ALIASES.get(clean_col.lower(), clean_col)
            return df.rename(columns=rename_map)
        except (PermissionError, OSError) as e:
            if attempt == max_retries - 1:
                raise DashboardDataError(
                    f"CSV locked or inaccessible: {file_path}. Error: {e}"
                ) from e
            time.sleep(retry_delay * (2**attempt))
    return pd.DataFrame()
def _read_events_jsonl(file_path: Path) -> list[dict[str, Any]]:
    """Parse events.jsonl into a list of event dictionaries."""
    if not file_path.is_file():
        return []
    raw = _safe_read_file(file_path)
    events: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events
def _reliability_df_from_events(events: list[dict[str, Any]]) -> pd.DataFrame | None:
    """Build a per-node reliability DataFrame from reliability_updated events."""
    rel_rows = [e for e in events if e.get("event") == "reliability_updated"]
    if not rel_rows:
        return None
    df = pd.DataFrame(rel_rows)
    if "ts_ms" in df.columns:
        unique_ts = sorted(df["ts_ms"].unique())
        ts_to_step = {ts: idx + 1 for idx, ts in enumerate(unique_ts)}
        df["step"] = df["ts_ms"].map(ts_to_step)
        df["timestamp"] = df["ts_ms"]
    # Aggregate mean across resources per (step, node_id) so 5_Reliability.py plots one clean curve per node
    grouped = (
        df.groupby(["step", "timestamp", "node_id"], as_index=False)[
            ["reliability", "uncertainty"]
        ]
        .mean()
        .round(4)
    )
    return grouped
def list_runs(results_dir: str | Path) -> list[RunInfo]:
    """Discover experiment runs in results_dir, sorted newest first."""
    base_path = Path(results_dir).resolve()
    if not base_path.exists() or not base_path.is_dir():
        return []
    runs: list[RunInfo] = []
    summary_at_root = (base_path / "summary.csv").is_file()
    if summary_at_root:
        mtime = (base_path / "summary.csv").stat().st_mtime
        fmt_time = datetime.datetime.fromtimestamp(mtime, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        runs.append(
            RunInfo(
                run_id=base_path.name,
                path=base_path,
                modified_time=mtime,
                formatted_time=fmt_time,
                has_summary=True,
                has_tasks=(base_path / "tasks.csv").is_file(),
                has_config=(base_path / "experiment.json").is_file(),
                has_events=(base_path / "events.jsonl").is_file(),
            )
        )
    for item in base_path.iterdir():
        if item.is_dir() and not item.name.startswith((".", "_")):
            summary_file = item / "summary.csv"
            has_summary = summary_file.is_file()
            has_tasks = (item / "tasks.csv").is_file()
            has_config = (item / "experiment.json").is_file()
            has_events = (item / "events.jsonl").is_file()
            if has_summary or has_tasks or has_config or has_events:
                ref_file = summary_file if has_summary else item
                try:
                    mtime = ref_file.stat().st_mtime
                except OSError:
                    mtime = item.stat().st_mtime
                fmt_time = datetime.datetime.fromtimestamp(mtime, tz=datetime.timezone.utc).strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
                runs.append(
                    RunInfo(
                        run_id=item.name,
                        path=item,
                        modified_time=mtime,
                        formatted_time=fmt_time,
                        has_summary=has_summary,
                        has_tasks=has_tasks,
                        has_config=has_config,
                        has_events=has_events,
                    )
                )
    runs.sort(key=lambda r: r.modified_time, reverse=True)
    return runs
def _load_run_from_disk(run_path: Path) -> RunData:
    """Internal uncached loader that parses run files from disk."""
    if not run_path.exists():
        raise MissingFileError(f"Run directory not found: {run_path}")
    summary_file = run_path / "summary.csv"
    if not summary_file.exists():
        raise MissingFileError(
            f"Required file 'summary.csv' is missing in run directory: {run_path}"
        )
    summary_df = _safe_read_csv(summary_file)
    missing_cols = REQUIRED_SUMMARY_COLUMNS - set(summary_df.columns)
    if missing_cols:
        raise MissingColumnError(
            f"File 'summary.csv' in '{run_path.name}' is missing required columns: "
            f"{sorted(missing_cols)}. Available columns: {list(summary_df.columns)}"
        )
    tasks_file = run_path / "tasks.csv"
    tasks_df: pd.DataFrame | None = None
    if tasks_file.exists():
        try:
            tasks_df = _safe_read_csv(tasks_file)
        except (OSError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
            tasks_df = None
    config_file = run_path / "experiment.json"
    experiment_config: dict[str, Any] | None = None
    if config_file.exists():
        try:
            content = _safe_read_file(config_file)
            experiment_config = json.loads(content)
        except (OSError, ValueError, json.JSONDecodeError):
            experiment_config = None
    events_file = run_path / "events.jsonl"
    events = _read_events_jsonl(events_file)
    figures: list[Path] = []
    for ext in ("*.png", "*.jpg", "*.jpeg"):
        figures.extend(run_path.glob(ext))
        figures_subdir = run_path / "figures"
        if figures_subdir.is_dir():
            figures.extend(figures_subdir.glob(ext))
    figures = sorted(figures, key=lambda p: p.name)
    reliability_file = run_path / "reliability.csv"
    reliability_df: pd.DataFrame | None = None
    if reliability_file.exists():
        try:
            reliability_df = _safe_read_csv(reliability_file)
        except (OSError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
            reliability_df = None
    if reliability_df is None and events:
        reliability_df = _reliability_df_from_events(events)
    mtime = summary_file.stat().st_mtime
    run_info = RunInfo(
        run_id=run_path.name,
        path=run_path,
        modified_time=mtime,
        formatted_time=datetime.datetime.fromtimestamp(mtime, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        has_summary=True,
        has_tasks=tasks_df is not None,
        has_config=experiment_config is not None,
        has_events=bool(events),
    )
    return RunData(
        run_info=run_info,
        summary_df=summary_df,
        tasks_df=tasks_df,
        experiment_config=experiment_config,
        figures=figures,
        reliability_df=reliability_df,
        events=events,
    )
@st.cache_data(show_spinner=False)
def _cached_loader(run_path_str: str, mtime_key: float) -> RunData:
    """Streamlit cached wrapper indexed by run path and modification timestamp."""
    return _load_run_from_disk(Path(run_path_str))
def load_run(run_dir: str | Path) -> RunData:
    """Load all experiment data from run_dir with caching and column validation."""
    path = Path(run_dir).resolve()
    if not path.exists():
        raise MissingFileError(f"Run directory does not exist: {path}")
    summary_file = path / "summary.csv"
    if not summary_file.exists():
        raise MissingFileError(
            f"Missing required file 'summary.csv' in run folder: {path}"
        )
    mtime = summary_file.stat().st_mtime
    for extra_name in ("tasks.csv", "experiment.json", "events.jsonl", "reliability.csv"):
        extra_file = path / extra_name
        if extra_file.exists():
            mtime = max(mtime, extra_file.stat().st_mtime)
    return _cached_loader(str(path), mtime)
