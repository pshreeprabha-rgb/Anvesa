"""Unit tests for normalized cost calculation and lambda sensitivity."""

from __future__ import annotations

from src.common.schemas import (
    ReliabilityEstimate,
    ResourceMetrics,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.scheduler.performance_model import (
    calculate_normalized_cost,
)
from src.scheduler.scheduler import decide


def make_test_task() -> Task:
    return Task(
        task_id="task-norm-01",
        task_type="image_inspection",
        arrival_time="2026-11-30T10:00:00Z",
        requirements=TaskRequirements(
            cpu_pct=20.0,
            ram_pct=15.0,
            min_bandwidth_mbps=30.0,
            max_latency_ms=50.0,
        ),
        weights=TaskWeights(
            cpu=0.25,
            ram=0.15,
            bandwidth=0.30,
            latency=0.30,
        ),
    )


def test_normalized_cost_bounds():
    """Verify that normalized cost is strictly bounded within [0.0, 1.0]."""
    weights = {"latency": 1.0, "queue": 1.0, "bandwidth": 1.0, "cpu": 1.0, "ram": 1.0}

    # Best-case node
    ideal_node = {
        "latency_ms": 0.0,
        "queue_length": 0,
        "bandwidth_mbps": 200.0,
        "cpu_pct": 0.0,
        "ram_pct": 0.0,
    }
    cost_ideal = calculate_normalized_cost(ideal_node, weights)
    assert 0.0 <= cost_ideal <= 0.1

    # Worst-case node
    congested_node = {
        "latency_ms": 200.0,
        "queue_length": 50,
        "bandwidth_mbps": 1.0,
        "cpu_pct": 100.0,
        "ram_pct": 100.0,
    }
    cost_congested = calculate_normalized_cost(congested_node, weights)
    assert 0.9 <= cost_congested <= 1.0


def test_normalized_cost_monotonicity():
    """Verify that increasing queue or latency increases cost, while bandwidth decreases cost."""
    weights = {"latency": 1.0, "queue": 1.0, "bandwidth": 1.0, "cpu": 1.0, "ram": 1.0}

    base_node = {
        "latency_ms": 20.0,
        "queue_length": 2,
        "bandwidth_mbps": 50.0,
        "cpu_pct": 30.0,
        "ram_pct": 30.0,
    }
    base_cost = calculate_normalized_cost(base_node, weights)

    # Higher latency
    high_lat_node = {**base_node, "latency_ms": 60.0}
    assert calculate_normalized_cost(high_lat_node, weights) > base_cost

    # Higher bandwidth -> lower cost
    high_bw_node = {**base_node, "bandwidth_mbps": 120.0}
    assert calculate_normalized_cost(high_bw_node, weights) < base_cost


def test_lambda_meaningfully_influences_decision():
    """Verify that normalized cost allows lambda in standard range [0.0, 3.0] to shift decisions.

    Node FastRisky: Low performance cost (fast latency, idle CPU), but high uncertainty/risk.
    Node SlowReliable: Higher performance cost (slower latency), but low uncertainty/risk.

    At lambda = 0.0 (performance only), FastRisky should be chosen.
    At lambda = 2.0 (risk penalty active), SlowReliable should be chosen.
    """
    task = make_test_task()

    reports = [
        ResourceReport(
            timestamp="2026-11-30T10:00:00Z",
            node_id="FastRisky",
            sequence=1,
            resources=ResourceMetrics(
                cpu_pct=10.0,
                ram_pct=10.0,
                bandwidth_mbps=90.0,
                latency_ms=10.0,
                queue_length=0,
                reported_at="2026-11-30T10:00:00Z",
            ),
        ),
        ResourceReport(
            timestamp="2026-11-30T10:00:00Z",
            node_id="SlowReliable",
            sequence=1,
            resources=ResourceMetrics(
                cpu_pct=40.0,
                ram_pct=40.0,
                bandwidth_mbps=40.0,
                latency_ms=35.0,
                queue_length=3,
                reported_at="2026-11-30T10:00:00Z",
            ),
        ),
    ]

    estimates = [
        ReliabilityEstimate(
            node_id="FastRisky",
            timestamp="2026-11-30T10:00:00Z",
            resources={
                "cpu": {"reliability": 0.3, "uncertainty": 0.8},
                "ram": {"reliability": 0.3, "uncertainty": 0.8},
                "bandwidth": {"reliability": 0.3, "uncertainty": 0.8},
                "latency": {"reliability": 0.3, "uncertainty": 0.8},
            },
        ),
        ReliabilityEstimate(
            node_id="SlowReliable",
            timestamp="2026-11-30T10:00:00Z",
            resources={
                "cpu": {"reliability": 0.95, "uncertainty": 0.05},
                "ram": {"reliability": 0.95, "uncertainty": 0.05},
                "bandwidth": {"reliability": 0.95, "uncertainty": 0.05},
                "latency": {"reliability": 0.95, "uncertainty": 0.05},
            },
        ),
    ]

    # At lambda = 0.0, performance dominates -> FastRisky selected
    dec_lambda_0 = decide(
        task=task,
        reports=reports,
        estimates=estimates,
        lambda_value=0.0,
        normalize_cost=True,
    )
    assert dec_lambda_0.selected_node == "FastRisky"

    # At lambda = 2.0, risk penalty overcomes cost difference -> SlowReliable selected
    dec_lambda_2 = decide(
        task=task,
        reports=reports,
        estimates=estimates,
        lambda_value=2.0,
        normalize_cost=True,
    )
    assert dec_lambda_2.selected_node == "SlowReliable"


def test_normalized_bandwidth_clamping_bounds():
    """Verify that normalized bandwidth cost is strictly bounded in [0.0, 1.0] across edge conditions."""
    weights = {"latency": 0.0, "queue": 0.0, "bandwidth": 1.0, "cpu": 0.0, "ram": 0.0}

    # Zero bandwidth -> maximum bandwidth cost (1.0)
    zero_bw_node = {"latency_ms": 10.0, "queue_length": 0, "bandwidth_mbps": 0.0, "cpu_pct": 0.0, "ram_pct": 0.0}
    assert calculate_normalized_cost(zero_bw_node, weights) == 1.0

    # Extremely high bandwidth -> cost clamps cleanly to 0.0
    huge_bw_node = {"latency_ms": 10.0, "queue_length": 0, "bandwidth_mbps": 10000.0, "cpu_pct": 0.0, "ram_pct": 0.0}
    assert calculate_normalized_cost(huge_bw_node, weights) == 0.0

    # Negative bandwidth input is clamped to non-negative without producing cost > 1.0
    neg_bw_node = {"latency_ms": 10.0, "queue_length": 0, "bandwidth_mbps": -50.0, "cpu_pct": 0.0, "ram_pct": 0.0}
    assert calculate_normalized_cost(neg_bw_node, weights) == 1.0
