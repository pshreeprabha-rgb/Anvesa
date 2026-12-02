"""Integration tests verifying run_experiment.py wires predictor, normalized cost, policies, and logging."""

from __future__ import annotations

import json
from pathlib import Path

from src.evaluation.run_experiment import POLICIES, run_policy
from src.scheduler.predictor import OnlineLatencyPredictor


def test_runner_invokes_online_predictor_and_updates_on_feedback(monkeypatch):
    """Verify run_policy invokes OnlineLatencyPredictor.predict and .update."""
    predict_calls = 0
    update_calls = 0
    orig_predict = OnlineLatencyPredictor.predict
    orig_update = OnlineLatencyPredictor.update

    def spy_predict(self, node_id, report, task):
        nonlocal predict_calls
        predict_calls += 1
        return orig_predict(self, node_id, report, task)

    def spy_update(self, node_id, report, task, actual_latency_ms):
        nonlocal update_calls
        update_calls += 1
        return orig_update(self, node_id, report, task, actual_latency_ms)

    monkeypatch.setattr(OnlineLatencyPredictor, "predict", spy_predict)
    monkeypatch.setattr(OnlineLatencyPredictor, "update", spy_update)

    rows, summary = run_policy(
        "online_ml",
        node_count=6,
        task_count=15,
        unreliability=0.1,
        seed=42,
        normalize_cost=True,
    )
    assert len(rows) == 15
    assert predict_calls > 15  # called inside decide() per candidate + evaluation logging
    assert update_calls > 0
    assert summary["mean_prediction_error"] >= 0.0


def test_no_feedback_does_not_update_predictor(monkeypatch):
    """Verify no_feedback policy does not train the online predictor."""
    update_calls = 0
    orig_update = OnlineLatencyPredictor.update

    def spy_update(self, node_id, report, task, actual_latency_ms):
        nonlocal update_calls
        update_calls += 1
        return orig_update(self, node_id, report, task, actual_latency_ms)

    monkeypatch.setattr(OnlineLatencyPredictor, "update", spy_update)

    run_policy(
        "no_feedback",
        node_count=6,
        task_count=15,
        unreliability=0.2,
        seed=42,
        normalize_cost=True,
    )
    assert update_calls == 0


def test_normalized_cost_bounds_and_raw_cost_preserved():
    """Verify normalize_cost=True keeps avg_cost in [0, 1] while preserving avg_raw_cost."""
    rows, summary = run_policy(
        "arrro",
        node_count=8,
        task_count=20,
        unreliability=0.2,
        seed=7,
        normalize_cost=True,
    )
    assert 0.0 <= summary["avg_cost"] <= 1.0
    assert summary["avg_raw_cost"] > summary["avg_cost"]
    scheduled_rows = [r for r in rows if r["node_id"] is not None]
    assert all(0.0 <= r["performance_cost"] <= 1.0 for r in scheduled_rows)
    assert all(r["raw_cost"] >= r["performance_cost"] for r in scheduled_rows)


def test_all_six_policies_registered_and_execute():
    """Verify all 6 policies (arrro + 5 variants) execute cleanly on identical inputs."""
    expected = {
        "arrro",
        "greedy",
        "no_feedback",
        "no_risk",
        "node_level_trust",
        "online_ml",
    }
    assert set(POLICIES) == expected

    summaries = {}
    for pol in expected:
        _, summary = run_policy(
            pol,
            node_count=8,
            task_count=25,
            unreliability=0.2,
            seed=5,
            normalize_cost=True,
        )
        summaries[pol] = summary
        assert summary["policy"] == pol

    # Ensure policies do not all produce identical avg_cost / prediction error
    assert len({s["avg_cost"] for s in summaries.values()}) > 1
    assert summaries["no_feedback"]["mean_prediction_error"] > summaries["online_ml"]["mean_prediction_error"]


def test_fault_scenario_and_candidate_event_logging(tmp_path: Path):
    """Verify fault_scenario injection and events.jsonl candidate logging."""
    events_file = tmp_path / "events.jsonl"
    rows, summary = run_policy(
        "greedy",
        node_count=8,
        task_count=50,
        unreliability=0.2,
        seed=3,
        fault_scenario="intermittent_failures",
        events_log_path=str(events_file),
    )
    assert summary["fault_scenario"] == "intermittent_failures"
    assert events_file.exists()
    lines = events_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) > 0
    first_event = json.loads(lines[0])
    assert first_event["event"] == "placement_decided"
    assert first_event["policy"] == "greedy"
    assert first_event["seed"] == 3
    assert first_event["unreliability_level"] == 0.2
    assert first_event["fault_scenario"] == "intermittent_failures"
    assert "candidates" in first_event and len(first_event["candidates"]) >= 1
    assert any(r["failure_reason"] == "NODE_TRANSIENT_FAILURE" for r in rows)


def test_fault_scenario_plots_handles_multiple_unreliability_levels(tmp_path: Path):
    """Verify generate_fault_scenario_plots aggregates duplicate (fault_scenario, policy) rows."""
    import pandas as pd

    from src.evaluation.plots import generate_fault_scenario_plots

    csv_path = tmp_path / "summary.csv"
    df = pd.DataFrame(
        [
            {"policy": "arrro", "fault_scenario": "normal", "unreliability_level": 0.1, "avg_latency_ms": 38.0, "completion_rate": 96.0},
            {"policy": "arrro", "fault_scenario": "normal", "unreliability_level": 0.3, "avg_latency_ms": 42.0, "completion_rate": 94.0},
            {"policy": "greedy", "fault_scenario": "normal", "unreliability_level": 0.1, "avg_latency_ms": 39.0, "completion_rate": 95.0},
            {"policy": "greedy", "fault_scenario": "normal", "unreliability_level": 0.3, "avg_latency_ms": 43.0, "completion_rate": 93.0},
        ]
    )
    df.to_csv(csv_path, index=False)
    fig_dir = tmp_path / "figures"
    generate_fault_scenario_plots(str(csv_path), str(fig_dir))
    assert (fig_dir / "completion_by_fault_scenario.png").exists()
    assert (fig_dir / "latency_by_fault_scenario.png").exists()


def test_unreliable_degraded_cpu_boost_is_persistent():
    """Verify unreliable_degraded maintains persistent CPU floor across decay_node_load."""
    import random

    from src.simulation.execution import ExecutionSimulator
    from src.simulation.faults import apply_fault_scenario
    from src.simulation.nodes import generate_nodes

    nodes = generate_nodes(5, random.Random(42))
    apply_fault_scenario(nodes, "unreliable_degraded", random.Random(52))
    sim = ExecutionSimulator()
    degraded = [n for n in nodes if "faults" in n]
    assert len(degraded) >= 1
    for _ in range(20):
        for n in degraded:
            sim.decay_node_load(n, 1.0)
    for n in degraded:
        assert n["true_state"]["cpu_pct"] >= 30.0


def test_fault_scenarios_affect_scheduling_and_trust():
    """Verify node-level fault scenarios alter scheduling outcomes and trust adaptation."""
    _, high_lat_greedy = run_policy(
        "greedy",
        node_count=10,
        task_count=60,
        unreliability=0.2,
        seed=1,
        fault_scenario="high_latency_nodes",
    )
    _, high_lat_ml = run_policy(
        "online_ml",
        node_count=10,
        task_count=60,
        unreliability=0.2,
        seed=1,
        fault_scenario="high_latency_nodes",
    )
    assert high_lat_ml["avg_latency_ms"] < high_lat_greedy["avg_latency_ms"]

    _, fail_greedy = run_policy(
        "greedy",
        node_count=10,
        task_count=60,
        unreliability=0.2,
        seed=1,
        fault_scenario="intermittent_failures",
    )
    _, fail_trust = run_policy(
        "node_level_trust",
        node_count=10,
        task_count=60,
        unreliability=0.2,
        seed=1,
        fault_scenario="intermittent_failures",
    )
    assert fail_trust["avg_node_trust"] > fail_greedy["avg_node_trust"]
    assert fail_trust["completion_rate"] >= fail_greedy["completion_rate"]


def test_normalize_cost_changes_arrro_decisions():
    """Verify normalize_cost=True vs False produces distinct scheduling behavior."""
    rows_norm, _ = run_policy(
        "arrro",
        node_count=10,
        task_count=40,
        unreliability=0.3,
        seed=2,
        lambda_value=2.0,
        normalize_cost=True,
    )
    rows_raw, _ = run_policy(
        "arrro",
        node_count=10,
        task_count=40,
        unreliability=0.3,
        seed=2,
        lambda_value=2.0,
        normalize_cost=False,
    )
    choices_norm = [r["node_id"] for r in rows_norm]
    choices_raw = [r["node_id"] for r in rows_raw]
    assert choices_norm != choices_raw
