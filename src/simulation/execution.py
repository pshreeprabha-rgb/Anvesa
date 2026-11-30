
from typing import Any

from src.common.schemas import ExecutionResult, Task


class ExecutionSimulator:
    def __init__(self, energy_coefficient: float = 0.05):
        self.energy_coeff = energy_coefficient

    def execute_task(
        self,
        task: Task,
        node: dict[str, Any],
        current_time: float,
    ) -> ExecutionResult:
        """Execute a task against the node's ground-truth state."""
        true_state = node["true_state"]
        start_time = current_time
        requirements = task.requirements

        # Reject tasks that exceed CPU or RAM capacity.
        if (
            true_state["cpu_pct"] + requirements.cpu_pct > 100.0
            or true_state["ram_pct"] + requirements.ram_pct > 100.0
            or true_state["bandwidth_mbps"]
            < requirements.min_bandwidth_mbps
        ):
            return ExecutionResult(
                task_id=task.task_id,
                node_id=str(node["id"]),
                started_at=str(start_time),
                completed_at=str(start_time),
                success=False,
                actual={},
                predicted={},
            )

        queue_delay = true_state["queue_length"] * 5.0
        actual_latency = (
            true_state["latency_ms"]
            + queue_delay
            + requirements.cpu_pct * 0.5
        )
        actual_energy = (
            self.energy_coeff
            * actual_latency
            * (requirements.cpu_pct / 100.0)
        )

        # Calculate projected load before modifying the node.
        projected_cpu = (
            true_state["cpu_pct"] + requirements.cpu_pct * 0.4
        )
        projected_ram = (
            true_state["ram_pct"] + requirements.ram_pct * 0.3
        )
        projected_queue = true_state["queue_length"] + 1

        end_time = start_time + actual_latency / 1000.0

        # A task can execute but still miss its latency deadline.
        success = actual_latency <= requirements.max_latency_ms

        result = ExecutionResult(
            task_id=task.task_id,
            node_id=str(node["id"]),
            started_at=str(start_time),
            completed_at=str(end_time),
            success=success,
            actual={
                "latency_ms": actual_latency,
                "energy_j": actual_energy,
                "cpu_pct": projected_cpu,
                "ram_pct": projected_ram,
            },
            predicted={},
        )

        # Commit the projected load only after result validation succeeds.
        true_state["cpu_pct"] = projected_cpu
        true_state["ram_pct"] = projected_ram
        true_state["queue_length"] = projected_queue

        return result

    def decay_node_load(
        self, node: dict[str, Any], elapsed_seconds: float
    ):
        """Simulate node load decay over time."""
        decay_factor = max(0.0, 1.0 - (0.2 * elapsed_seconds))
        node["true_state"]["cpu_pct"] = max(
            5.0, node["true_state"]["cpu_pct"] * decay_factor
        )
        node["true_state"]["ram_pct"] = max(
            10.0, node["true_state"]["ram_pct"] * decay_factor
        )
        node["true_state"]["queue_length"] = max(
            0, int(node["true_state"]["queue_length"] * decay_factor)
        )
