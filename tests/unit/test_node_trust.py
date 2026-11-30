"""Unit tests for node-level trust baseline tracker."""

from __future__ import annotations

from src.common.schemas import ResourceMetrics, ResourceReport
from src.scheduler.node_trust import NodeLevelTrustTracker


def test_initial_trust_and_risk():
    """Verify default initial trust is 0.5 and risk is 1.0 - trust."""
    tracker = NodeLevelTrustTracker(initial_trust=0.5)
    assert tracker.get_trust("node-1") == 0.5
    assert tracker.get_risk("node-1") == 0.5


def test_trust_increases_on_success_and_decreases_on_failure():
    """Verify that successful executions build trust, while failures decrease trust."""
    tracker = NodeLevelTrustTracker(initial_trust=0.5, alpha=0.8)

    # Success: trust should increase
    t1 = tracker.record_execution_outcome("node-1", success=True)
    assert t1 > 0.5

    # More successes
    for _ in range(5):
        tracker.record_execution_outcome("node-1", success=True)
    assert tracker.get_trust("node-1") > 0.85

    # Failure: trust drops
    t_after_fail = tracker.record_execution_outcome("node-1", success=False)
    assert t_after_fail < tracker.get_trust("node-1") or t_after_fail < 0.85


def test_trust_penalizes_deadline_violation():
    """Verify that late task completion receives a lower trust update than timely completion."""
    tracker_ontime = NodeLevelTrustTracker(initial_trust=0.5, alpha=0.5)
    tracker_late = NodeLevelTrustTracker(initial_trust=0.5, alpha=0.5)

    ontime_trust = tracker_ontime.record_execution_outcome(
        "node-1", success=True, actual_latency_ms=25.0, deadline_ms=50.0
    )
    late_trust = tracker_late.record_execution_outcome(
        "node-1", success=True, actual_latency_ms=75.0, deadline_ms=50.0
    )

    assert ontime_trust > late_trust


def test_trust_to_reliability_estimates():
    """Verify conversion of single node trust into canonical ReliabilityEstimate objects."""
    tracker = NodeLevelTrustTracker(initial_trust=0.75)
    estimates = tracker.to_reliability_estimates(["node-A", "node-B"])

    assert len(estimates) == 2
    est_a = next(e for e in estimates if e.node_id == "node-A")

    assert est_a.resources["cpu"].reliability == 0.75
    assert est_a.resources["cpu"].uncertainty == 0.25
    assert est_a.resources["latency"].reliability == 0.75
    assert est_a.resources["latency"].uncertainty == 0.25
    assert "node_level" in est_a.signals


def test_anomalous_telemetry_never_increases_trust():
    """Verify anomalous telemetry strictly reduces or never increases trust, even at low initial trust."""
    tracker = NodeLevelTrustTracker(initial_trust=0.02)
    report = ResourceReport(
        timestamp="2026-11-30T10:00:00Z",
        node_id="node-anomalous",
        sequence=1,
        resources=ResourceMetrics(
            cpu_pct=150.0,
            ram_pct=20.0,
            bandwidth_mbps=50.0,
            latency_ms=10.0,
            queue_length=1,
            reported_at="2026-11-30T10:00:00Z",
        ),
    )
    initial_trust = tracker.get_trust("node-anomalous")
    updated_trust = tracker.update_from_report(report)
    assert updated_trust <= initial_trust
    assert updated_trust < 0.02
