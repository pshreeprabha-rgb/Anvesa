"""Integration tests for the ARRRO FastAPI scheduler service."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.api.service import app, node_trust_tracker, predictor

client = TestClient(app)


def get_mock_payload(policy: str = "arrro") -> dict:
    return {
        "policy": policy,
        "lambda_value": 2.0,
        "risk_limit": 1.0,
        "normalize_cost": True,
        "task": {
            "schema_version": "1.0",
            "task_id": "api-task-001",
            "task_type": "defect_detection",
            "arrival_time": "2026-11-30T10:00:00Z",
            "requirements": {
                "cpu_pct": 20.0,
                "ram_pct": 15.0,
                "min_bandwidth_mbps": 25.0,
                "max_latency_ms": 60.0,
            },
            "weights": {
                "cpu": 0.25,
                "ram": 0.25,
                "bandwidth": 0.25,
                "latency": 0.25,
            },
        },
        "reports": [
            {
                "schema_version": "1.0",
                "timestamp": "2026-11-30T10:00:00Z",
                "node_id": "edge_a",
                "sequence": 1,
                "resources": {
                    "cpu_pct": 20.0,
                    "ram_pct": 20.0,
                    "bandwidth_mbps": 80.0,
                    "latency_ms": 15.0,
                    "queue_length": 1,
                    "reported_at": "2026-11-30T10:00:00Z",
                },
            },
            {
                "schema_version": "1.0",
                "timestamp": "2026-11-30T10:00:00Z",
                "node_id": "edge_b",
                "sequence": 1,
                "resources": {
                    "cpu_pct": 30.0,
                    "ram_pct": 30.0,
                    "bandwidth_mbps": 50.0,
                    "latency_ms": 25.0,
                    "queue_length": 2,
                    "reported_at": "2026-11-30T10:00:00Z",
                },
            },
        ],
        "estimates": [
            {
                "schema_version": "1.0",
                "node_id": "edge_a",
                "timestamp": "2026-11-30T10:00:00Z",
                "resources": {
                    "cpu": {"reliability": 0.90, "uncertainty": 0.10},
                    "ram": {"reliability": 0.90, "uncertainty": 0.10},
                    "bandwidth": {"reliability": 0.90, "uncertainty": 0.10},
                    "latency": {"reliability": 0.90, "uncertainty": 0.10},
                },
            },
            {
                "schema_version": "1.0",
                "node_id": "edge_b",
                "timestamp": "2026-11-30T10:00:00Z",
                "resources": {
                    "cpu": {"reliability": 0.95, "uncertainty": 0.05},
                    "ram": {"reliability": 0.95, "uncertainty": 0.05},
                    "bandwidth": {"reliability": 0.95, "uncertainty": 0.05},
                    "latency": {"reliability": 0.95, "uncertainty": 0.05},
                },
            },
        ],
    }


def test_api_health_endpoint():
    """Verify service health endpoint."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_api_policies_endpoint():
    """Verify all 6 policy variants are exposed."""
    response = client.get("/policies")
    assert response.status_code == 200
    names = [p["name"] for p in response.json()["policies"]]
    assert "arrro" in names
    assert "greedy" in names
    assert "no_feedback" in names
    assert "no_risk" in names
    assert "node_level_trust" in names
    assert "online_ml" in names


def test_api_schedule_endpoint_arrro():
    """Verify /schedule endpoint returns valid PlacementDecision under ARRRO."""
    payload = get_mock_payload("arrro")
    response = client.post("/schedule", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == "api-task-001"
    assert data["selected_node"] in {"edge_a", "edge_b"}
    assert len(data["ranked_candidates"]) == 2

    # Verify candidate breakdown in response
    first_cand = data["ranked_candidates"][0]
    assert "expected_latency_ms" in first_cand
    assert "performance_cost" in first_cand
    assert "decision_risk" in first_cand


def test_api_schedule_endpoint_all_policies():
    """Verify /schedule works seamlessly across all policies on identical inputs."""
    policies = ["arrro", "greedy", "no_risk", "no_feedback", "node_level_trust", "online_ml", "baseline", "node_trust"]
    for pol in policies:
        payload = get_mock_payload(pol)
        response = client.post("/schedule", json=payload)
        assert response.status_code == 200, f"Failed for policy {pol}: {response.text}"
        data = response.json()
        assert data["task_id"] == "api-task-001"
        assert data["selected_node"] in {"edge_a", "edge_b"}


def test_api_schedule_rejects_unsupported_policy():
    """Verify /schedule rejects unsupported policy names with HTTP 400."""
    payload = get_mock_payload("nonexistent_policy")
    response = client.post("/schedule", json=payload)
    assert response.status_code == 400
    assert "Unsupported policy" in response.json()["detail"]


def test_api_feedback_and_events():
    """Verify submitting execution feedback and retrieving logged events (self-contained)."""
    # Create a placement event by submitting a scheduling request first
    sched_payload = get_mock_payload("arrro")
    sched_res = client.post("/schedule", json=sched_payload)
    assert sched_res.status_code == 200

    # Submit feedback with measured latency
    feedback_payload = {
        "result": {
            "schema_version": "1.0",
            "task_id": "api-task-001",
            "node_id": "edge_a",
            "started_at": "2026-11-30T10:00:01Z",
            "completed_at": "2026-11-30T10:00:02Z",
            "success": True,
            "actual": {"latency_ms": 22.5},
            "predicted": {"latency_ms": 20.0},
        }
    }
    fb_res = client.post("/feedback", json=feedback_payload)
    assert fb_res.status_code == 200
    assert fb_res.json()["status"] == "feedback_recorded"

    # Check bounded event history
    events_res = client.get("/events?limit=5")
    assert events_res.status_code == 200
    events_data = events_res.json()
    assert "events" in events_data
    assert len(events_data["events"]) >= 1
    assert "count" in events_data
    assert "max_retention" in events_data
    assert events_data["max_retention"] == 1000


def test_api_feedback_without_latency_does_not_train_predictor():
    """Verify feedback without measured latency updates node trust but does not train predictor."""
    mock_payload = get_mock_payload("arrro")
    task_data = dict(mock_payload["task"], task_id="api-task-002")
    report_data = mock_payload["reports"][1]  # edge_b report

    trust_before = node_trust_tracker.get_trust("edge_b")
    updates_before = (
        predictor.node_models["edge_b"].update_count
        if "edge_b" in predictor.node_models
        else 0
    )

    feedback_payload = {
        "result": {
            "schema_version": "1.0",
            "task_id": "api-task-002",
            "node_id": "edge_b",
            "started_at": "2026-11-30T10:00:01Z",
            "completed_at": "2026-11-30T10:00:02Z",
            "success": False,
            "actual": {},
            "predicted": {},
        },
        "report": report_data,
        "task": task_data,
    }
    fb_res = client.post("/feedback", json=feedback_payload)
    assert fb_res.status_code == 200
    data = fb_res.json()
    assert data["status"] == "feedback_recorded"
    assert data["prediction_error"] is None
    assert "updated_node_trust" in data
    assert data["updated_node_trust"] < trust_before

    updates_after = (
        predictor.node_models["edge_b"].update_count
        if "edge_b" in predictor.node_models
        else 0
    )
    assert updates_after == updates_before
