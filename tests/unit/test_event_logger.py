import json
from pathlib import Path

from src.common.event_logger import EventLogger, ms_to_tracker_iso
from src.common.schemas import (
    ExecutionResult,
    PlacementDecision,
    RankedCandidate,
    ReliabilityEstimate,
    ResourceMetrics,
    ResourceReliability,
    ResourceReport,
)


def test_ms_to_tracker_iso_rounds_to_whole_seconds() -> None:
    iso_str = ms_to_tracker_iso(1_700_000_000_600)
    assert iso_str == "2023-11-14T22:13:21+00:00"
def test_event_logger_writes_contract_events(tmp_path: Path) -> None:
    run_dir = tmp_path / "run_001"
    report = ResourceReport(
        timestamp="2026-11-01T10:00:00Z",
        node_id="node-a",
        sequence=1,
        resources=ResourceMetrics(
            cpu_pct=42.5,
            ram_pct=55.0,
            bandwidth_mbps=120.0,
            latency_ms=8.5,
            queue_length=1,
            reported_at="2026-11-01T10:00:00Z",
        ),
    )
    estimate = ReliabilityEstimate(
        node_id="node-a",
        timestamp="2026-11-01T10:00:00Z",
        resources={
            "cpu": ResourceReliability(reliability=0.95, uncertainty=0.05),
            "latency": ResourceReliability(reliability=0.90, uncertainty=0.10),
        },
    )
    decision = PlacementDecision(
        task_id="img_001",
        selected_node="node-a",
        decision_timestamp="2026-11-01T10:00:00Z",
        performance_cost=150.0,
        decision_risk=0.05,
        lambda_param=2.0,
        objective=150.1,
        ranked_candidates=[RankedCandidate(node_id="node-a", objective=150.1)],
    )
    exec_result = ExecutionResult(
        task_id="img_001",
        node_id="node-a",
        started_at="2026-11-01T10:00:01Z",
        completed_at="2026-11-01T10:00:02Z",
        success=True,
        actual={"latency_ms": 152.0},
        predicted={"latency_ms": 150.0},
    )
    with EventLogger(run_dir) as logger:
        logger.log_run_meta(
            policy="arrro",
            seed=42,
            config={"node_count": 4},
            git_sha="abc1234",
            ts_ms=1000,
        )
        logger.log_part_released(
            photo_id="img_001",
            thumbnail_ref="thumbs/img_001.jpg",
            deadline_ms=3000,
            ts_ms=1010,
        )
        logger.log_report_received(report, report_age_s=0.1, ts_ms=1020)
        logger.log_reliability_updated(estimate, ts_ms=1030)
        logger.log_placement_decided(
            decision,
            candidate_breakdown=[
                {
                    "node_id": "node-a",
                    "expected_time_ms": 150.0,
                    "risk": 0.05,
                    "objective": 150.1,
                }
            ],
            ts_ms=1040,
        )
        logger.log_execution_finished(
            exec_result,
            start_ms=1050,
            finish_ms=1202,
            verdict="pass",
            blur_score=115.2,
            scratch_score=0.01,
            ts_ms=1205,
        )
        logger.log_feedback_applied(
            photo_id="img_001",
            node_id="node-a",
            predicted_time_ms=150.0,
            actual_time_ms=152.0,
            updated_trust={"cpu": 0.94, "latency": 0.89},
            ts_ms=1210,
        )
        logger.log_fault_injected(node_id="node-c", fault_type="lie", ts_ms=1300)
        logger.log_fault_cleared(node_id="node-c", fault_type="lie", ts_ms=2000)
    lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10  # 2 reliability_updated lines (cpu + latency) + 8 others
    events = [json.loads(line) for line in lines]
    assert events[0]["git_sha"] == "abc1234"
    assert events[2]["cpu_pct"] == 42.5
    assert events[3]["resource"] == "cpu"
    assert events[5]["lambda"] == 2.0
    assert events[7]["error_ms"] == 2.0
