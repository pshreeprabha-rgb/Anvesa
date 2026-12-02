"""Event logging helpers for ARRRO scheduler decisions.

Implements the agreed event log format from the testbed plan (events.jsonl),
specifically recording the per-candidate breakdown (expected execution time,
cost, decision risk, and objective) for every placement decision.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.common.schemas import PlacementDecision, Task


def format_placement_event(
    decision: PlacementDecision,
    task: Task | None = None,
    photo_id: str | None = None,
    run_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Format a placement decision into the agreed canonical event log structure.

    Matches testbed specification:
    Event: placement_decided
    Fields: photo id, chosen node, each candidate's expected time, risk and objective, lambda

    Args:
        decision: The calculated PlacementDecision instance.
        task: The task that was scheduled.
        photo_id: Optional photo/task identifier override.

    Returns:
        Structured event dictionary.
    """
    p_id = photo_id or (task.task_id if task else decision.task_id)

    candidates_breakdown: list[dict[str, Any]] = []
    for cand in decision.ranked_candidates:
        c_dict: dict[str, Any] = {
            "node_id": cand.node_id,
            "objective": round(cand.objective, 4),
        }
        if cand.expected_latency_ms is not None:
            c_dict["expected_time"] = round(cand.expected_latency_ms, 2)
        if cand.performance_cost is not None:
            c_dict["cost"] = round(cand.performance_cost, 4)
        if cand.decision_risk is not None:
            c_dict["risk"] = round(cand.decision_risk, 4)

        candidates_breakdown.append(c_dict)

    event_payload: dict[str, Any] = {
        "event": "placement_decided",
        "timestamp": decision.decision_timestamp,
        "photo_id": p_id,
        "task_id": decision.task_id,
        "chosen_node": decision.selected_node,
        "lambda": decision.lambda_param,
        "objective": round(decision.objective, 4),
        "performance_cost": round(decision.performance_cost, 4),
        "decision_risk": round(decision.decision_risk, 4),
        "reason_codes": decision.reason_codes,
        "candidates": candidates_breakdown,
    }
    if run_context:
        event_payload.update(run_context)
    return event_payload


def log_placement_decision(
    decision: PlacementDecision,
    log_file_path: str | Path,
    task: Task | None = None,
    photo_id: str | None = None,
    run_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Format and append a placement decision event to the run's events.jsonl.

    Args:
        decision: The PlacementDecision to log.
        log_file_path: Path to the target events.jsonl file.
        task: Optional Task object.
        photo_id: Optional photo identifier.
        run_context: Optional run identity metadata (policy, seed, level, scenario).

    Returns:
        The formatted event dictionary.
    """
    event = format_placement_event(
        decision, task=task, photo_id=photo_id, run_context=run_context
    )
    target = Path(log_file_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    with open(target, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")

    return event
