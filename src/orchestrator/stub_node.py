"""Lightweight stub edge node agent for Docker Compose integration testing."""
from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import FastAPI

from src.common.schemas import (
    ExecutionResult,
    ResourceMetrics,
    ResourceReport,
    Task,
)

app = FastAPI(title="ARRRO Stub Edge Node", version="0.1.0")
NODE_ID = os.getenv("NODE_ID", "node-stub")
BASE_CPU = float(os.getenv("BASE_CPU_PCT", "20.0"))
BASE_RAM = float(os.getenv("BASE_RAM_PCT", "30.0"))
BASE_BW = float(os.getenv("BASE_BW_MBPS", "150.0"))
BASE_LATENCY = float(os.getenv("BASE_LATENCY_MS", "12.0"))
_seq = 0
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "node_id": NODE_ID}
@app.get("/report", response_model=ResourceReport)
def get_report() -> ResourceReport:
    global _seq
    _seq += 1
    ts = _now_iso()
    return ResourceReport(
        timestamp=ts,
        node_id=NODE_ID,
        sequence=_seq,
        resources=ResourceMetrics(
            cpu_pct=BASE_CPU,
            ram_pct=BASE_RAM,
            bandwidth_mbps=BASE_BW,
            latency_ms=BASE_LATENCY,
            queue_length=0,
            reported_at=ts,
        ),
    )
@app.post("/run-task", response_model=ExecutionResult)
def run_task(task: Task) -> ExecutionResult:
    started = _now_iso()
    completed = _now_iso()
    predicted_lat = BASE_LATENCY + task.requirements.cpu_pct * 0.5
    actual_lat = round(predicted_lat * 1.05, 2)
    return ExecutionResult(
        task_id=task.task_id,
        node_id=NODE_ID,
        started_at=started,
        completed_at=completed,
        success=True,
        actual={
            "latency_ms": actual_lat,
            "cpu_pct": round(BASE_CPU + task.requirements.cpu_pct * 0.4, 2),
            "ram_pct": round(BASE_RAM + task.requirements.ram_pct * 0.3, 2),
        },
        predicted={
            "latency_ms": round(predicted_lat, 2),
            "cpu_pct": round(BASE_CPU + task.requirements.cpu_pct * 0.4, 2),
            "ram_pct": round(BASE_RAM + task.requirements.ram_pct * 0.3, 2),
        },
    )