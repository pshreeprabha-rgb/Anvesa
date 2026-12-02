
from src.common.schemas import (
    ReliabilityEstimate,
    ResourceMetrics,
    ResourceReliability,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.scheduler.scheduler import ReliabilityAwareScheduler
from src.simulation.execution import ExecutionSimulator


def make_report(node_id, cpu, ram, bandwidth, latency, sequence):
    return ResourceReport(
        node_id=node_id,
        timestamp=str(sequence),
        sequence=sequence,
        resources=ResourceMetrics(
            cpu_pct=cpu,
            ram_pct=ram,
            bandwidth_mbps=bandwidth,
            latency_ms=latency,
            queue_length=1,
            reported_at=str(sequence),
        ),
    )


def make_node(node_id, cpu, ram, bandwidth, latency):
    return {
        "id": node_id,
        "true_state": {
            "cpu_pct": cpu,
            "ram_pct": ram,
            "bandwidth_mbps": bandwidth,
            "latency_ms": latency,
            "queue_length": 1,
        },
    }


def make_estimate(node_id):
    score = ResourceReliability(
        reliability=0.95,
        uncertainty=0.05,
    )

    return ReliabilityEstimate(
        node_id=node_id,
        timestamp="1.0",
        resources={
            "cpu": score,
            "ram": score,
            "bandwidth": score,
            "latency": score,
        },
    )


def main():
    task = Task(
        task_id="task-001",
        task_type="compute-heavy",
        arrival_time="1.0",
        requirements=TaskRequirements(
            cpu_pct=20.0,
            ram_pct=20.0,
            min_bandwidth_mbps=30.0,
            max_latency_ms=100.0,
        ),
        weights=TaskWeights(
            cpu=0.4,
            ram=0.2,
            bandwidth=0.2,
            latency=0.2,
        ),
    )

    nodes = [
        make_node("node-1", 20, 20, 150, 25),
        make_node("node-2", 40, 40, 100, 40),
    ]

    estimates = [
        make_estimate("node-1"),
        make_estimate("node-2"),
    ]

    # Fresh reports accurately describe both nodes.
    fresh_reports = [
        make_report("node-1", 20, 20, 150, 25, 2),
        make_report("node-2", 40, 40, 100, 40, 2),
    ]

    # Simulate an older cached report for node-1.
    stale_reports = [
        make_report("node-1", 90, 90, 10, 150, 1),
        fresh_reports[1],
    ]

    scheduler = ReliabilityAwareScheduler()

    fresh_decision = scheduler.select_node(
        task, fresh_reports, estimates, current_time=2.0
    )

    stale_decision = scheduler.select_node(
        task, stale_reports, estimates, current_time=2.0
    )

    print("Fresh report selected:", fresh_decision.selected_node)
    print("Stale report selected:", stale_decision.selected_node)

    assert fresh_decision.selected_node == "node-1"
    assert stale_decision.selected_node == "node-2"

    simulator = ExecutionSimulator()

    selected_node = next(
        node for node in nodes
        if node["id"] == fresh_decision.selected_node
    )

    result = simulator.execute_task(
        task, selected_node, current_time=2.0
    )

    print("Execution successful:", result.success)
    print("\nFresh-vs-stale comparison passed!")


if __name__ == "__main__":
    main()
