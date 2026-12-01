"""Normalized [0, 1] telemetry anomaly signals for ARRRO (percent-used convention)."""

from __future__ import annotations

import math
from collections.abc import Sequence

EPS = 1e-6


def clamp01(value: float) -> float:
    """Clamp value into [0.0, 1.0], treating NaN/Inf as maximum anomaly (1.0)."""
    if math.isnan(value) or math.isinf(value):
        return 1.0
    return max(0.0, min(1.0, float(value)))


def calculate_staleness(
    current_time: float | None,
    reported_at: float | None,
    max_staleness_s: float = 4.0,
) -> float:
    """Compute normalized staleness in [0, 1] from whole-second report age."""
    if current_time is None or reported_at is None or max_staleness_s <= 0.0:
        return 0.0
    age = max(0.0, float(current_time) - float(reported_at))
    return clamp01(age / max_staleness_s)


def calculate_temporal_instability(history: Sequence[float]) -> float:
    """Compute normalized coefficient of variation over a rolling metric window."""
    clean = [float(v) for v in history if v is not None and not math.isnan(float(v))]
    if len(clean) < 2:
        return 0.0
    mean_val = sum(clean) / len(clean)
    variance = sum((x - mean_val) ** 2 for x in clean) / len(clean)
    std_val = math.sqrt(max(0.0, variance))
    cv = std_val / (abs(mean_val) + EPS)
    return clamp01(cv * 2.0)


def calculate_cross_resource_inconsistency(resources: dict[str, float]) -> float:
    """Detect physical contradictions assuming cpu_pct and ram_pct are PERCENT USED."""
    if not resources:
        return 0.0

    cpu_used = float(resources.get("cpu_pct", resources.get("cpu", 50.0)))
    ram_used = float(resources.get("ram_pct", resources.get("ram", 50.0)))
    bw = float(resources.get("bandwidth_mbps", resources.get("bandwidth", 100.0)))
    lat = float(resources.get("latency_ms", resources.get("latency", 10.0)))
    q_len = float(resources.get("queue_length", 0.0))

    penalties: list[float] = []

    # Rule 1: Saturated CPU (>85% used) or heavy queue (>8) paired with impossibly low latency (<2 ms)
    if (cpu_used > 85.0 or q_len > 8.0) and lat < 2.0:
        cpu_pen = (cpu_used - 85.0) / 15.0 if cpu_used > 85.0 else 0.0
        q_pen = (q_len - 8.0) / 8.0 if q_len > 8.0 else 0.0
        penalties.append(clamp01(max(cpu_pen, q_pen)))

    # Rule 2: Very low bandwidth (<5 Mbps) paired with near-zero latency (<2 ms)
    if bw < 5.0 and lat < 2.0:
        penalties.append(clamp01((5.0 - bw) / 5.0))

    # Rule 3: Saturated CPU (>95% used) with near-zero RAM used (<5%) during image processing
    if cpu_used > 95.0 and ram_used < 5.0:
        penalties.append(clamp01((cpu_used - 95.0) / 5.0))

    # Rule 4: Out-of-bounds physical values
    if (
        cpu_used < 0.0
        or cpu_used > 100.0
        or ram_used < 0.0
        or ram_used > 100.0
        or bw < 0.0
        or lat < 0.0
        or q_len < 0.0
    ):
        penalties.append(1.0)

    return clamp01(max(penalties)) if penalties else 0.0


def calculate_prediction_error(
    actual: float | None,
    predicted: float | None,
    tolerance: float = 0.0,
) -> float:
    """Compute bounded relative prediction error in [0, 1] with deadband tolerance."""
    if actual is None or predicted is None:
        return 0.0
    act = float(actual)
    pred = float(predicted)
    if math.isnan(act) or math.isnan(pred):
        return 1.0
    denom = max(abs(act), abs(pred), EPS)
    raw_err = abs(act - pred) / denom
    if raw_err <= tolerance:
        return 0.0
    return clamp01((raw_err - tolerance) / max(EPS, 1.0 - tolerance))