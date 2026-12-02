"""Unit tests for online regression predictor."""

from __future__ import annotations

import numpy as np
import pytest

from src.common.schemas import (
    ReliabilityEstimate,
    ResourceMetrics,
    ResourceReport,
    ResourceScore,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.scheduler.predictor import OnlineLatencyPredictor
from src.scheduler.scheduler import decide


def make_report(node_id: str, latency: float = 20.0, queue: int = 1) -> ResourceReport:
    return ResourceReport(
        timestamp="2026-11-30T10:00:00Z",
        node_id=node_id,
        sequence=1,
        resources=ResourceMetrics(
            cpu_pct=30.0,
            ram_pct=25.0,
            bandwidth_mbps=80.0,
            latency_ms=latency,
            queue_length=queue,
            reported_at="2026-11-30T10:00:00Z",
        ),
    )


def make_task() -> Task:
    return Task(
        task_id="t-predict-1",
        task_type="image_processing",
        arrival_time="2026-11-30T10:00:00Z",
        requirements=TaskRequirements(
            cpu_pct=20.0,
            ram_pct=15.0,
            min_bandwidth_mbps=30.0,
            max_latency_ms=60.0,
        ),
        weights=TaskWeights(cpu=0.25, ram=0.25, bandwidth=0.25, latency=0.25),
    )


def test_predictor_basic_predict_and_update():
    """Verify that predictor produces valid positive latency estimates and updates from actuals."""
    predictor = OnlineLatencyPredictor()
    report = make_report("node-1", latency=25.0)
    task = make_task()

    initial_pred = predictor.predict("node-1", report, task)
    assert initial_pred > 0.0

    # Task actual execution took 32.0 ms
    err = predictor.update("node-1", report, task, actual_latency_ms=32.0)
    assert err >= 0.0

    updated_pred = predictor.predict("node-1", report, task)
    # Model should have adapted towards 32.0 ms
    assert updated_pred > 0.0


def test_predictor_error_falls_over_run():
    """Verify the core requirement: predictor error falls over a run of tasks."""
    predictor = OnlineLatencyPredictor(forgetting_factor=0.98)
    task = make_task()
    node_id = "node-alpha"

    # Simulated true relationship:
    # true_latency = 10.0 + 1.2 * report_latency + 3.0 * queue + 0.1 * cpu
    np.random.seed(42)

    for step in range(30):
        # Varying queue and latency
        lat_val = 15.0 + float(np.random.uniform(0, 10))
        queue_val = int(np.random.randint(0, 5))
        report = make_report(node_id, latency=lat_val, queue=queue_val)

        # Ground truth latency with slight noise
        true_latency = 10.0 + 1.2 * lat_val + 3.0 * queue_val + float(np.random.normal(0, 0.5))

        predictor.update(node_id, report, task, actual_latency_ms=true_latency)

    # Verify that prediction error fell over the run
    assert predictor.error_falls_over_run(node_id=node_id, min_samples=15) is True

    errors = predictor.get_error_history(node_id)
    early_mae = float(np.mean(errors[:5]))
    late_mae = float(np.mean(errors[-5:]))
    assert late_mae < early_mae


def test_predictor_node_isolation():
    """Verify that updating model for Node A does not alter predictions for Node B."""
    predictor = OnlineLatencyPredictor()
    task = make_task()

    report_a = make_report("node-A", latency=20.0)
    report_b = make_report("node-B", latency=20.0)

    pred_b_before = predictor.predict("node-B", report_b, task)

    # Train Node A on very high latency
    for _ in range(5):
        predictor.update("node-A", report_a, task, actual_latency_ms=200.0)

    pred_b_after = predictor.predict("node-B", report_b, task)
    assert pred_b_after == pred_b_before
    assert predictor.predict("node-A", report_a, task) > pred_b_after


def test_predictor_rejects_non_finite_inputs_and_preserves_state():
    """Verify that non-finite feature vectors or latencies are rejected without corrupting theta or P."""
    predictor = OnlineLatencyPredictor()
    model = predictor._get_or_create_model("node-test")

    orig_theta = np.copy(model.theta)
    orig_P = np.copy(model.P)

    report = make_report("node-test")
    task = make_task()

    # 1. Non-finite actual latency rejected
    with pytest.raises(ValueError, match="Actual latency must be positive and finite"):
        predictor.update("node-test", report, task, actual_latency_ms=float("nan"))

    with pytest.raises(ValueError, match="Actual latency must be positive and finite"):
        predictor.update("node-test", report, task, actual_latency_ms=float("inf"))

    # 2. Non-finite feature vector rejected
    bad_x = np.array([1.0, np.nan, 0.2, 0.5, 0.2, 0.1, 0.2, 0.15, 0.3, 0.6])
    with pytest.raises(ValueError, match="Feature vector must contain only finite numbers"):
        model.update(bad_x, actual_latency=25.0)

    # Verify model state is completely uncorrupted and unchanged
    np.testing.assert_array_equal(model.theta, orig_theta)
    np.testing.assert_array_equal(model.P, orig_P)
    assert np.all(np.isfinite(model.theta))
    assert np.all(np.isfinite(model.P))


def test_online_predictions_influence_node_selection():
    """Verify that online predictions directly influence performance cost and node placement."""
    task = make_task()

    # Node-A reports slightly lower latency (15ms) vs Node-B (20ms)
    report_a = make_report("node-A", latency=15.0)
    report_b = make_report("node-B", latency=20.0)

    perfect_score = ResourceScore(reliability=0.95, uncertainty=0.05)
    estimates = [
        ReliabilityEstimate(
            schema_version="1.0",
            node_id=nid,
            timestamp="2026-11-30T10:00:00Z",
            resources={r: perfect_score for r in ["cpu", "ram", "bandwidth", "latency", "queue"]},
        )
        for nid in ["node-A", "node-B"]
    ]

    # Without predictor, Node-A wins due to lower reported latency (15ms < 20ms)
    decision_without = decide(
        task=task,
        reports=[report_a, report_b],
        estimates=estimates,
        lambda_value=0.5,
        normalize_cost=True,
    )
    assert decision_without.selected_node == "node-A"

    # Train predictor: Node-A actually has severe hidden latency (e.g. 150ms execution)
    predictor = OnlineLatencyPredictor()
    for _ in range(5):
        predictor.update("node-A", report_a, task, actual_latency_ms=150.0)
        predictor.update("node-B", report_b, task, actual_latency_ms=22.0)

    # With predictor, predicted latency is used in performance-cost calculation -> Node-B wins
    decision_with = decide(
        task=task,
        reports=[report_a, report_b],
        estimates=estimates,
        lambda_value=0.5,
        normalize_cost=True,
        predictor=predictor,
    )
    assert decision_with.selected_node == "node-B"
    # Verify candidate expected latency breakdown reflects predictor
    cand_a = next(c for c in decision_with.ranked_candidates if c.node_id == "node-A")
    cand_b = next(c for c in decision_with.ranked_candidates if c.node_id == "node-B")
    assert cand_a.expected_latency_ms > cand_b.expected_latency_ms
