"""FastAPI orchestrator service for ARRRO scheduler policies."""

from __future__ import annotations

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

# Persistent orchestrator state
predictor = OnlineLatencyPredictor()
node_trust_tracker = NodeLevelTrustTracker()
policy_scheduler = PolicyScheduler(
    predictor=predictor,
    node_trust_tracker=node_trust_tracker,
)
event_history: list[dict[str, Any]] = []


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
        # Record candidate breakdown event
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
    actual_lat = res.actual.get("latency_ms", 20.0)

    # 1. Update online regression predictor if report & task provided
    prediction_error = None
    if req.report and req.task:
        try:
            prediction_error = predictor.update(
                node_id=res.node_id,
                report=req.report,
                task=req.task,
                actual_latency_ms=actual_lat,
            )
        except (ValueError, KeyError, TypeError):
            prediction_error = None

    # 2. Update node-level trust
    updated_trust = node_trust_tracker.record_execution_outcome(
        node_id=res.node_id,
        success=res.success,
        actual_latency_ms=actual_lat,
    )

    return {
        "status": "feedback_recorded",
        "node_id": res.node_id,
        "updated_node_trust": updated_trust,
        "prediction_error": prediction_error,
    }


@app.get("/events")
def get_events() -> dict[str, list[dict[str, Any]]]:
    """Retrieve recorded placement decision events."""
    return {"events": event_history}
