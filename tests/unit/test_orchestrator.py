import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.common.schemas import (
    ResourceMetrics,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.orchestrator.app import OrchestratorState, create_app


def _sample_report(node_id: str, cpu_pct: float = 25.0, latency_ms: float = 12.0) -> dict:
    rep = ResourceReport(
        timestamp="2026-11-30T10:00:00Z",
        node_id=node_id,
        sequence=1,
        resources=ResourceMetrics(
            cpu_pct=cpu_pct,
            ram_pct=30.0,
            bandwidth_mbps=150.0,
            latency_ms=latency_ms,
            queue_length=0,
            reported_at="2026-11-30T10:00:00Z",
        ),
    )
    return rep.model_dump(mode="json")
def _sample_task(task_id: str = "photo-001") -> dict:
    task = Task(
        task_id=task_id,
        task_type="image_check",
        arrival_time="2026-11-30T10:00:01Z",
        requirements=TaskRequirements(
            cpu_pct=20.0,
            ram_pct=15.0,
            min_bandwidth_mbps=10.0,
            max_latency_ms=500.0,
        ),
        weights=TaskWeights(cpu=0.4, ram=0.2, bandwidth=0.1, latency=0.3),
    )
    return task.model_dump(mode="json")
def test_orchestrator_contract_endpoints_and_event_log(tmp_path: Path) -> None:
    state = OrchestratorState(run_dir=tmp_path / "orch_run", policy="arrro")
    client = TestClient(create_app(state))
    r_a = client.post("/reports", json=_sample_report("node-a", cpu_pct=15.0, latency_ms=10.0))
    r_b = client.post("/reports", json=_sample_report("node-b", cpu_pct=70.0, latency_ms=45.0))
    assert r_a.status_code == 200
    assert r_b.status_code == 200
    assert "cpu" in r_a.json()["resources"]
    sched = client.post(
        "/schedule",
        json={"task": _sample_task("photo-001"), "lambda_param": 2.0},
    )
    assert sched.status_code == 200
    decision = sched.json()
    assert decision["selected_node"] == "node-a"
    res = client.post(
        "/results",
        json={
            "task_id": "photo-001",
            "node_id": "node-a",
            "started_at": "2026-11-30T10:00:01Z",
            "completed_at": "2026-11-30T10:00:02Z",
            "success": True,
            "actual": {"latency_ms": 14.0, "cpu_pct": 22.0, "ram_pct": 33.0},
            "predicted": {"latency_ms": 12.0, "cpu_pct": 23.0, "ram_pct": 34.5},
        },
    )
    assert res.status_code == 200
    assert res.json()["status"] == "recorded"
    state.logger.close()
    events_path = tmp_path / "orch_run" / "events.jsonl"
    logged = [json.loads(line)["event"] for line in events_path.read_text().splitlines()]
    assert "run_meta" in logged
    assert "report_received" in logged
    assert "placement_decided" in logged
    assert "execution_finished" in logged
    assert "feedback_applied" in logged