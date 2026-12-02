"""Performance model for calculating node execution and resource costs.

Supports both raw metric weighting and normalized performance cost,
ensuring performance cost and decision risk reside on comparable scales [0.0, 1.0]
so that lambda meaningfully influences scheduling decisions.
"""

from __future__ import annotations

from typing import Any


def calculate_normalized_cost(
    node: dict[str, Any],
    weights: dict[str, float],
    task_requirements: Any = None,
    max_queue: float = 10.0,
    max_latency: float = 100.0,
    ref_bandwidth: float = 100.0,
) -> float:
    """Calculate normalized performance cost bounded strictly in [0.0, 1.0].

    Normalizes latency, queue length, bandwidth deficit, CPU utilization,
    and RAM utilization so that performance cost does not swamp the decision risk.

    Args:
        node: Dict with node resource readings ('latency_ms', 'queue_length',
              'bandwidth_mbps', 'cpu_pct', 'ram_pct').
        weights: Weights for each performance dimension.
        task_requirements: Optional task requirements for context-aware bounds.
        max_queue: Reference queue length for normalization.
        max_latency: Reference maximum latency in ms.
        ref_bandwidth: Reference bandwidth in Mbps.

    Returns:
        Normalized performance cost in [0.0, 1.0].
    """
    # 1. Latency cost: higher latency -> higher cost [0, 1]
    ref_lat = max_latency
    if (
        task_requirements
        and hasattr(task_requirements, "max_latency_ms")
        and task_requirements.max_latency_ms > 0
    ):
        ref_lat = float(task_requirements.max_latency_ms)
    node_lat = float(node.get("latency_ms", 0.0))
    norm_lat = min(max(node_lat / max(ref_lat, 1e-3), 0.0), 1.0)

    # 2. Queue cost: longer queue -> higher cost [0, 1]
    node_queue = float(node.get("queue_length", 0.0))
    norm_queue = min(max(node_queue / max(max_queue, 1.0), 0.0), 1.0)

    # 3. Bandwidth cost: higher bandwidth -> lower cost [0, 1]
    # Clamp non-negative bandwidth to guarantee norm_bw remains strictly in [0.0, 1.0]
    ref_bw = ref_bandwidth
    if (
        task_requirements
        and hasattr(task_requirements, "min_bandwidth_mbps")
        and task_requirements.min_bandwidth_mbps > 0
    ):
        ref_bw = max(float(task_requirements.min_bandwidth_mbps) * 2.0, 50.0)
    node_bw = max(float(node.get("bandwidth_mbps", 0.0)), 0.0)
    norm_bw = min(max(1.0 - (node_bw / max(ref_bw, 1e-3)), 0.0), 1.0)

    # 4. CPU & RAM utilization: percentage [0, 100] -> [0, 1]
    norm_cpu = min(max(float(node.get("cpu_pct", 0.0)) / 100.0, 0.0), 1.0)
    norm_ram = min(max(float(node.get("ram_pct", 0.0)) / 100.0, 0.0), 1.0)

    w_lat = max(weights.get("latency", 1.0), 0.0)
    w_queue = max(weights.get("queue", 1.0), 0.0)
    w_bw = max(weights.get("bandwidth", 1.0), 0.0)
    w_cpu = max(weights.get("cpu", 1.0), 0.0)
    w_ram = max(weights.get("ram", 1.0), 0.0)

    total_weight = w_lat + w_queue + w_bw + w_cpu + w_ram
    if total_weight <= 0:
        total_weight = 1.0

    weighted_cost = (
        w_lat * norm_lat
        + w_queue * norm_queue
        + w_bw * norm_bw
        + w_cpu * norm_cpu
        + w_ram * norm_ram
    ) / total_weight

    weighted_cost = min(max(weighted_cost, 0.0), 1.0)
    return round(weighted_cost, 4)


def calculate_performance_cost(
    node: dict[str, Any],
    weights: dict[str, float],
    normalize: bool = False,
    task_requirements: Any = None,
) -> float:
    """Calculate performance cost with optional normalization.

    Args:
        node: Node resource measurements.
        weights: Dictionary of performance weights.
        normalize: If True, returns normalized cost in [0.0, 1.0].
                   If False, returns legacy raw weighted sum.
        task_requirements: Optional task requirements.

    Returns:
        Performance cost.
    """
    if normalize:
        return calculate_normalized_cost(
            node, weights, task_requirements=task_requirements
        )

    latency_cost = weights["latency"] * node["latency_ms"]
    queue_cost = weights["queue"] * node["queue_length"]
    bandwidth_cost = weights["bandwidth"] / max(node["bandwidth_mbps"], 1)
    cpu_cost = weights["cpu"] * node["cpu_pct"] / 100
    ram_cost = weights["ram"] * node["ram_pct"] / 100

    return (
        latency_cost
        + queue_cost
        + bandwidth_cost
        + cpu_cost
        + ram_cost
    )
