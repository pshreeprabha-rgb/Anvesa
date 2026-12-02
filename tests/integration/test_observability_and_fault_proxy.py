"""Integration tests for PR 1 observability, fault proxy events, ground-truth separation, and SSE."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.common.schemas import (
    ExecutionResult,
    ResourceMetrics,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.orchestrator.app import OrchestratorState, create_app
from src.orchestrator.node_agent import FaultConfig, set_faults
from src.orchestrator.node_agent import app as node_app


def test_node_inspect_exposes_ground_truth_separately_from_report() -> None:
    client = TestClient(node_app)
    set_faults(FaultConfig(stale=False, lie=True, overload=True, overload_delay_ms=50.0))
    claimed = client.get("/report").json()
    gt = client.get("/inspect").json()
    assert claimed["resources"]["cpu_pct"] == 8.0
    assert gt["real_cpu_pct"] >= 92.0
    assert "lie" in gt["active_faults"]
    assert "overload" in gt["active_faults"]
    set_faults(FaultConfig(stale=False, lie=False, overload=False))
def test_fault_proxy_and_execution_defect_events(tmp_path: Path) -> None:
    state = OrchestratorState(run_dir=tmp_path, policy="arrro")
    orch_app = create_app(state=state)
    client = TestClient(orch_app)
    # 1. Fault transitions emit fault_injected and fault_cleared
    ev_in = state.record_fault_transition("node-c", {"stale": False, "lie": True, "overload": True})
    assert [e["event"] for e in ev_in] == ["fault_injected", "fault_injected"]
    assert {e["fault_type"] for e in ev_in} == {"lie", "overload"}
    ev_out = state.record_fault_transition("node-c", {"stale": False, "lie": True, "overload": False})
    assert [e["event"] for e in ev_out] == ["fault_cleared"]
    assert ev_out[0]["fault_type"] == "overload"
    # 2. Schedule + execution logs duration_ms, defective_pred, anomaly_score, true_label, prediction_correct
    rep = ResourceReport(
        timestamp="2026-12-03T00:00:00Z",
        node_id="node-a",
        sequence=1,
        resources=ResourceMetrics(
            cpu_pct=10.0,
            ram_pct=20.0,
            bandwidth_mbps=150.0,
            latency_ms=12.0,
            queue_length=0,
            reported_at="2026-12-03T00:00:00Z",
        ),
    )
    state.ingest_report(rep)
    task = Task(
        task_id="part-001",
        task_type="image_inspection",
        arrival_time="2026-12-03T00:00:00Z",
        image_path="good/good_000.png",
        true_label="good",
        requirements=TaskRequirements(
            cpu_pct=20.0,
            ram_pct=20.0,
            min_bandwidth_mbps=20.0,
            max_latency_ms=120.0,
        ),
        weights=TaskWeights(cpu=0.3, ram=0.2, bandwidth=0.15, latency=0.35),
    )
    state.schedule_task(task)
    exec_res = ExecutionResult(
        task_id="part-001",
        node_id="node-a",
        started_at="2026-12-03T00:00:00Z",
        completed_at="2026-12-03T00:00:00Z",
        success=True,
        actual={
            "latency_ms": 28.0,
            "cpu_pct": 14.0,
            "ram_pct": 21.0,
            "sharpness": 312.5,
            "anomaly_score": 0.22,
            "defective_pred": 0.0,
        },
        predicted={"latency_ms": 20.0, "cpu_pct": 20.0, "ram_pct": 20.0},
    )
    state.ingest_result(exec_res)
    # 3. Verify GET /events returns structured records including ground truth & defect fields
    resp = client.get("/events")
    assert resp.status_code == 200
    events: list[dict[str, Any]] = resp.json()["events"]
    released = next(e for e in events if e["event"] == "part_released")
    assert released["duration_ms"] == 120
    assert released["image_path"] == "good/good_000.png"
    assert released["true_label"] == "good"
    finished = next(e for e in events if e["event"] == "execution_finished")
    assert finished["defective_pred"] is False
    assert finished["anomaly_score"] == 0.22
    assert finished["blur_score"] == 312.5
    assert finished["scratch_score"] == 0.22
    assert finished["true_label"] == "good"
    assert finished["prediction_correct"] is True
