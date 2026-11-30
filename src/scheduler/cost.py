"""Cost calculation module for scheduler candidates.

Integrates normalized performance cost calculation to ensure lambda
meaningfully balances performance versus decision risk.
"""

from __future__ import annotations

from typing import Any

from src.scheduler.performance_model import (
    calculate_performance_cost,
)


def calculate_cost(
    node: dict[str, Any],
    performance_weights: dict[str, float],
    normalize: bool = False,
    task_requirements: Any = None,
) -> float:
    """Calculate candidate node cost.

    Args:
        node: Candidate node resource readings.
        performance_weights: Resource weighting dictionary.
        normalize: Whether to return normalized cost in [0.0, 1.0].
        task_requirements: Optional task requirements for normalization scaling.

    Returns:
        Calculated cost.
    """
    return calculate_performance_cost(
        node,
        performance_weights,
        normalize=normalize,
        task_requirements=task_requirements,
    )
