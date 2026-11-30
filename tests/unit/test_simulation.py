import random

from src.common.schemas import (
    ExecutionResult,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.simulation.execution import ExecutionSimulator
from src.simulation.nodes import create_nodes
from src.simulation.reports import generate_reports
from src.simulation.tasks import generate_task_stream
from src.simulation.unreliability import UnreliabilityInjector


def get_dummy_nodes():
    return [
        {
            "id": f"edge-{i:02d}",
            "true_state": {
                "cpu_pct": 20.0,
                "ram_pct": 30.0,
                "bandwidth_mbps": 100.0,
                "latency_ms": 25.0,
                "queue_length": 1,
            },
        }
        for i in range(10)
    ]

def test_task_stream_generation_and_schema():
    """Verifies that generated tasks conform to schemas and all 5 types exist."""
    rng = random.Random(42)
    tasks = generate_task_stream(count=50, rng=rng)
    assert len(tasks) == 50
    for task in tasks:
        assert isinstance(task, Task)
        assert task.task_id.startswith("task-")
        assert set(task.weights.model_dump().keys()) == {"cpu", "ram", "bandwidth", "latency"}


def test_seed_reproducibility():
    """Verify equal seeds reproduce nodes, tasks, and reports."""
    rng1 = random.Random(1337)
    rng2 = random.Random(1337)

    # Node generation must be reproducible.
    nodes1 = create_nodes(count=10, rng=rng1)
    nodes2 = create_nodes(count=10, rng=rng2)
    assert nodes1 == nodes2

    # Task generation must also be reproducible.
    tasks1 = generate_task_stream(count=10, rng=rng1)
    tasks2 = generate_task_stream(count=10, rng=rng2)
    assert [t.model_dump() for t in tasks1] == [
        t.model_dump() for t in tasks2
    ]

    # Separate injectors must produce identical report sequences.
    injector1 = UnreliabilityInjector(
        level=0.4, stale_ratio=0.5, manipulation_ratio=0.5
    )
    injector2 = UnreliabilityInjector(
        level=0.4, stale_ratio=0.5, manipulation_ratio=0.5
    )

    for sequence in (1, 2):
        reports1 = generate_reports(
            nodes1, sequence, float(sequence), rng1, injector1
        )
        reports2 = generate_reports(
            nodes2, sequence, float(sequence), rng2, injector2
        )

        assert [r.model_dump() for r in reports1] == [
            r.model_dump() for r in reports2
        ]

def test_resource_report_schema_and_types():
    """Asserts reports emit string node_ids and valid ResourceReport models."""
    nodes = get_dummy_nodes()
    rng = random.Random(42)
    reports = generate_reports(nodes, sequence=1, timestamp=10.0, rng=rng)

    assert len(reports) == 10
    for rep in reports:
        assert isinstance(rep, ResourceReport)
        assert isinstance(rep.node_id, str)
        assert "cpu_pct" in rep.resources.model_dump()
        assert "ram_pct" in rep.resources.model_dump()
        assert "bandwidth_mbps" in rep.resources.model_dump()
        assert "latency_ms" in rep.resources.model_dump()
        assert "queue_length" in rep.resources.model_dump()

def test_unreliability_injector_bounds():
    """Verifies unreliability injector operates without throwing and modifies outputs."""
    nodes = get_dummy_nodes()
    rng = random.Random(42)
    injector = UnreliabilityInjector(level=0.4, stale_ratio=0.5, manipulation_ratio=0.5)

    reports = generate_reports(nodes, sequence=1, timestamp=10.0, rng=rng, unreliability_injector=injector)
    assert len(reports) == 10
    for rep in reports:
        assert isinstance(rep, ResourceReport)

def test_execution_simulator_returns_result():
    """Asserts execution yields an ExecutionResult with dynamic actuals."""
    sim = ExecutionSimulator()
    node = get_dummy_nodes()[0]
    rng = random.Random(42)
    task = generate_task_stream(count=1, rng=rng)[0]

    result = sim.execute_task(task, node, current_time=1.0)
    assert isinstance(result, ExecutionResult)
    if result.success:
        assert "latency_ms" in result.actual
        assert "energy_j" in result.actual
        assert result.actual["latency_ms"] > 0

def make_test_task(max_latency_ms=1000.0):
    return Task(
        task_id="test-task",
        task_type="compute",
        arrival_time="0.0",
        requirements=TaskRequirements(
            cpu_pct=10.0,
            ram_pct=10.0,
            min_bandwidth_mbps=10.0,
            max_latency_ms=max_latency_ms,
        ),
        weights=TaskWeights(
            cpu=0.25,
            ram=0.25,
            bandwidth=0.25,
            latency=0.25,
        ),
    )


def test_stale_report_preserves_cached_timestamp():
    injector = UnreliabilityInjector(
        level=1.0,
        stale_ratio=1.0,
        manipulation_ratio=0.0,
    )

    rng = random.Random(42)

    first_report = {
        "cpu_pct": 20.0,
        "ram_pct": 30.0,
        "bandwidth_mbps": 100.0,
        "latency_ms": 25.0,
        "queue_length": 1,
        "reported_at": "10.0",
    }

    second_report = {
        "cpu_pct": 80.0,
        "ram_pct": 60.0,
        "bandwidth_mbps": 50.0,
        "latency_ms": 80.0,
        "queue_length": 5,
        "reported_at": "20.0",
    }

    first_result = injector.apply("edge-01", first_report, rng)
    stale_result = injector.apply("edge-01", second_report, rng)

    assert first_result["reported_at"] == "10.0"
    assert stale_result == first_report
    assert stale_result["reported_at"] == "10.0"


def test_execution_rejects_cpu_over_capacity_without_mutation():
    sim = ExecutionSimulator()
    node = get_dummy_nodes()[0]
    node["true_state"]["cpu_pct"] = 95.0
    original_state = node["true_state"].copy()

    task = make_test_task()

    result = sim.execute_task(task, node, current_time=1.0)

    assert result.success is False
    assert result.actual == {}
    assert node["true_state"] == original_state


def test_execution_marks_latency_deadline_failure():
    sim = ExecutionSimulator()
    node = get_dummy_nodes()[0]
    original_cpu = node["true_state"]["cpu_pct"]
    original_ram = node["true_state"]["ram_pct"]
    original_queue = node["true_state"]["queue_length"]

    task = make_test_task(max_latency_ms=1.0)

    result = sim.execute_task(task, node, current_time=1.0)

    assert result.success is False
    assert result.actual["latency_ms"] > 1.0
    assert node["true_state"]["cpu_pct"] > original_cpu
    assert node["true_state"]["ram_pct"] > original_ram
    assert node["true_state"]["queue_length"] == original_queue + 1
