"""Controlled node-level fault injection profiles for ARRRO experiments."""

from __future__ import annotations

import random
from typing import Any

FAULT_SCENARIOS: dict[str, dict[str, Any]] = {
    "normal": {
        "description": "Normal node operation with no injected node faults.",
        "affected_fraction": 0.0,
        "extra_latency_ms": 0.0,
        "failure_prob": 0.0,
        "cpu_boost": 0.0,
        "bandwidth_scale": 1.0,
    },
    "increased_latency": {
        "description": "A subset of nodes experience elevated true execution latency (+60 ms).",
        "affected_fraction": 0.3,
        "extra_latency_ms": 60.0,
        "failure_prob": 0.0,
        "cpu_boost": 0.0,
        "bandwidth_scale": 1.0,
    },
    "intermittent_failures": {
        "description": "A subset of nodes suffer intermittent transient execution failures (40% failure rate).",
        "affected_fraction": 0.3,
        "extra_latency_ms": 10.0,
        "failure_prob": 0.40,
        "cpu_boost": 0.0,
        "bandwidth_scale": 1.0,
    },
    "high_latency_nodes": {
        "description": "High-latency cluster where 40% of nodes have +120 ms true latency.",
        "affected_fraction": 0.4,
        "extra_latency_ms": 120.0,
        "failure_prob": 0.0,
        "cpu_boost": 0.0,
        "bandwidth_scale": 1.0,
    },
    "unreliable_degraded": {
        "description": "Degraded nodes with persistently elevated baseline CPU (+25% floor), reduced bandwidth, +40 ms latency, and 25% failure rate.",
        "affected_fraction": 0.4,
        "extra_latency_ms": 40.0,
        "failure_prob": 0.25,
        "cpu_boost": 25.0,
        "bandwidth_scale": 0.6,
    },
}


def apply_fault_scenario(
    nodes: list[dict[str, Any]],
    scenario: str,
    rng: random.Random,
) -> list[dict[str, Any]]:
    """Apply a named node-level fault profile deterministically to a subset of nodes.

    Args:
        nodes: Generated node list (each with 'id' and 'true_state').
        scenario: Key from FAULT_SCENARIOS.
        rng: Seeded random generator for selecting affected nodes.

    Returns:
        The updated nodes list.
    """
    if scenario not in FAULT_SCENARIOS:
        raise ValueError(
            f"Unknown fault scenario '{scenario}'. Valid: {sorted(FAULT_SCENARIOS)}"
        )

    profile = FAULT_SCENARIOS[scenario]
    fraction = float(profile["affected_fraction"])
    if fraction <= 0.0 or not nodes:
        return nodes

    affected_count = max(1, round(len(nodes) * fraction))
    affected_indices = set(rng.sample(range(len(nodes)), min(affected_count, len(nodes))))

    for idx, node in enumerate(nodes):
        if idx not in affected_indices:
            continue
        ts = node["true_state"]
        cpu_boost = float(profile["cpu_boost"])
        ts["cpu_pct"] = min(95.0, ts["cpu_pct"] + cpu_boost)
        ts["bandwidth_mbps"] = max(5.0, ts["bandwidth_mbps"] * float(profile["bandwidth_scale"]))
        node["faults"] = {
            "scenario": scenario,
            "extra_latency_ms": float(profile["extra_latency_ms"]),
            "failure_prob": float(profile["failure_prob"]),
            "cpu_floor": min(95.0, 5.0 + cpu_boost),
        }

    return nodes
