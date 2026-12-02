"""Core scheduler decision engine for ARRRO.

Evaluates feasible edge candidates, balances performance cost and task-specific
decision risk via lambda, and provides per-candidate diagnostic breakdowns.
"""

from __future__ import annotations

import math
from typing import Any

from src.common.schemas import (
    PlacementDecision,
    RankedCandidate,
    ReliabilityEstimate,
    ResourceReport,
    Task,
)
from src.scheduler.cost import calculate_cost
from src.scheduler.feasibility import is_feasible
from src.scheduler.risk import calculate_task_risk


def decide(
    task: Task,
    reports: list[ResourceReport],
    estimates: list[ReliabilityEstimate],
    risk_limit: float = 1.0,
    lambda_value: float = 2.0,
    performance_weights: dict[str, float] | None = None,
    decision_time: str | None = None,
    normalize_cost: bool = False,
    predictor: Any | None = None,
) -> PlacementDecision:
    """Select the optimal edge node for an offloading task.

    Args:
        task: Offloading task containing requirements and weights.
        reports: Real-time telemetry reports from candidate edge nodes.
        estimates: Multi-resource reliability and uncertainty estimates.
        risk_limit: Maximum permissible decision risk.
        lambda_value: Trade-off weight balancing cost and risk.
        performance_weights: Metric importance weights for performance cost.
        decision_time: ISO timestamp string for the decision.
        normalize_cost: If True, uses normalized cost in [0, 1] so lambda matters.
        predictor: Optional online regression predictor for latency estimation.

    Returns:
        PlacementDecision containing selected node and per-candidate breakdown.
    """
    if (
        not math.isfinite(risk_limit)
        or not math.isfinite(lambda_value)
        or risk_limit < 0
        or lambda_value < 0
    ):
        raise ValueError(
            "Risk limit and lambda must be finite and non-negative"
        )

    if performance_weights is None:
        performance_weights = {
            "cpu": 1.0,
            "ram": 1.0,
            "latency": 1.0,
            "queue": 1.0,
            "bandwidth": 1.0,
        }

    for name, weight in performance_weights.items():
        if not math.isfinite(weight) or weight < 0:
            raise ValueError(
                f"Performance weight '{name}' must be finite and non-negative"
            )

    estimate_by_node = {
        estimate.node_id: estimate for estimate in estimates
    }
    requirements = task.requirements
    weights = task.weights.model_dump()

    candidates = []

    for report in reports:
        resources = report.resources

        resource_values = {
            "cpu_pct": resources.cpu_pct,
            "ram_pct": resources.ram_pct,
            "bandwidth_mbps": resources.bandwidth_mbps,
            "latency_ms": resources.latency_ms,
            "queue_length": resources.queue_length,
        }

        for name, value in resource_values.items():
            if not math.isfinite(value):
                raise ValueError(
                    f"Resource '{name}' must be finite for node '{report.node_id}'"
                )

        if not is_feasible(resources, requirements):
            continue

        estimate = estimate_by_node.get(report.node_id)
        if estimate is None:
            raise ValueError(
                f"Missing reliability estimates for node '{report.node_id}'"
            )

        node = {
            "name": report.node_id,
            "cpu_pct": resources.cpu_pct,
            "ram_pct": resources.ram_pct,
            "bandwidth_mbps": resources.bandwidth_mbps,
            "latency_ms": resources.latency_ms,
            "queue_length": resources.queue_length,
        }

        reliability_data = {
            report.node_id: {
                name: value.model_dump()
                for name, value in estimate.resources.items()
            }
        }

        risk = calculate_task_risk(
            node,
            {"weights": weights},
            reliability_data,
        )

        # Expected execution time (using online predictor if provided, else report latency)
        expected_latency: float | None = None
        if predictor is not None and hasattr(predictor, "predict"):
            expected_latency = float(predictor.predict(report.node_id, report, task))
            # Use predicted latency in performance-cost calculation
            node_for_cost = dict(node)
            node_for_cost["latency_ms"] = expected_latency
        else:
            expected_latency = float(resources.latency_ms)
            node_for_cost = node

        # Performance cost calculation
        performance = calculate_cost(
            node_for_cost,
            performance_weights,
            normalize=normalize_cost,
            task_requirements=requirements,
        )

        if not math.isfinite(performance) or not math.isfinite(risk):
            raise ValueError(
                f"Calculated cost and risk must be finite for node '{report.node_id}'"
            )

        objective = performance + lambda_value * risk

        if not math.isfinite(objective):
            raise ValueError(
                f"Calculated objective must be finite for node '{report.node_id}'"
            )

        candidates.append({
            "node_id": report.node_id,
            "performance_cost": performance,
            "decision_risk": risk,
            "objective": objective,
            "expected_latency_ms": expected_latency,
        })

    if not candidates:
        raise ValueError("No feasible node is available for this task")

    eligible = [
        candidate for candidate in candidates
        if candidate["decision_risk"] <= risk_limit
    ]

    if eligible:
        ranked = sorted(
            eligible,
            key=lambda candidate: (
                candidate["objective"],
                candidate["node_id"],
            ),
        )
        reason_codes = ["RISK_LIMIT_MET"]
    else:
        ranked = sorted(
            candidates,
            key=lambda candidate: (
                candidate["decision_risk"],
                candidate["objective"],
                candidate["node_id"],
            ),
        )
        reason_codes = ["RISK_LIMIT_UNMET"]

    selected = ranked[0]

    return PlacementDecision(
        task_id=task.task_id,
        selected_node=selected["node_id"],
        decision_timestamp=decision_time or task.arrival_time,
        performance_cost=selected["performance_cost"],
        decision_risk=selected["decision_risk"],
        **{"lambda": lambda_value},
        objective=selected["objective"],
        ranked_candidates=[
            RankedCandidate(
                node_id=candidate["node_id"],
                objective=candidate["objective"],
                expected_latency_ms=candidate.get("expected_latency_ms"),
                performance_cost=candidate["performance_cost"],
                decision_risk=candidate["decision_risk"],
            )
            for candidate in ranked
        ],
        reason_codes=reason_codes,
    )
