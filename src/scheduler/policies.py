"""Policy dispatch and execution module for comparative scheduler evaluation.

Supports all core ARRRO variants and baselines over identical request payloads:
- ARRRO: Full multi-resource reliability and risk-aware scheduling
- GREEDY: Baseline trusting all reports equally (zero risk penalty)
- NO_FEEDBACK: Instantaneous telemetry signals without outcome learning
- NO_RISK: Ablation removing the risk penalty term (lambda = 0)
- NODE_LEVEL_TRUST: Single scalar trust score per node (related work baseline)
- ONLINE_ML: Online regression predictor replacing hand-tuned cost weights
"""

from __future__ import annotations

from enum import Enum

from src.common.schemas import (
    PlacementDecision,
    ReliabilityEstimate,
    ResourceReport,
    ResourceScore,
    Task,
)
from src.scheduler.node_trust import NodeLevelTrustTracker
from src.scheduler.predictor import OnlineLatencyPredictor
from src.scheduler.scheduler import decide


class PolicyType(str, Enum):
    """Supported scheduler policy variants."""

    ARRRO = "arrro"
    GREEDY = "greedy"
    NO_FEEDBACK = "no_feedback"
    NO_RISK = "no_risk"
    NODE_LEVEL_TRUST = "node_level_trust"
    ONLINE_ML = "online_ml"


def get_constant_reliability_estimates(
    node_ids: list[str],
    timestamp: str = "2026-11-30T10:00:00Z",
) -> list[ReliabilityEstimate]:
    """Generate default neutral estimates where all nodes are trusted equally (Greedy baseline)."""
    estimates = []
    perfect_score = ResourceScore(reliability=1.0, uncertainty=0.0)
    for node_id in node_ids:
        estimates.append(
            ReliabilityEstimate(
                schema_version="1.0",
                node_id=node_id,
                timestamp=timestamp,
                resources={
                    "cpu": perfect_score,
                    "ram": perfect_score,
                    "bandwidth": perfect_score,
                    "latency": perfect_score,
                    "queue": perfect_score,
                },
            )
        )
    return estimates


class PolicyScheduler:
    """Dispatches identical task scheduling requests across different ARRRO policies."""

    def __init__(
        self,
        predictor: OnlineLatencyPredictor | None = None,
        node_trust_tracker: NodeLevelTrustTracker | None = None,
    ) -> None:
        self.predictor = predictor or OnlineLatencyPredictor()
        self.node_trust_tracker = node_trust_tracker or NodeLevelTrustTracker()

    def schedule(
        self,
        policy: PolicyType | str,
        task: Task,
        reports: list[ResourceReport],
        estimates: list[ReliabilityEstimate] | None = None,
        risk_limit: float = 1.0,
        lambda_value: float = 2.0,
        performance_weights: dict[str, float] | None = None,
        decision_time: str | None = None,
        normalize_cost: bool = True,
    ) -> PlacementDecision:
        """Execute task placement under the specified policy variant.

        All policies receive identical inputs and return a valid PlacementDecision.

        Args:
            policy: Policy variant to apply.
            task: Task with requirements and weights.
            reports: Telemetry reports from edge nodes.
            estimates: Reliability estimates (used for ARRRO, NO_FEEDBACK, etc.).
            risk_limit: Maximum allowed risk threshold.
            lambda_value: Risk-weight trade-off parameter.
            performance_weights: Performance cost weights.
            decision_time: Timestamp string.
            normalize_cost: Whether to scale cost to [0, 1].

        Returns:
            PlacementDecision instance conforming to the shared contract.
        """
        if hasattr(policy, "value"):
            pol_str = str(policy.value).lower().strip()
        else:
            pol_str = str(policy).lower().strip()
        if "." in pol_str:
            pol_str = pol_str.split(".")[-1]
        node_ids = [r.node_id for r in reports]

        # 1. Greedy Policy: Trusts every report equally (constant reliability, risk = 0)
        if pol_str in (PolicyType.GREEDY.value, "baseline"):
            greedy_estimates = get_constant_reliability_estimates(node_ids)
            return decide(
                task=task,
                reports=reports,
                estimates=greedy_estimates,
                risk_limit=1.0,
                lambda_value=0.0,
                performance_weights=performance_weights,
                decision_time=decision_time,
                normalize_cost=normalize_cost,
            )

        # 2. No-Risk Policy: Ablation removing the risk penalty (lambda = 0.0)
        if pol_str == PolicyType.NO_RISK.value:
            active_estimates = estimates or get_constant_reliability_estimates(node_ids)
            return decide(
                task=task,
                reports=reports,
                estimates=active_estimates,
                risk_limit=risk_limit,
                lambda_value=0.0,
                performance_weights=performance_weights,
                decision_time=decision_time,
                normalize_cost=normalize_cost,
            )

        # 3. Node-Level Trust Baseline: One trust score per node
        if pol_str in (PolicyType.NODE_LEVEL_TRUST.value, "node_trust"):
            node_estimates = self.node_trust_tracker.to_reliability_estimates(
                node_ids=node_ids,
                timestamp=decision_time or task.arrival_time,
            )
            return decide(
                task=task,
                reports=reports,
                estimates=node_estimates,
                risk_limit=risk_limit,
                lambda_value=lambda_value,
                performance_weights=performance_weights,
                decision_time=decision_time,
                normalize_cost=normalize_cost,
            )

        # 4. Online ML Feedback: Uses online regression predictor for latency/cost estimation
        if pol_str in (PolicyType.ONLINE_ML.value, "online_predictor"):
            active_estimates = estimates or get_constant_reliability_estimates(node_ids)
            return decide(
                task=task,
                reports=reports,
                estimates=active_estimates,
                risk_limit=risk_limit,
                lambda_value=lambda_value,
                performance_weights=performance_weights,
                decision_time=decision_time,
                normalize_cost=normalize_cost,
                predictor=self.predictor,
            )

        # 5. No-Feedback Policy: Uses instantaneous telemetry signals without error learning
        if pol_str == PolicyType.NO_FEEDBACK.value:
            active_estimates = estimates or get_constant_reliability_estimates(node_ids)
            return decide(
                task=task,
                reports=reports,
                estimates=active_estimates,
                risk_limit=risk_limit,
                lambda_value=lambda_value,
                performance_weights=performance_weights,
                decision_time=decision_time,
                normalize_cost=normalize_cost,
            )

        # 6. Default / Full ARRRO Method: Multi-resource reliability + normalized cost + lambda * risk
        if pol_str in (PolicyType.ARRRO.value, "arrro"):
            active_estimates = estimates or get_constant_reliability_estimates(node_ids)
            return decide(
                task=task,
                reports=reports,
                estimates=active_estimates,
                risk_limit=risk_limit,
                lambda_value=lambda_value,
                performance_weights=performance_weights,
                decision_time=decision_time,
                normalize_cost=normalize_cost,
            )

        supported = [p.value for p in PolicyType] + [
            "baseline",
            "node_trust",
            "online_predictor",
        ]
        raise ValueError(
            f"Unsupported policy: '{policy}'. Supported policies: {supported}"
        )


# Global convenience scheduler instance
_default_policy_scheduler = PolicyScheduler()


def schedule_with_policy(
    policy: PolicyType | str,
    task: Task,
    reports: list[ResourceReport],
    estimates: list[ReliabilityEstimate] | None = None,
    risk_limit: float = 1.0,
    lambda_value: float = 2.0,
    performance_weights: dict[str, float] | None = None,
    decision_time: str | None = None,
    normalize_cost: bool = True,
    predictor: OnlineLatencyPredictor | None = None,
    node_trust_tracker: NodeLevelTrustTracker | None = None,
) -> PlacementDecision:
    """Schedule a task under the specified policy variant.

    Guarantees that every policy receives identical inputs and returns a valid
    PlacementDecision satisfying boundary contracts.
    """
    scheduler = (
        PolicyScheduler(predictor=predictor, node_trust_tracker=node_trust_tracker)
        if (predictor or node_trust_tracker)
        else _default_policy_scheduler
    )
    return scheduler.schedule(
        policy=policy,
        task=task,
        reports=reports,
        estimates=estimates,
        risk_limit=risk_limit,
        lambda_value=lambda_value,
        performance_weights=performance_weights,
        decision_time=decision_time,
        normalize_cost=normalize_cost,
    )
