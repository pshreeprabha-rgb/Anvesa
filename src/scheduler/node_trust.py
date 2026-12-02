"""Node-Level Trust Baseline tracker for comparative evaluation.

Implements a single holistic trust score per edge node, reflecting the conventional
approach in related edge offloading literature (e.g. Bradbury et al., Kong et al.)
where trust is attached to the node rather than decomposed into per-resource dimensions.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from src.common.schemas import (
    ReliabilityEstimate,
    ResourceReport,
    ResourceScore,
)


class NodeLevelTrustTracker:
    """Maintains a single scalar trust score T(i) in [0.0, 1.0] for each edge node."""

    def __init__(
        self,
        initial_trust: float = 0.5,
        alpha: float = 0.80,
    ) -> None:
        """Initialize tracker.

        Args:
            initial_trust: Neutral prior trust for new nodes.
            alpha: Exponential smoothing factor (memory retention).
        """
        self.initial_trust = initial_trust
        self.alpha = alpha
        self.node_trust: dict[str, float] = {}
        self.trust_history: dict[str, list[float]] = {}

    def get_trust(self, node_id: str) -> float:
        """Return the current scalar trust score T(i) for node_id."""
        if node_id not in self.node_trust:
            self.node_trust[node_id] = self.initial_trust
            self.trust_history[node_id] = [self.initial_trust]
        return self.node_trust[node_id]

    def get_risk(self, node_id: str) -> float:
        """Return risk associated with node_id (risk = 1.0 - trust)."""
        trust = self.get_trust(node_id)
        return round(1.0 - trust, 4)

    def record_execution_outcome(
        self,
        node_id: str,
        success: bool,
        actual_latency_ms: float | None = None,
        deadline_ms: float | None = None,
    ) -> float:
        """Update node trust following task completion or failure.

        Args:
            node_id: Identifier of the node that executed the task.
            success: Whether task completed successfully.
            actual_latency_ms: Measured task execution latency.
            deadline_ms: Task deadline.

        Returns:
            Updated trust score.
        """
        current = self.get_trust(node_id)

        if not success:
            observation = 0.0
        elif (
            deadline_ms is not None
            and actual_latency_ms is not None
            and actual_latency_ms > deadline_ms
        ):
            # Penalize deadline violation even if computation technically finished
            observation = 0.25
        else:
            observation = 1.0

        updated = self.alpha * current + (1.0 - self.alpha) * observation
        updated = min(max(round(updated, 4), 0.0), 1.0)

        self.node_trust[node_id] = updated
        self.trust_history[node_id].append(updated)
        return updated

    def update_from_report(self, report: ResourceReport) -> float:
        """Slightly adjust trust based on telemetry sanity (e.g. valid ranges)."""
        node_id = report.node_id
        res = report.resources
        current = self.get_trust(node_id)

        # Basic anomaly check: non-finite values, CPU or RAM out of [0, 100], negative latency/queue/bandwidth
        has_anomaly = (
            not math.isfinite(res.cpu_pct)
            or not math.isfinite(res.ram_pct)
            or not math.isfinite(res.bandwidth_mbps)
            or not math.isfinite(res.latency_ms)
            or res.cpu_pct > 100.0
            or res.cpu_pct < 0.0
            or res.ram_pct > 100.0
            or res.ram_pct < 0.0
            or res.latency_ms < 0.0
            or res.bandwidth_mbps < 0.0
            or res.queue_length < 0
        )

        if has_anomaly:
            # Penalize: anomalous telemetry must strictly reduce or never increase trust
            updated = min(current, round(current * 0.7, 4))
            self.node_trust[node_id] = updated
            self.trust_history[node_id].append(updated)
            return updated

        return current

    def to_reliability_estimates(
        self,
        node_ids: list[str],
        timestamp: str | None = None,
    ) -> list[ReliabilityEstimate]:
        """Convert single node-level trust scores into canonical ReliabilityEstimate objects.

        Assigns the node's single trust score T(i) uniformly across all resources
        with uncertainty U(i) = 1.0 - T(i). This enables seamless drop-in
        compatibility with the scheduler without altering interface contracts.
        """
        estimates: list[ReliabilityEstimate] = []
        for node_id in node_ids:
            trust = self.get_trust(node_id)
            uncertainty = round(1.0 - trust, 4)

            score = ResourceScore(
                reliability=trust,
                uncertainty=uncertainty,
            )
            est = ReliabilityEstimate(
                schema_version="1.0",
                node_id=node_id,
                timestamp=timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                resources={
                    "cpu": score,
                    "ram": score,
                    "bandwidth": score,
                    "latency": score,
                    "queue": score,
                },
                signals={
                    "node_level": {
                        "trust": trust,
                        "uncertainty": uncertainty,
                    }
                },
            )
            estimates.append(est)
        return estimates
