
import math
from datetime import datetime, timezone

import numpy as np


def calculate_staleness(
    reported_at_str: str,
    current_time_str: str,
    max_age_sec: float = 30.0,
) -> float:
    """Calculate normalized staleness for numeric or ISO timestamps."""

    if max_age_sec <= 0:
        raise ValueError("max_age_sec must be greater than zero")

    try:
        # Simulation clock: numeric timestamps such as "100.0"
        try:
            reported_time = float(reported_at_str)
            current_time = float(current_time_str)

            if not math.isfinite(reported_time) or not math.isfinite(current_time):
                return 1.0

            age = max(0.0, current_time - reported_time)

        except ValueError:
            # Wall-clock timestamps: ISO format
            t_rep = datetime.strptime(
                reported_at_str.replace("Z", ""),
                "%Y-%m-%dT%H:%M:%S",
            ).replace(tzinfo=timezone.utc)

            t_curr = datetime.strptime(
                current_time_str.replace("Z", ""),
                "%Y-%m-%dT%H:%M:%S",
            ).replace(tzinfo=timezone.utc)

            age = max(0.0, (t_curr - t_rep).total_seconds())

    except (ValueError, AttributeError, TypeError):
        return 1.0

    return min(1.0, max(0.0, age / max_age_sec))


def calculate_relative_error(
    actual: float,
    predicted: float,
    epsilon: float = 1e-6,
) -> float:
    """Calculate normalized relative prediction error bounded in [0, 1]."""

    if not math.isfinite(actual) or not math.isfinite(predicted):
        return 1.0

    denom = max(abs(actual), epsilon)
    err = abs(actual - predicted) / denom

    return min(1.0, max(0.0, float(err)))


def calculate_temporal_instability(
    recent_values: list[float],
) -> float:
    """Calculate coefficient of variation normalized to [0, 1]."""

    clean_vals = [
        v for v in recent_values
        if math.isfinite(v)
    ]

    if len(clean_vals) < 2:
        return 0.0

    arr = np.array(clean_vals, dtype=float)
    mean = float(np.mean(arr))

    if mean == 0:
        return 0.0

    cv = float(np.std(arr) / abs(mean))

    return min(1.0, max(0.0, cv))


def calculate_cross_resource_inconsistency(
    resources: dict,
) -> float:
    """Detect logical inconsistencies between reported resources."""

    violations = 0
    checks = 4

    cpu = resources.get("cpu_pct", 0)
    bandwidth = resources.get("bandwidth_mbps", 0)
    latency = resources.get("latency_ms", 0)
    queue = resources.get("queue_length", 0)

    if bandwidth < 1.0 and latency < 2.0:
        violations += 1

    if cpu > 90.0 and queue == 0:
        violations += 1

    if cpu < 5.0 and queue > 10:
        violations += 1

    # Detect suspiciously low CPU, zero queue and low latency
    if cpu <= 12.0 and queue == 0 and latency <= 12.0:
        violations += 1

    return violations / checks
