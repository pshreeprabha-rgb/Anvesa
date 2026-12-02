"""Tests for /experiment/start, /pause, /resume, /reset lifecycle and 4-node compose config."""
from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from src.orchestrator.app import OrchestratorState, create_app


def test_compose_has_four_nodes_with_resource_limits() -> None:
    compose = yaml.safe_load(Path("docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    expected_cpus = {
        "node-a": 0.5,
        "node-b": 1.0,
        "node-c": 2.0,
        "node-d": 1.5,
    }
    for node_id, cpu_limit in expected_cpus.items():
        assert node_id in services
        assert float(services[node_id]["cpus"]) == cpu_limit
        assert "mem_limit" in services[node_id]
def test_experiment_lifecycle_transitions_and_reset(tmp_path: Path) -> None:
    state = OrchestratorState(run_dir=tmp_path, policy="arrro")
    app = create_app(state=state)
    client = TestClient(app)
    status0 = client.get("/experiment/status").json()
    assert status0["status"] == "idle"
    # Invalid pause/resume while idle returns 409
    assert client.post("/experiment/pause").status_code == 409
    assert client.post("/experiment/resume").status_code == 409
    # Reset switches policy and resets log cleanly
    reset_res = client.post("/experiment/reset", params={"policy": "greedy"})
    assert reset_res.status_code == 200
    assert reset_res.json()["policy"] == "greedy"
    assert reset_res.json()["status"] == "idle"
