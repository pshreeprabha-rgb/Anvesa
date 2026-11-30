"""Unit tests for scheduler policies answering identical requests."""

from __future__ import annotations

import pytest

from src.common.schemas import (
    PlacementDecision,
    ReliabilityEstimate,
    ResourceMetrics,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.scheduler.policies import PolicyType, schedule_with_policy


def get_shared_inputs() -> tuple[Task, list[ResourceReport], list[ReliabilityEstimate]]:
    task = Task(
        task_id="task-identical-001",
        task_type="industrial_defect_check",
        arrival_time="2026-11-30T10:00:00Z",
        requirements=TaskRequirements(
            cpu_pct=20.0,
            ram_pct=15.0,
            min_bandwidth_mbps=30.0,
            max_latency_ms=60.0,
        ),
        weights=TaskWeights(
            cpu=0.25,
            ram=0.15,
            bandwidth=0.30,
            latency=0.30,
        ),
    )

    reports = [
        ResourceReport(
            timestamp="2026-11-30T10:00:00Z",
            node_id="Node-A",
            sequence=1,
            resources=ResourceMetrics(
                cpu_pct=20.0,
                ram_pct=20.0,
                bandwidth_mbps=80.0,
                latency_ms=15.0,
                queue_length=1,
                reported_at="2026-11-30T10:00:00Z",
            ),
        ),
        ResourceReport(
            timestamp="2026-11-30T10:00:00Z",
            node_id="Node-B",
            sequence=1,
            resources=ResourceMetrics(
                cpu_pct=40.0,
                ram_pct=30.0,
                bandwidth_mbps=60.0,
                latency_ms=25.0,
                queue_length=2,
                reported_at="2026-11-30T10:00:00Z",
            ),
        ),
    ]

    estimates = [
        ReliabilityEstimate(
            node_id="Node-A",
            timestamp="2026-11-30T10:00:00Z",
            resources={
                "cpu": {"reliability": 0.85, "uncertainty": 0.15},
                "ram": {"reliability": 0.85, "uncertainty": 0.15},
                "bandwidth": {"reliability": 0.70, "uncertainty": 0.30},
                "latency": {"reliability": 0.80, "uncertainty": 0.20},
            },
        ),
        ReliabilityEstimate(
            node_id="Node-B",
            timestamp="2026-11-30T10:00:00Z",
            resources={
                "cpu": {"reliability": 0.95, "uncertainty": 0.05},
                "ram": {"reliability": 0.95, "uncertainty": 0.05},
                "bandwidth": {"reliability": 0.95, "uncertainty": 0.05},
                "latency": {"reliability": 0.95, "uncertainty": 0.05},
            },
        ),
    ]

    return task, reports, estimates


@pytest.mark.parametrize(
    "policy",
    [
        PolicyType.ARRRO,
        PolicyType.GREEDY,
        PolicyType.NO_FEEDBACK,
        PolicyType.NO_RISK,
        PolicyType.NODE_LEVEL_TRUST,
        PolicyType.ONLINE_ML,
    ],
)
def test_all_policies_return_valid_decision_on_identical_inputs(policy: PolicyType):
    """Core gate: every policy returns a valid PlacementDecision on identical inputs."""
    task, reports, estimates = get_shared_inputs()

    decision = schedule_with_policy(
        policy=policy,
        task=task,
        reports=reports,
        estimates=estimates,
        lambda_value=2.0,
        normalize_cost=True,
    )

    assert isinstance(decision, PlacementDecision)
    assert decision.task_id == task.task_id
    assert decision.selected_node in {"Node-A", "Node-B"}
    assert len(decision.ranked_candidates) == 2

    # Check that candidate breakdown is populated
    for cand in decision.ranked_candidates:
        assert cand.node_id in {"Node-A", "Node-B"}
        assert cand.objective is not None
        assert cand.performance_cost is not None
        assert cand.decision_risk is not None
        assert cand.expected_latency_ms is not None


def test_greedy_policy_ignores_risk():
    """Verify greedy baseline evaluates purely on performance cost."""
    task, reports, estimates = get_shared_inputs()
    decision = schedule_with_policy(
        policy=PolicyType.GREEDY,
        task=task,
        reports=reports,
        estimates=estimates,
    )
    assert decision.lambda_param == 0.0
    # Node-A has better latency and CPU -> Node-A should win in greedy
    assert decision.selected_node == "Node-A"


def test_schedule_with_policy_rejects_unsupported():
    """Verify schedule_with_policy raises ValueError for invalid policy names."""
    task, reports, estimates = get_shared_inputs()
    with pytest.raises(ValueError, match="Unsupported policy"):
        schedule_with_policy(
            policy="invalid_unknown_policy",
            task=task,
            reports=reports,
            estimates=estimates,
        )
