"""Pure statistical helper functions for the ARRRO results dashboard.

All functions in this module are stateless, pure functions with no
dependencies on Streamlit or external UI frameworks.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd


def calculate_policy_stats(
    df: pd.DataFrame,
    metric: str = "completion_rate",
    unreliability: float | None = None,
) -> dict[str, dict[str, float]]:
    """Calculate mean and standard deviation across seeds for each policy.

    Args:
        df: DataFrame containing at least 'policy' and the metric column.
        metric: Column name of the metric to analyze.
        unreliability: Optional unreliability level to filter by.

    Returns:
        Dict mapping policy name to {'mean': float, 'std': float, 'count': int}.
    """
    if df.empty or metric not in df.columns:
        return {}

    sub_df = df
    if unreliability is not None and "unreliability_level" in df.columns:
        # Match with float tolerance
        sub_df = df[df["unreliability_level"].apply(
            lambda x: math.isclose(float(x), float(unreliability), abs_tol=1e-5)
        )]
        if sub_df.empty:
            sub_df = df

    stats: dict[str, dict[str, float]] = {}
    for policy, group in sub_df.groupby("policy"):
        vals = pd.to_numeric(group[metric], errors="coerce").dropna()
        if vals.empty:
            continue
        mean_val = float(vals.mean())
        # Sample standard deviation (ddof=1) if >1 samples, else 0.0
        std_val = float(vals.std(ddof=1)) if len(vals) > 1 else 0.0
        if math.isnan(std_val):
            std_val = 0.0
        stats[str(policy)] = {
            "mean": round(mean_val, 2),
            "std": round(std_val, 2),
            "count": len(vals),
        }
    return stats


def calculate_gap(arrro_val: float, baseline_val: float) -> float:
    """Calculate gap of ARRRO versus baseline (arrro - baseline).

    Args:
        arrro_val: Value observed under ARRRO policy.
        baseline_val: Value observed under baseline policy.

    Returns:
        Difference rounded to 2 decimal places.
    """
    return round(float(arrro_val) - float(baseline_val), 2)


def within_noise(
    a_mean: float,
    a_std: float,
    b_mean: float,
    b_std: float,
) -> bool:
    """Determine whether the difference between two policies is within noise.

    A difference is considered within noise if the absolute difference
    between their means is less than or equal to the maximum standard deviation
    across seeds (or pooled spread if both are positive).

    Args:
        a_mean: Mean of policy A.
        a_std: Standard deviation of policy A.
        b_mean: Mean of policy B.
        b_std: Standard deviation of policy B.

    Returns:
        True if the difference is within noise, False otherwise.
    """
    diff = abs(float(a_mean) - float(b_mean))
    spread_threshold = max(float(a_std), float(b_std), (float(a_std) + float(b_std)) / 2.0)
    return diff <= spread_threshold


def generate_verdict_sentence(
    total_tasks: int,
    arrro_completed: int,
    baseline_completed: int,
    is_noise: bool = False,
) -> str:
    """Convert Verdict outcomes into a clear plain-language explanation.

    Args:
        total_tasks: Total number of tasks scheduled in the evaluation.
        arrro_completed: Tasks successfully finished by ARRRO.
        baseline_completed: Tasks successfully finished by baseline.
        is_noise: Whether the difference is within seed-level variance.

    Returns:
        Plain language sentence.
    """
    base_sentence = (
        f"Out of {total_tasks} tasks, ARRRO completed {arrro_completed} "
        f"and the baseline completed {baseline_completed}."
    )
    if is_noise:
        return (
            f"{base_sentence} This difference is within experimental noise "
            "across random seeds, indicating both policies performed comparably."
        )
    if arrro_completed > baseline_completed:
        diff = arrro_completed - baseline_completed
        return (
            f"{base_sentence} ARRRO successfully completed {diff} more "
            "tasks by dynamically avoiding unreliable nodes."
        )
    if arrro_completed < baseline_completed:
        diff = baseline_completed - arrro_completed
        return (
            f"{base_sentence} The baseline completed {diff} more tasks under "
            "this specific configuration."
        )
    return f"{base_sentence} Both policies achieved identical completion counts."


def generate_ablation_sentence(
    component: str,
    metric_name: str,
    arrro_val: float,
    ablated_val: float,
    unit: str = "%",
) -> str:
    """Generate a plain-language ablation comparison sentence.

    Args:
        component: Name of removed component (e.g. 'feedback', 'risk awareness').
        metric_name: Name of metric (e.g. 'completion rate', 'average latency').
        arrro_val: Metric value with full ARRRO.
        ablated_val: Metric value when component is removed.
        unit: Unit of measurement (e.g. '%', 'ms').

    Returns:
        Plain language description.
    """
    diff = round(arrro_val - ablated_val, 2)
    if diff > 0:
        return (
            f"Without {component}, {metric_name} falls from "
            f"{arrro_val:.1f}{unit} to {ablated_val:.1f}{unit}."
        )
    if diff < 0:
        # e.g. latency rises
        return (
            f"Without {component}, {metric_name} increases from "
            f"{arrro_val:.1f}{unit} to {ablated_val:.1f}{unit}."
        )
    return (
        f"Without {component}, {metric_name} remains unchanged at "
        f"{arrro_val:.1f}{unit}."
    )


def generate_sweep_summary_sentence(
    metric_label: str,
    arrro_start: float,
    arrro_end: float,
    baseline_start: float,
    baseline_end: float,
    unit: str = "%",
) -> str:
    """Generate an executive summary of a sweep across unreliability levels.

    Args:
        metric_label: Human-readable metric name.
        arrro_start: ARRRO value at minimum unreliability.
        arrro_end: ARRRO value at maximum unreliability.
        baseline_start: Baseline value at minimum unreliability.
        baseline_end: Baseline value at maximum unreliability.
        unit: Unit string.

    Returns:
        Plain-language summary sentence.
    """
    arrro_drop = round(arrro_start - arrro_end, 1)
    base_drop = round(baseline_start - baseline_end, 1)
    return (
        f"Across increasing edge unreliability, ARRRO {metric_label} shifted "
        f"from {arrro_start:.1f}{unit} to {arrro_end:.1f}{unit} ({arrro_drop:+.1f}{unit}), "
        f"while the greedy baseline dropped from {baseline_start:.1f}{unit} to "
        f"{baseline_end:.1f}{unit} ({base_drop:+.1f}{unit})."
    )


def extract_verdict_metrics(
    summary_df: pd.DataFrame,
) -> dict[str, Any]:
    """Extract comparison metrics between ARRRO and Greedy from summary dataframe.

    Args:
        summary_df: Loaded summary dataframe.

    Returns:
        Dictionary containing metric values, counts, standard deviations, and noise flags.
    """
    if summary_df.empty:
        return {
            "total_tasks": 0,
            "arrro_completion": 0.0,
            "greedy_completion": 0.0,
            "arrro_completed": 0,
            "greedy_completed": 0,
            "arrro_latency": 0.0,
            "greedy_latency": 0.0,
            "arrro_failed": 0,
            "greedy_failed": 0,
            "is_completion_noise": False,
            "is_latency_noise": False,
            "seeds": 0,
            "node_count": 0,
            "lambda_param": 0.0,
        }

    # Normalize policy names
    df = summary_df.copy()
    df["norm_policy"] = df["policy"].astype(str).str.strip().str.lower()

    arrro_rows = df[df["norm_policy"].isin(["arrro", "vector", "arrro_full"])]
    greedy_rows = df[df["norm_policy"].isin(["greedy", "baseline", "resource_only"])]

    # If greedy not found, pick first non-arrro policy as baseline
    if greedy_rows.empty and not arrro_rows.empty:
        non_arrro = df[~df["norm_policy"].isin(["arrro", "vector", "arrro_full"])]
        if not non_arrro.empty:
            greedy_rows = df[df["norm_policy"] == non_arrro["norm_policy"].iloc[0]]

    def get_stats(sub: pd.DataFrame, col: str) -> tuple[float, float]:
        if sub.empty or col not in sub.columns:
            return 0.0, 0.0
        vals = pd.to_numeric(sub[col], errors="coerce").dropna()
        if vals.empty:
            return 0.0, 0.0
        m = float(vals.mean())
        s = float(vals.std(ddof=1)) if len(vals) > 1 else 0.0
        return m, 0.0 if math.isnan(s) else s

    arrro_comp, arrro_comp_std = get_stats(arrro_rows, "completion_rate")
    greedy_comp, greedy_comp_std = get_stats(greedy_rows, "completion_rate")

    arrro_lat, arrro_lat_std = get_stats(arrro_rows, "avg_latency_ms")
    greedy_lat, greedy_lat_std = get_stats(greedy_rows, "avg_latency_ms")

    total_tasks = 100
    if "total_tasks" in df.columns:
        t_vals = pd.to_numeric(df["total_tasks"], errors="coerce").dropna()
        if not t_vals.empty:
            total_tasks = int(t_vals.mean())

    arrro_completed = round(total_tasks * (arrro_comp / 100.0))
    greedy_completed = round(total_tasks * (greedy_comp / 100.0))

    arrro_failed = total_tasks - arrro_completed
    greedy_failed = total_tasks - greedy_completed

    if "failed_tasks" in arrro_rows.columns:
        f_vals = pd.to_numeric(arrro_rows["failed_tasks"], errors="coerce").dropna()
        if not f_vals.empty:
            arrro_failed = int(f_vals.mean())
    if "failed_tasks" in greedy_rows.columns:
        f_vals = pd.to_numeric(greedy_rows["failed_tasks"], errors="coerce").dropna()
        if not f_vals.empty:
            greedy_failed = int(f_vals.mean())

    seeds_count = len(df["seed"].unique()) if "seed" in df.columns else 1
    node_count = int(df["node_count"].iloc[0]) if "node_count" in df.columns else 10
    lambda_param = float(df["lambda_param"].iloc[0]) if "lambda_param" in df.columns else 2.0

    return {
        "total_tasks": total_tasks,
        "arrro_completion": round(arrro_comp, 2),
        "greedy_completion": round(greedy_comp, 2),
        "arrro_completion_std": round(arrro_comp_std, 2),
        "greedy_completion_std": round(greedy_comp_std, 2),
        "arrro_completed": arrro_completed,
        "greedy_completed": greedy_completed,
        "arrro_latency": round(arrro_lat, 2),
        "greedy_latency": round(greedy_lat, 2),
        "arrro_latency_std": round(arrro_lat_std, 2),
        "greedy_latency_std": round(greedy_lat_std, 2),
        "arrro_failed": arrro_failed,
        "greedy_failed": greedy_failed,
        "is_completion_noise": within_noise(
            arrro_comp, arrro_comp_std, greedy_comp, greedy_comp_std
        ),
        "is_latency_noise": within_noise(
            arrro_lat, arrro_lat_std, greedy_lat, greedy_lat_std
        ),
        "seeds": seeds_count,
        "node_count": node_count,
        "lambda_param": lambda_param,
    }

_T_CRIT_95: dict[int, float] = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
    6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
    11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
    16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    25: 2.060, 30: 2.042,
}
def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 1.96
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    for k in sorted(_T_CRIT_95.keys(), reverse=True):
        if df >= k:
            return _T_CRIT_95[k]
    return 1.96
def compute_paired_ci_verdict(
    summary_df: pd.DataFrame,
    metric: str = "completion_rate",
    unreliability: float | None = None,
) -> dict[str, Any]:
    """Compute a 95% confidence interval for (ARRRO - Greedy) across per-seed rows.
    Returns within_noise=None when fewer than 2 paired seeds exist so the UI
    only displays a statistical badge when backed by multi-seed CI numbers.
    """
    empty_res: dict[str, Any] = {
        "available": False,
        "within_noise": None,
        "metric": metric,
        "n_seeds": 0,
        "arrro_mean": None,
        "greedy_mean": None,
        "mean_diff": None,
        "std_diff": None,
        "ci_95_low": None,
        "ci_95_high": None,
        "verdict_text": "Insufficient multi-seed data for statistical verdict.",
    }
    if summary_df.empty or metric not in summary_df.columns or "policy" not in summary_df.columns:
        return empty_res
    df = summary_df.copy()
    if unreliability is not None and "unreliability_level" in df.columns:
        sub = df[
            df["unreliability_level"].apply(
                lambda x: math.isclose(float(x), float(unreliability), abs_tol=1e-5)
            )
        ]
        if not sub.empty:
            df = sub
    df["norm_policy"] = df["policy"].astype(str).str.strip().str.lower()
    df[metric] = pd.to_numeric(df[metric], errors="coerce")
    df = df.dropna(subset=[metric])
    arrro_df = df[df["norm_policy"].isin(["arrro", "vector", "arrro_full"])]
    greedy_df = df[df["norm_policy"].isin(["greedy", "baseline", "resource_only"])]
    if arrro_df.empty or greedy_df.empty:
        return empty_res
    if "seed" in df.columns:
        a_by_seed = arrro_df.groupby("seed")[metric].mean()
        g_by_seed = greedy_df.groupby("seed")[metric].mean()
        common_seeds = a_by_seed.index.intersection(g_by_seed.index)
        n = len(common_seeds)
        if n < 2:
            return empty_res
        diffs = (a_by_seed.loc[common_seeds] - g_by_seed.loc[common_seeds]).astype(float)
        arrro_mean = float(a_by_seed.loc[common_seeds].mean())
        greedy_mean = float(g_by_seed.loc[common_seeds].mean())
    else:
        n = min(len(arrro_df), len(greedy_df))
        if n < 2:
            return empty_res
        diffs = pd.Series(
            arrro_df[metric].iloc[:n].to_numpy() - greedy_df[metric].iloc[:n].to_numpy()
        )
        arrro_mean = float(arrro_df[metric].iloc[:n].mean())
        greedy_mean = float(greedy_df[metric].iloc[:n].mean())
    mean_diff = float(diffs.mean())
    std_diff = float(diffs.std(ddof=1))
    if math.isnan(std_diff):
        std_diff = 0.0
    se = std_diff / math.sqrt(n)
    margin = _t_critical_95(n - 1) * se
    ci_low = mean_diff - margin
    ci_high = mean_diff + margin
    is_within_noise = bool(ci_low <= 0.0 <= ci_high)
    if is_within_noise:
        verdict = f"Within noise (95% CI [{ci_low:+.2f}, {ci_high:+.2f}] across {n} seeds)."
    else:
        direction = "outperforms" if mean_diff > 0 else "trails"
        verdict = (
            f"Statistically significant: ARRRO {direction} Greedy by {mean_diff:+.2f} "
            f"(95% CI [{ci_low:+.2f}, {ci_high:+.2f}] across {n} seeds)."
        )
    return {
        "available": True,
        "within_noise": is_within_noise,
        "metric": metric,
        "n_seeds": n,
        "arrro_mean": round(arrro_mean, 2),
        "greedy_mean": round(greedy_mean, 2),
        "mean_diff": round(mean_diff, 2),
        "std_diff": round(std_diff, 2),
        "ci_95_low": round(ci_low, 2),
        "ci_95_high": round(ci_high, 2),
        "verdict_text": verdict,
    }

def compute_tasks_csv_verdict(
    tasks_df: pd.DataFrame,
    scenario: str | None = None,
    metric: str = "completion_rate",
) -> dict[str, Any]:
    """Aggregate per-task rows from results/faults/tasks.csv per (policy, seed) and compute 95% CI."""
    if tasks_df.empty:
        res = compute_paired_ci_verdict(pd.DataFrame(), metric=metric)
        res["scenario"] = scenario
        res["available_scenarios"] = []
        return res
    df = tasks_df.copy()
    scen_col = next((c for c in ("fault_scenario", "scenario") if c in df.columns), None)
    available_scenarios = (
        sorted(df[scen_col].dropna().astype(str).unique().tolist()) if scen_col else []
    )
    selected_scenario = scenario
    if scen_col:
        if selected_scenario and selected_scenario in available_scenarios:
            df = df[df[scen_col].astype(str) == selected_scenario]
        elif available_scenarios:
            selected_scenario = available_scenarios[0]
            df = df[df[scen_col].astype(str) == selected_scenario]
    if "success" in df.columns:
        df["_task_ok"] = (
            df["success"].astype(str).str.strip().str.lower().isin({"true", "1", "1.0", "yes"})
        ).astype(float)
    else:
        done_col = next((c for c in ("completed", "deadline_met", "passed") if c in df.columns), None)
        if done_col is not None:
            df["_task_ok"] = pd.to_numeric(df[done_col], errors="coerce").fillna(0.0)
        else:
            df["_task_ok"] = 0.0
    group_cols = [c for c in ("policy", "seed") if c in df.columns]
    per_seed = (
        df.groupby(group_cols, as_index=False)["_task_ok"]
        .mean()
        .rename(columns={"_task_ok": "completion_rate"})
    )
    per_seed["completion_rate"] = per_seed["completion_rate"] * 100.0
    verdict = compute_paired_ci_verdict(per_seed, metric="completion_rate")
    verdict["scenario"] = selected_scenario
    verdict["available_scenarios"] = available_scenarios
    return verdict
