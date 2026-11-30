"""Unit tests for placement decision event logging and candidate breakdown."""

from __future__ import annotations

import json
from pathlib import Path

from src.common.schemas import (
    PlacementDecision,
    RankedCandidate,
)
from src.scheduler.logging import format_placement_event, log_placement_decision


def make_decision() -> PlacementDecision:
    return PlacementDecision(
        task_id="photo_042",
        selected_node="node-a",
        decision_timestamp="2026-11-30T10:05:00Z",
        performance_cost=0.25,
        decision_risk=0.10,
        **{"lambda": 2.0},
        objective=0.45,
        ranked_candidates=[
            RankedCandidate(
                node_id="node-a",
                objective=0.45,
                expected_latency_ms=22.4,
                performance_cost=0.25,
                decision_risk=0.10,
            ),
            RankedCandidate(
                node_id="node-b",
                objective=0.55,
                expected_latency_ms=30.0,
                performance_cost=0.35,
                decision_risk=0.10,
            ),
        ],
        reason_codes=["RISK_LIMIT_MET"],
    )


def test_format_placement_event_fields():
    """Verify event payload matches agreed testbed schema (Page 14 of Testbed Plan).

    Required fields: photo id, chosen node, each candidate's expected time, risk and objective, lambda
    """
    decision = make_decision()
    event = format_placement_event(decision, photo_id="photo_042")

    assert event["event"] == "placement_decided"
    assert event["photo_id"] == "photo_042"
    assert event["chosen_node"] == "node-a"
    assert event["lambda"] == 2.0
    assert len(event["candidates"]) == 2

    # Check per-candidate breakdown fields
    cand_a = event["candidates"][0]
    assert cand_a["node_id"] == "node-a"
    assert cand_a["expected_time"] == 22.4
    assert cand_a["cost"] == 0.25
    assert cand_a["risk"] == 0.10
    assert cand_a["objective"] == 0.45


def test_log_placement_decision_file(tmp_path: Path):
    """Verify appending event to events.jsonl produces valid parseable JSON Lines."""
    log_file = tmp_path / "results" / "run_01" / "events.jsonl"
    decision = make_decision()

    event = log_placement_decision(decision, log_file)
    assert event.get('chosen_node') == 'node-a'
    assert log_file.exists()

    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    assert len(lines) == 1
    loaded = json.loads(lines[0])
    assert loaded["chosen_node"] == "node-a"
    assert loaded["event"] == "placement_decided"
