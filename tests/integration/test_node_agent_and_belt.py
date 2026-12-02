"""Integration tests for the real FastAPI node agent and conveyor belt trace pipeline."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from scripts.run_belt import (
    build_trace_from_manifest,
    load_manifest,
    load_trace,
    save_trace,
)
from src.orchestrator.node_agent import FaultConfig, app, set_faults


def test_node_agent_report_and_fault_switches() -> None:
    client = TestClient(app)
    set_faults(FaultConfig(stale=False, lie=False, overload=False))
    resp = client.get("/report")
    assert resp.status_code == 200
    body = resp.json()
    assert 0.0 <= body["resources"]["cpu_pct"] <= 100.0
    assert 0.0 <= body["resources"]["ram_pct"] <= 100.0
    # Enable stale + lie faults and verify reported telemetry shifts
    set_faults(FaultConfig(stale=True, stale_age_s=60.0, lie=True, overload=False))
    faulty = client.get("/report").json()
    assert faulty["resources"]["cpu_pct"] == 8.0
    rep_dt = datetime.fromisoformat(faulty["timestamp"].replace("Z", "+00:00"))
    age_s = (datetime.now(timezone.utc) - rep_dt).total_seconds()
    assert age_s >= 55.0
    set_faults(FaultConfig(stale=False, lie=False, overload=False))
def test_node_agent_run_task_and_overload() -> None:
    client = TestClient(app)
    set_faults(FaultConfig(stale=False, lie=False, overload=False))
    task_payload = {
        "schema_version": "1.0",
        "task_id": "test-img-001",
        "task_type": "image_inspection",
        "arrival_time": "2026-12-02T12:00:00Z",
        "image_path": "good/good_000.png",
        "requirements": {
            "cpu_pct": 25.0,
            "ram_pct": 20.0,
            "min_bandwidth_mbps": 20.0,
            "max_latency_ms": 500.0,
        },
        "weights": {"cpu": 0.3, "ram": 0.2, "bandwidth": 0.15, "latency": 0.35},
    }
    res = client.post("/run-task", json=task_payload)
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert "sharpness" in data["actual"]
    assert "anomaly_score" in data["actual"]
    # Overload with a tight deadline should trigger deadline_exceeded
    set_faults(FaultConfig(overload=True, overload_delay_ms=80.0))
    tight_task = dict(
        task_payload,
        task_id="test-img-002",
        requirements={
            "cpu_pct": 25.0,
            "ram_pct": 20.0,
            "min_bandwidth_mbps": 20.0,
            "max_latency_ms": 20.0,
        },
    )
    res_fail = client.post("/run-task", json=tight_task)
    assert res_fail.status_code == 200
    assert res_fail.json()["success"] is False
    assert res_fail.json()["failure_reason"] == "deadline_exceeded"
    set_faults(FaultConfig(stale=False, lie=False, overload=False))
def test_belt_manifest_trace_record_and_replay(tmp_path: Path) -> None:
    manifest = Path("data/photos/manifest.csv")
    rows = load_manifest(manifest)
    assert len(rows) == 40
    trace = build_trace_from_manifest(rows, count=10, interval_s=0.0, seed=7)
    assert len(trace) == 10
    assert trace[0]["image_path"] == "good/good_000.png"
    trace_file = tmp_path / "belt_trace.jsonl"
    save_trace(trace, trace_file)
    reloaded = load_trace(trace_file)
    assert reloaded == trace
