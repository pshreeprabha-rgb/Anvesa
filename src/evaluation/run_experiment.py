"""ARRRO experiment runner.

Pipeline per task: simulation reports -> reliability tracker -> policy scheduler
(with normalized cost, online latency predictor, and node-level trust) ->
execution against ground truth -> feedback to tracker, predictor, and trust.
"""
import argparse
import json
import math
import os
import random
import subprocess
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import yaml

from src.common.event_logger import EventLogger
from src.common.schemas import ExecutionResult, ResourceReport
from src.evaluation.metrics import summarize_policy_run
from src.reliability.tracker import ReliabilityTracker
from src.scheduler.cost import calculate_cost
from src.scheduler.logging import log_placement_decision
from src.scheduler.node_trust import NodeLevelTrustTracker
from src.scheduler.policies import PolicyScheduler, PolicyType
from src.scheduler.predictor import OnlineLatencyPredictor
from src.simulation.execution import ExecutionSimulator
from src.simulation.faults import apply_fault_scenario
from src.simulation.nodes import generate_nodes
from src.simulation.reports import generate_reports
from src.simulation.tasks import generate_task_stream
from src.simulation.timeutil import sim_time_to_iso
from src.simulation.unreliability import UnreliabilityInjector

# Supported policies: policy name -> ReliabilityTracker config + PolicyType
POLICIES: dict[str, dict[str, Any]] = {
    # Full ARRRO: multi-resource reliability + uncertainty, feedback-updated, normalized cost, risk-aware.
    "arrro": {"tracker": {}, "policy_type": PolicyType.ARRRO},
    # Conventional baseline: trust all reports equally, minimize performance cost.
    "greedy": {
        "tracker": {"constant_reliability": True},
        "policy_type": PolicyType.GREEDY,
    },
    # Ablation: reliability is estimated from instantaneous signals, never corrected by feedback.
    "no_feedback": {
        "tracker": {"use_feedback": False},
        "policy_type": PolicyType.NO_FEEDBACK,
    },
    # Ablation: reliability is tracked, but scheduler ignores risk penalty (lambda = 0).
    "no_risk": {"tracker": {}, "policy_type": PolicyType.NO_RISK},
    # Related-work baseline: single scalar trust score per node.
    "node_level_trust": {
        "tracker": {},
        "policy_type": PolicyType.NODE_LEVEL_TRUST,
    },
    # Online ML variant: online RLS latency predictor replaces static latency in cost.
    "online_ml": {"tracker": {}, "policy_type": PolicyType.ONLINE_ML},
}
METRIC_COLUMNS = [
    "completion_rate",
    "failure_rate",
    "failed_tasks",
    "not_scheduled",
    "avg_latency_ms",
    "total_execution_time_ms",
    "total_energy_j",
    "mean_prediction_error",
    "avg_cost",
    "avg_raw_cost",
    "avg_node_trust",
]
def load_config(config_path: str) -> dict:
    """Load experiment configuration from YAML file."""
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    with open(config_path) as f:
        return yaml.safe_load(f)

def predict_rejection(report: ResourceReport) -> dict[str, float]:
    """What the report claimed, to compare with the state a rejection reveals."""
    r = report.resources
    return {
        "cpu_pct": r.cpu_pct,
        "ram_pct": r.ram_pct,
        "bandwidth_mbps": r.bandwidth_mbps,
    }
def run_policy(
    policy: str,
    node_count: int,
    task_count: int,
    unreliability: float,
    seed: int,
    lambda_value: float = 2.0,
    verbose: bool = False,
    load_decay_s: float = 1.0,
    event_logger: EventLogger | None = None,
    normalize_cost: bool = True,
    risk_limit: float = 1.0,
    performance_weights: dict[str, float] | None = None,
    fault_scenario: str = "normal",
    events_log_path: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one policy over one seeded scenario and return (task rows, summary)."""
    if policy not in POLICIES:
        raise ValueError(
            f"Unsupported policy '{policy}'. Supported: {sorted(POLICIES)}"
        )
    spec = POLICIES[policy]
    policy_type: PolicyType = spec["policy_type"]

    # Separate seeded streams so every policy sees identical nodes, faults, tasks,
    # and unreliable reports regardless of its own scheduling decisions.
    nodes = generate_nodes(node_count, random.Random(seed))
    apply_fault_scenario(nodes, fault_scenario, random.Random(seed + 10))
    tasks = generate_task_stream(task_count, random.Random(seed + 1))
    report_rng = random.Random(seed + 2)
    exec_rng = random.Random(seed + 3)
    injector = UnreliabilityInjector(level=unreliability)
    tracker = ReliabilityTracker(**spec["tracker"])
    predictor = OnlineLatencyPredictor()
    node_trust_tracker = NodeLevelTrustTracker()
    policy_scheduler = PolicyScheduler(
        predictor=predictor,
        node_trust_tracker=node_trust_tracker,
    )
    sim = ExecutionSimulator(rng=exec_rng)
    by_id = {n["id"]: n for n in nodes}

    weights_for_raw = performance_weights or {
        "cpu": 1.0,
        "ram": 1.0,
        "latency": 1.0,
        "queue": 1.0,
        "bandwidth": 1.0,
    }
    rows: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    utilization: list[dict[str, float]] = []
    for i, task in enumerate(tasks):
        now = float(i + 1)  # one task per simulated second
        step_ms = int(now * 1000)
        now_iso = sim_time_to_iso(now)
        if event_logger is not None:
            event_logger.log_part_released(
                photo_id=task.task_id,
                thumbnail_ref=None,
                deadline_ms=step_ms + int(task.requirements.max_latency_ms),
                ts_ms=step_ms,
            )
        reports = generate_reports(nodes, i + 1, now, report_rng, injector)
        estimates = [tracker.process_report(r, now_iso) for r in reports]
        report_by_id = {r.node_id: r for r in reports}
        if event_logger is not None:
            for rep in reports:
                rep_dt = datetime.fromisoformat(rep.resources.reported_at.replace("Z", "+00:00"))
                now_dt = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
                age_s = max(0.0, (now_dt - rep_dt).total_seconds())
                event_logger.log_report_received(
                    rep, report_age_s=round(age_s, 3), ts_ms=step_ms + 10
                )
            for est in estimates:
                event_logger.log_reliability_updated(est, ts_ms=step_ms + 20)
        row: dict[str, Any] = {
            "policy": policy,
            "seed": seed,
            "unreliability_level": unreliability,
            "fault_scenario": fault_scenario,
            "task_id": task.task_id,
            "task_type": task.task_type,
        }
        try:
            decision = policy_scheduler.schedule(
                policy=policy_type,
                task=task,
                reports=reports,
                estimates=estimates,
                risk_limit=risk_limit,
                lambda_value=lambda_value,
                performance_weights=performance_weights,
                decision_time=now_iso,
                normalize_cost=normalize_cost,
            )
        except ValueError as exc:
            if "No feasible node" not in str(exc):
                raise
            row.update(
                node_id=None,
                success=False,
                failure_reason="NO_FEASIBLE_NODE",
                risk=None,
                performance_cost=None,
                raw_cost=None,
                objective=None,
                node_trust=None,
                predicted_latency_ms=None,
                actual_latency_ms=None,
            )
            rows.append(row)
            results.append(
                {"task_id": task.task_id, "node_id": None, "success": False}
            )
            for node in nodes:
                sim.decay_node_load(node, load_decay_s)
            if verbose:
                print(f"  {task.task_id} {task.task_type:<17} -> no feasible node")
            continue
        run_context = {
            "policy": policy,
            "seed": seed,
            "unreliability_level": unreliability,
            "fault_scenario": fault_scenario,
        }
        if event_logger is not None:
            event_logger.log_placement_decided(
                decision, run_context=run_context, ts_ms=step_ms + 30
            )
        elif events_log_path is not None:
            log_placement_decision(
                decision, events_log_path, task=task, run_context=run_context
            )
        node = by_id[decision.selected_node]
        report = report_by_id[decision.selected_node]

        # Compute raw cost for evaluation comparison alongside normalized cost
        res_m = report.resources
        raw_cost = calculate_cost(
            {
                "cpu_pct": res_m.cpu_pct,
                "ram_pct": res_m.ram_pct,
                "bandwidth_mbps": res_m.bandwidth_mbps,
                "latency_ms": res_m.latency_ms,
                "queue_length": res_m.queue_length,
            },
            weights_for_raw,
            normalize=False,
        )

        # Generate prediction from OnlineLatencyPredictor (never hardcoded)
        predicted_latency = float(
            predictor.predict(decision.selected_node, report, task)
        )

        result: ExecutionResult = sim.execute_task(task, node, now)
        predicted = (
            {
                "latency_ms": predicted_latency,
                "cpu_pct": res_m.cpu_pct + task.requirements.cpu_pct * 0.4,
                "ram_pct": res_m.ram_pct + task.requirements.ram_pct * 0.3,
            }
            if result.success
            else predict_rejection(report)
        )
        result = result.model_copy(update={"predicted": predicted})
        # Feedback updates
        tracker.process_execution_feedback(result)
        actual_latency = result.actual.get("latency_ms")
        valid_latency = (
            actual_latency is not None
            and math.isfinite(actual_latency)
            and actual_latency > 0
        )
        updated_trust = node_trust_tracker.record_execution_outcome(
            node_id=decision.selected_node,
            success=result.success,
            actual_latency_ms=float(actual_latency) if valid_latency else None,
            deadline_ms=task.requirements.max_latency_ms,
        )
        if result.success and valid_latency and policy != "no_feedback":
            predictor.update(
                node_id=decision.selected_node,
                report=report,
                task=task,
                actual_latency_ms=float(actual_latency),
            )

        if event_logger is not None:
            finish_ms = step_ms + 40 + int(actual_latency or 0)
            event_logger.log_execution_finished(
                result,
                start_ms=step_ms + 40,
                finish_ms=finish_ms,
                ts_ms=finish_ms,
            )
            if result.success and actual_latency is not None:
                post_est = tracker.process_report(report, now_iso)
                trust_map = {
                    k: round(v.reliability, 4)
                    for k, v in post_est.resources.items()
                }
                event_logger.log_feedback_applied(
                    photo_id=task.task_id,
                    node_id=decision.selected_node,
                    predicted_time_ms=round(predicted["latency_ms"], 2),
                    actual_time_ms=round(actual_latency, 2),
                    updated_trust=trust_map,
                    ts_ms=finish_ms + 5,
                )
        row.update(
            node_id=decision.selected_node,
            success=result.success,
            failure_reason=result.failure_reason,
            risk=round(decision.decision_risk, 4),
            performance_cost=round(decision.performance_cost, 4),
            raw_cost=round(raw_cost, 4),
            objective=round(decision.objective, 4),
            node_trust=round(updated_trust, 4),
            predicted_latency_ms=(
                round(predicted_latency, 2) if result.success else None
            ),
            actual_latency_ms=(
                round(actual_latency, 2) if actual_latency is not None else None
            ),
        )
        rows.append(row)
        results.append(
            {
                "task_id": task.task_id,
                "node_id": decision.selected_node,
                "success": result.success,
                "actual": result.actual if result.success else {},
                "predicted": predicted if result.success else {},
            }
        )
        if verbose:
            status = "ok" if result.success else f"FAILED ({result.failure_reason})"
            detail = (
                f"pred={predicted_latency:.0f}ms act={actual_latency:.0f}ms"
                if result.success and actual_latency is not None
                else ""
            )
            print(
                f"  {task.task_id} {task.task_type:<17} -> "
                f"{decision.selected_node} risk={decision.decision_risk:.2f} "
                f"cost={decision.performance_cost:.2f} {detail} {status}"
            )
        for n in nodes:
            sim.decay_node_load(n, load_decay_s)
            ts = n["true_state"]
            utilization.append(
                {"cpu": ts["cpu_pct"] / 100.0, "ram": ts["ram_pct"] / 100.0}
            )
    summary = summarize_policy_run(policy, results, utilization)
    latencies = [r["actual_latency_ms"] for r in rows if r["success"] and r["actual_latency_ms"] is not None]
    costs = [r["performance_cost"] for r in rows if r["performance_cost"] is not None]
    raw_costs = [r["raw_cost"] for r in rows if r["raw_cost"] is not None]
    trusts = [r["node_trust"] for r in rows if r["node_trust"] is not None]

    # Average latency over completed tasks only; failed tasks have no latency.
    summary["avg_latency_ms"] = (
        round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    )
    summary["total_execution_time_ms"] = round(sum(latencies), 2)
    summary["failed_tasks"] = sum(1 for r in rows if not r["success"])
    summary["not_scheduled"] = sum(
        1 for r in rows if r["failure_reason"] == "NO_FEASIBLE_NODE"
    )
    summary["avg_cost"] = round(sum(costs) / len(costs), 4) if costs else 0.0
    summary["avg_raw_cost"] = (
        round(sum(raw_costs) / len(raw_costs), 4) if raw_costs else 0.0
    )
    summary["avg_node_trust"] = round(sum(trusts) / len(trusts), 4) if trusts else 0.0
    summary["unreliability_level"] = unreliability
    summary["fault_scenario"] = fault_scenario
    summary["seed"] = seed
    return rows, summary
def git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
def run_experiment(config_path: str, verbose: bool = False) -> pd.DataFrame:
    """Run every policy over every (fault_scenario, unreliability level, seed) in config."""
    config = load_config(config_path)
    sim_cfg = config["simulation"]
    sweep = config.get("sweep", {})
    sched_cfg = config.get("scheduler", {})

    levels = sweep.get("unreliability_levels", [sim_cfg["unreliability_level"]])
    seeds = sweep.get("seeds", [config.get("seed", 42)])
    policies = sweep.get("policies", list(POLICIES))
    fault_scenarios = sweep.get(
        "fault_scenarios", [sim_cfg.get("fault_scenario", "normal")]
    )

    lambda_value = sched_cfg.get("lambda_param", 2.0)
    normalize_cost = sched_cfg.get("normalize_cost", True)
    risk_limit = sched_cfg.get("risk_limit", 1.0)
    performance_weights = sched_cfg.get("performance_weights")
    out_dir = config.get("output", {}).get("results_dir", "results/run")
    log_events = config.get("output", {}).get("log_events", False)

    os.makedirs(out_dir, exist_ok=True)
    events_path = os.path.join(out_dir, "events.jsonl")
    if os.path.exists(events_path):
        os.remove(events_path)
    events_log_target = events_path if log_events else None

    print(f"[ARRRO] Experiment {config.get('experiment_id')} (git {git_sha()})")
    print(
        f"[ARRRO] nodes={sim_cfg['node_count']} tasks={sim_cfg['task_count']} "
        f"scenarios={fault_scenarios} levels={levels} seeds={seeds} "
        f"policies={policies} normalize_cost={normalize_cost} lambda={lambda_value}"
    )
    all_rows: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    for scenario in fault_scenarios:
        for level in levels:
            for seed in seeds:
                for policy in policies:
                    show = verbose and policy == "arrro"
                    if show:
                        print(
                            f"[ARRRO] policy=arrro scenario={scenario} "
                            f"level={level} seed={seed}"
                        )
                    log_this = (
                        policy == "arrro"
                        and scenario == fault_scenarios[-1]
                        and level == levels[-1]
                        and seed == seeds[0]
                    )
                    if log_this:
                        with EventLogger(out_dir) as logger:
                            logger.log_run_meta(
                                policy=policy,
                                seed=seed,
                                config=config,
                                git_sha=git_sha(),
                            )
                            rows, summary = run_policy(
                                policy,
                                sim_cfg["node_count"],
                                sim_cfg["task_count"],
                                level,
                                seed,
                                lambda_value,
                                verbose=show,
                                load_decay_s=sim_cfg.get("load_decay_s", 1.0),
                                event_logger=logger,
                                normalize_cost=normalize_cost,
                                risk_limit=risk_limit,
                                performance_weights=performance_weights,
                                fault_scenario=scenario,
                                events_log_path=events_log_target,
                            )
                    else:
                        rows, summary = run_policy(
                            policy,
                            sim_cfg["node_count"],
                            sim_cfg["task_count"],
                            level,
                            seed,
                            lambda_value,
                            verbose=show,
                            load_decay_s=sim_cfg.get("load_decay_s", 1.0),
                            normalize_cost=normalize_cost,
                            risk_limit=risk_limit,
                            performance_weights=performance_weights,
                            fault_scenario=scenario,
                            events_log_path=events_log_target,
                        )
                    all_rows.extend(rows)
                    summaries.append(summary)
    runs = pd.DataFrame(summaries)
    group_cols = (
        ["policy", "fault_scenario", "unreliability_level"]
        if len(fault_scenarios) > 1
        else ["policy", "unreliability_level"]
    )
    keep = [*group_cols, *METRIC_COLUMNS]
    table = (
        runs[keep]
        .groupby(group_cols, as_index=False)
        .mean(numeric_only=True)
        .round(2)
        .sort_values([*group_cols[1:], "policy"])
    )
    table.to_csv(os.path.join(out_dir, "summary.csv"), index=False)
    pd.DataFrame(all_rows).to_csv(os.path.join(out_dir, "tasks.csv"), index=False)
    with open(os.path.join(out_dir, "experiment.json"), "w") as f:
        json.dump(
            {
                "experiment_id": config.get("experiment_id"),
                "git_sha": git_sha(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "config": config,
            },
            f,
            indent=2,
        )
    print("\n[ARRRO] Results (mean over seeds)")
    print(table.to_string(index=False))
    print(
        f"\n[ARRRO] Wrote summary.csv, tasks.csv, experiment.json, events.jsonl to {out_dir}"
    )
    if len(levels) > 1 or len(fault_scenarios) > 1:
        try:
            from src.evaluation.plots import (
                generate_experiment_plots,
                generate_fault_scenario_plots,
            )
            figures = os.path.join(out_dir, "figures")
            if len(levels) > 1:
                generate_experiment_plots(os.path.join(out_dir, "summary.csv"), figures)
            if len(fault_scenarios) > 1:
                generate_fault_scenario_plots(
                    os.path.join(out_dir, "summary.csv"), figures
                )
            print(f"[ARRRO] Figures saved to {figures}")
        except ImportError:
            print("[ARRRO] matplotlib not installed; skipping figures")
    return table
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ARRRO Experiment Runner")
    parser.add_argument(
        "--config",
        type=str,
        default="configs/experiments/smoke.yaml",
        help="Path to experiment config YAML",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Print one line per ARRRO decision"
    )
    args = parser.parse_args()
    run_experiment(args.config, verbose=args.verbose)
