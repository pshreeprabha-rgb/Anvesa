"""Real FastAPI edge node agent with psutil telemetry, Pillow/NumPy inspection, and fault switches."""
from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import psutil
from fastapi import FastAPI
from PIL import Image
from pydantic import BaseModel

from src.common.schemas import (
    ExecutionResult,
    ResourceMetrics,
    ResourceReport,
    Task,
)

app = FastAPI(title="ARRRO Edge Node Agent", version="1.0.0")
NODE_ID = os.getenv("NODE_ID", "node-1")
DATA_DIR = Path(os.getenv("DATA_DIR", "data/photos"))
WORK_ITERATIONS = int(os.getenv("WORK_ITERATIONS", "12"))
BASE_BW_MBPS = float(os.getenv("BASE_BW_MBPS", "150.0"))
BASE_NET_LATENCY_MS = float(os.getenv("BASE_NET_LATENCY_MS", "8.0"))
class FaultConfig(BaseModel):
    """Runtime fault-injection switches for an edge node."""
    stale: bool = os.getenv("FAULT_STALE", "false").lower() == "true"
    stale_age_s: float = float(os.getenv("FAULT_STALE_AGE_S", "45.0"))
    lie: bool = os.getenv("FAULT_LIE", "false").lower() == "true"
    overload: bool = os.getenv("FAULT_OVERLOAD", "false").lower() == "true"
    overload_delay_ms: float = float(os.getenv("FAULT_OVERLOAD_DELAY_MS", "180.0"))
_faults = FaultConfig()
_seq = 0
_active_tasks = 0
# Prime psutil CPU counter once at import time
psutil.cpu_percent(interval=None)
def _now_utc() -> datetime:
    return datetime.now(timezone.utc)
def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")
def inspect_image(image_path: str | None, iterations: int = WORK_ITERATIONS) -> dict[str, float]:
    """Run Pillow + NumPy blur and scratch/defect feature extraction."""
    img_array: np.ndarray | None = None
    if image_path:
        candidate = Path(image_path)
        if not candidate.is_absolute():
            candidate = DATA_DIR / image_path
        if candidate.exists():
            with Image.open(candidate) as im:
                gray = im.convert("L").resize((256, 256))
                img_array = np.asarray(gray, dtype=np.float32)
    if img_array is None:
        # Deterministic synthetic fallback when local MVTec PNGs are not mounted
        seed = sum(ord(ch) for ch in (image_path or "default")) % 10_000
        rng = np.random.default_rng(seed)
        img_array = rng.normal(loc=128.0, scale=28.0, size=(256, 256)).astype(np.float32)
    sharpness = 0.0
    anomaly_score = 0.0
    for _ in range(max(1, iterations)):
        gx = np.diff(img_array, axis=1)
        gy = np.diff(img_array, axis=0)
        sharpness = float(np.var(gx) + np.var(gy))
        mean_val = float(np.mean(img_array))
        std_val = float(np.std(img_array)) + 1e-6
        z_max = float(np.max(np.abs(img_array - mean_val)) / std_val)
        anomaly_score = round(min(1.0, z_max / 6.0), 4)
    return {
        "sharpness": round(sharpness, 2),
        "anomaly_score": anomaly_score,
        "defective_pred": 1.0 if anomaly_score > 0.65 else 0.0,
    }
@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "node_id": NODE_ID,
        "faults": _faults.model_dump(),
    }
@app.get("/faults", response_model=FaultConfig)
def get_faults() -> FaultConfig:
    return _faults
@app.post("/faults", response_model=FaultConfig)
def set_faults(cfg: FaultConfig) -> FaultConfig:
    global _faults
    _faults = cfg
    return _faults
@app.get("/report", response_model=ResourceReport)
def get_report() -> ResourceReport:
    global _seq
    _seq += 1
    now = _now_utc()
    real_cpu = float(psutil.cpu_percent(interval=None))
    real_ram = float(psutil.virtual_memory().percent)
    if _faults.overload:
        real_cpu = max(real_cpu, 92.0)
        real_ram = max(real_ram, 88.0)
    if _faults.lie:
        # Deceptive node advertises near-idle capacity and ultra-low latency
        reported_cpu = 8.0
        reported_ram = 15.0
        reported_bw = BASE_BW_MBPS * 1.5
        reported_lat = 4.0
        reported_queue = 0
    else:
        reported_cpu = round(min(100.0, real_cpu), 2)
        reported_ram = round(min(100.0, real_ram), 2)
        reported_bw = round(max(10.0, BASE_BW_MBPS * (1.0 - reported_cpu / 150.0)), 2)
        reported_lat = round(BASE_NET_LATENCY_MS + reported_cpu * 0.25, 2)
        reported_queue = _active_tasks
    report_dt = now - timedelta(seconds=_faults.stale_age_s) if _faults.stale else now
    ts_str = _iso(report_dt)
    return ResourceReport(
        timestamp=ts_str,
        node_id=NODE_ID,
        sequence=_seq,
        resources=ResourceMetrics(
            cpu_pct=reported_cpu,
            ram_pct=reported_ram,
            bandwidth_mbps=reported_bw,
            latency_ms=reported_lat,
            queue_length=reported_queue,
            reported_at=ts_str,
        ),
    )
@app.post("/run-task", response_model=ExecutionResult)
def run_task(task: Task) -> ExecutionResult:
    global _active_tasks
    _active_tasks += 1
    started_dt = _now_utc()
    t0 = time.perf_counter()
    try:
        iters = WORK_ITERATIONS * (3 if _faults.overload else 1)
        features = inspect_image(task.image_path, iterations=iters)
        if _faults.overload and _faults.overload_delay_ms > 0:
            time.sleep(_faults.overload_delay_ms / 1000.0)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0 + BASE_NET_LATENCY_MS, 2)
        cpu_after = float(psutil.cpu_percent(interval=None))
        ram_after = float(psutil.virtual_memory().percent)
        if _faults.overload:
            cpu_after = max(cpu_after, 94.0)
            ram_after = max(ram_after, 89.0)
        predicted_lat = round(BASE_NET_LATENCY_MS + task.requirements.cpu_pct * 0.35, 2)
        deadline_ms = task.requirements.max_latency_ms
        timed_out = elapsed_ms > deadline_ms
        return ExecutionResult(
            task_id=task.task_id,
            node_id=NODE_ID,
            started_at=_iso(started_dt),
            completed_at=_iso(_now_utc()),
            success=not timed_out,
            failure_reason="deadline_exceeded" if timed_out else None,
            actual={
                "latency_ms": elapsed_ms,
                "cpu_pct": round(cpu_after, 2),
                "ram_pct": round(ram_after, 2),
                **features,
            },
            predicted={
                "latency_ms": predicted_lat,
                "cpu_pct": round(min(100.0, task.requirements.cpu_pct), 2),
                "ram_pct": round(min(100.0, task.requirements.ram_pct), 2),
            },
        )
    finally:
        _active_tasks = max(0, _active_tasks - 1)
