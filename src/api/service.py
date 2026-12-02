"""FastAPI orchestrator service for ARRRO scheduler policies."""

from __future__ import annotations

import math
from collections import deque
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.common.schemas import (
    ExecutionResult,
    PlacementDecision,
    ReliabilityEstimate,
    ResourceReport,
    Task,
)
from src.scheduler.logging import format_placement_event
from src.scheduler.node_trust import NodeLevelTrustTracker
from src.scheduler.policies import PolicyScheduler, PolicyType
from src.scheduler.predictor import OnlineLatencyPredictor

app = FastAPI(
    title="ARRRO Scheduler Service",
    description="Exposes ARRRO and baseline offloading policies via HTTP contract endpoints.",
    version="1.0.0",
)

# Configurable maximum capacity for in-memory placement decision events
MAX_EVENT_HISTORY: int = 1000

# Valid policy names and aliases
VALID_POLICIES: set[str] = {p.value for p in PolicyType} | {
    "baseline",
    "node_trust",
    "online_predictor",
}

# Persistent orchestrator state with bounded event history
predictor = OnlineLatencyPredictor()
node_trust_tracker = NodeLevelTrustTracker()
policy_scheduler = PolicyScheduler(
    predictor=predictor,
    node_trust_tracker=node_trust_tracker,
)
event_history: deque[dict[str, Any]] = deque(maxlen=MAX_EVENT_HISTORY)


class ScheduleRequest(BaseModel):
    """Payload for scheduling requests across all policies."""

    task: Task
    reports: list[ResourceReport]
    estimates: list[ReliabilityEstimate] = Field(default_factory=list)
    policy: str = "arrro"
    risk_limit: float = 1.0
    lambda_value: float = 2.0
    performance_weights: dict[str, float] | None = None
    normalize_cost: bool = True
    decision_time: str | None = None


class FeedbackRequest(BaseModel):
    """Payload for reporting task execution feedback."""

    result: ExecutionResult
    report: ResourceReport | None = None
    task: Task | None = None
    deadline_ms: float | None = None


@app.get("/health")
def health() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "service": "arrro-scheduler"}


@app.get("/policies")
def list_policies() -> dict[str, list[dict[str, str]]]:
    """List all supported scheduler policies."""
    policies = [
        {"name": PolicyType.ARRRO.value, "description": "Full method with normalized cost and risk awareness"},
        {"name": PolicyType.GREEDY.value, "description": "Baseline trusting all reports equally"},
        {"name": PolicyType.NO_FEEDBACK.value, "description": "Reliability from signals only without feedback"},
        {"name": PolicyType.NO_RISK.value, "description": "Performance-only objective without risk penalty"},
        {"name": PolicyType.NODE_LEVEL_TRUST.value, "description": "Single trust score per node baseline"},
        {"name": PolicyType.ONLINE_ML.value, "description": "Online regression predictor replacing static cost"},
    ]
    return {"policies": policies}


@app.post("/schedule", response_model=PlacementDecision)
def schedule(req: ScheduleRequest) -> PlacementDecision:
    """Evaluate identical task offloading requests under any chosen policy."""
    pol_clean = req.policy.lower().strip()
    if "." in pol_clean:
        pol_clean = pol_clean.split(".")[-1]
    if pol_clean not in VALID_POLICIES:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported policy: '{req.policy}'. Valid policies: "
                f"{sorted(VALID_POLICIES)}"
            ),
        )

    try:
        decision = policy_scheduler.schedule(
            policy=req.policy,
            task=req.task,
            reports=req.reports,
            estimates=req.estimates if req.estimates else None,
            risk_limit=req.risk_limit,
            lambda_value=req.lambda_value,
            performance_weights=req.performance_weights,
            decision_time=req.decision_time,
            normalize_cost=req.normalize_cost,
        )
        # Record candidate breakdown event into bounded history
        event = format_placement_event(decision, task=req.task)
        event_history.append(event)
        return decision
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal scheduling error: {e}") from e


@app.post("/feedback")
def submit_feedback(req: FeedbackRequest) -> dict[str, Any]:
    """Update online regression predictor and node trust from execution outcomes."""
    res = req.result

    actual_lat: float | None = None
    if "latency_ms" in res.actual:
        val = res.actual["latency_ms"]
        if val is not None and math.isfinite(val) and val > 0:
            actual_lat = float(val)

    # 1. Update online regression predictor ONLY on valid measured latency
    prediction_error = None
    if actual_lat is not None and req.report and req.task:
        try:
            prediction_error = predictor.update(
                node_id=res.node_id,
                report=req.report,
                task=req.task,
                actual_latency_ms=actual_lat,
            )
        except (ValueError, KeyError, TypeError):
            prediction_error = None

    # 2. Update node-level trust even if measured latency is absent
    effective_deadline = (
        req.deadline_ms
        if req.deadline_ms is not None
        else (req.task.requirements.max_latency_ms if req.task is not None else None)
    )
    updated_trust = node_trust_tracker.record_execution_outcome(
        node_id=res.node_id,
        success=res.success,
        actual_latency_ms=actual_lat,
        deadline_ms=effective_deadline,
    )

    return {
        "status": "feedback_recorded",
        "node_id": res.node_id,
        "updated_node_trust": updated_trust,
        "prediction_error": prediction_error,
    }


@app.get("/events")
def get_events(limit: int = 100) -> dict[str, Any]:
    """Retrieve recorded placement decision events with bounded retrieval.

    Args:
        limit: Maximum number of recent events to return (default: 100, clamped to 1..1000).

    Returns:
        Dictionary containing bounded events list and retention metadata.
    """
    bounded_limit = max(1, min(limit, MAX_EVENT_HISTORY))
    events_list = list(event_history)
    selected = events_list[-bounded_limit:] if events_list else []
    return {
        "events": selected,
        "count": len(selected),
        "total_retained": len(events_list),
        "max_retention": MAX_EVENT_HISTORY,
    }
