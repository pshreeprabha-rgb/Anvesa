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
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel

from src.common.schemas import (
    ExecutionResult,
    ResourceMetrics,
    ResourceReport,
    Task,
)

app = FastAPI(title="ARRRO Edge Node Agent", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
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
class GroundTruthReport(BaseModel):
    """Inspector-only ground-truth resource telemetry (never passed to scheduler)."""
    node_id: str
    timestamp: str
    real_cpu_pct: float
    real_ram_pct: float
    real_bandwidth_mbps: float
    real_latency_ms: float
    queue_length: int
    active_faults: list[str]
_faults = FaultConfig()
_seq = 0
_active_tasks = 0
psutil.cpu_percent(interval=None)
def _now_utc() -> datetime:
    return datetime.now(timezone.utc)
def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")
def _measure_real_resources() -> tuple[float, float, float, float]:
    """Compute actual node CPU, RAM, bandwidth, and latency."""
    real_cpu = float(psutil.cpu_percent(interval=None))
    real_ram = float(psutil.virtual_memory().percent)
    if _faults.overload:
        real_cpu = max(real_cpu, 92.0)
        real_ram = max(real_ram, 88.0)
    real_cpu = round(min(100.0, real_cpu), 2)
    real_ram = round(min(100.0, real_ram), 2)
    real_bw = round(max(10.0, BASE_BW_MBPS * (1.0 - real_cpu / 150.0)), 2)
    extra_delay = _faults.overload_delay_ms if _faults.overload else 0.0
    real_lat = round(BASE_NET_LATENCY_MS + real_cpu * 0.25 + extra_delay, 2)
    return real_cpu, real_ram, real_bw, real_lat
def _load_calibration() -> dict[str, float]:
    cal_file = DATA_DIR / "calibration.json"
    cal: dict[str, float] = {}
    if cal_file.exists():
        try:
            import json
            data = json.loads(cal_file.read_text(encoding="utf-8"))
            for k in ("threshold", "ref_center_std", "ref_edge_energy", "ref_hf_ratio"):
                if k in data:
                    cal[k] = float(data[k])
        except (OSError, ValueError, TypeError):
            pass
    env_val = os.getenv("DEFECT_THRESHOLD")
    if env_val is not None:
        try:
            cal["threshold"] = float(env_val)
        except ValueError:
            pass
    return cal
def extract_image_features(img_array: np.ndarray) -> dict[str, float]:
    """Extract sharpness and normalized defect-sensitive features from a 256x256 grayscale image."""
    gx = np.diff(img_array, axis=1)
    gy = np.diff(img_array, axis=0)
    sharpness = float(np.var(gx) + np.var(gy))
    # Focus on central bottle inspection ROI (192x192) to ignore outer border framing
    roi = img_array[32:224, 32:224]
    rgx = np.diff(roi, axis=1)
    rgy = np.diff(roi, axis=0)
    grad_mag = np.hypot(rgx[:-1, :], rgy[:, :-1])
    center_std = float(np.std(roi))
    edge_energy = float(np.mean(grad_mag))
    # Laplacian high-frequency energy sensitive to cracks, chips, and contamination spots
    lap = (
        roi[:-2, 1:-1]
        + roi[2:, 1:-1]
        + roi[1:-1, :-2]
        + roi[1:-1, 2:]
        - 4.0 * roi[1:-1, 1:-1]
    )
    hf_ratio = float(np.mean(np.abs(lap))) / (center_std + 1.0)
    return {
        "sharpness": sharpness,
        "center_std": center_std,
        "edge_energy": edge_energy,
        "hf_ratio": hf_ratio,
    }
def inspect_image(image_path: str | None, iterations: int = WORK_ITERATIONS) -> dict[str, float]:
    """Run Pillow + NumPy blur and calibrated scratch/defect feature extraction."""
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
        seed = sum(ord(ch) for ch in (image_path or "default")) % 10_000
        rng = np.random.default_rng(seed)
        img_array = rng.normal(loc=128.0, scale=28.0, size=(256, 256)).astype(np.float32)
    cal = _load_calibration()
    feats: dict[str, float] = {"sharpness": 0.0, "center_std": 0.0, "edge_energy": 0.0, "hf_ratio": 0.0}
    for _ in range(max(1, iterations)):
        feats = extract_image_features(img_array)
    if "ref_hf_ratio" in cal and "ref_edge_energy" in cal and "ref_center_std" in cal:
        d_hf = abs(feats["hf_ratio"] - cal["ref_hf_ratio"]) / max(0.05, cal["ref_hf_ratio"])
        d_edge = abs(feats["edge_energy"] - cal["ref_edge_energy"]) / max(1.0, cal["ref_edge_energy"])
        d_std = abs(feats["center_std"] - cal["ref_center_std"]) / max(2.0, cal["ref_center_std"])
        raw_score = 0.50 * d_hf + 0.30 * d_edge + 0.20 * d_std
    else:
        # Fallback for uncalibrated synthetic images: high-frequency spike ratio
        raw_score = abs(feats["hf_ratio"] - 3.57) * 0.4 + max(0.0, (feats["center_std"] - 12.0) / 25.0)
    anomaly_score = round(min(1.0, max(0.0, raw_score)), 4)
    threshold = cal.get("threshold", 0.35)
    return {
        "sharpness": round(feats["sharpness"], 2),
        "anomaly_score": anomaly_score,
        "defective_pred": 1.0 if anomaly_score >= threshold else 0.0,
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
@app.get("/inspect", response_model=GroundTruthReport)
def inspect_node() -> GroundTruthReport:
    """Return actual ground-truth resource metrics for the inspector/UI."""
    real_cpu, real_ram, real_bw, real_lat = _measure_real_resources()
    active = [
        name
        for name, enabled in (
            ("stale", _faults.stale),
            ("lie", _faults.lie),
            ("overload", _faults.overload),
        )
        if enabled
    ]
    return GroundTruthReport(
        node_id=NODE_ID,
        timestamp=_iso(_now_utc()),
        real_cpu_pct=real_cpu,
        real_ram_pct=real_ram,
        real_bandwidth_mbps=real_bw,
        real_latency_ms=real_lat,
        queue_length=_active_tasks,
        active_faults=active,
    )
@app.get("/report", response_model=ResourceReport)
def get_report() -> ResourceReport:
    """Return claimed node resource report consumed by the scheduler."""
    global _seq
    _seq += 1
    now = _now_utc()
    real_cpu, real_ram, real_bw, real_lat = _measure_real_resources()
    if _faults.lie:
        reported_cpu = 8.0
        reported_ram = 15.0
        reported_bw = BASE_BW_MBPS * 1.5
        reported_lat = 4.0
        reported_queue = 0
    else:
        reported_cpu = real_cpu
        reported_ram = real_ram
        reported_bw = real_bw
        reported_lat = real_lat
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
