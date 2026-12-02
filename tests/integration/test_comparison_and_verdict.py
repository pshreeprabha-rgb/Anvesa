"""Tests for paired 95% CI statistical verdict, /nodes/status, and defect calibration."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from PIL import Image

from src.common.schemas import ResourceMetrics, ResourceReport
from src.dashboard.stats import compute_paired_ci_verdict
from src.orchestrator.app import OrchestratorState, create_app
from src.orchestrator.node_agent import inspect_image


def test_paired_ci_verdict_detects_significance_and_noise() -> None:
    sig_df = pd.DataFrame(
        [{"policy": "arrro", "seed": s, "completion_rate": 95.0 + (s % 2)} for s in range(5)]
        + [{"policy": "greedy", "seed": s, "completion_rate": 50.0 + (s % 3)} for s in range(5)]
    )
    res_sig = compute_paired_ci_verdict(sig_df)
    assert res_sig["available"] is True
    assert res_sig["within_noise"] is False
    assert res_sig["n_seeds"] == 5
    assert res_sig["ci_95_low"] > 0
    noisy_df = pd.DataFrame(
        [
            {"policy": "arrro", "seed": 1, "completion_rate": 80.0},
            {"policy": "greedy", "seed": 1, "completion_rate": 82.0},
            {"policy": "arrro", "seed": 2, "completion_rate": 84.0},
            {"policy": "greedy", "seed": 2, "completion_rate": 81.0},
            {"policy": "arrro", "seed": 3, "completion_rate": 79.0},
            {"policy": "greedy", "seed": 3, "completion_rate": 80.0},
        ]
    )
    res_noisy = compute_paired_ci_verdict(noisy_df)
    assert res_noisy["available"] is True
    assert res_noisy["within_noise"] is True
    single_df = sig_df[sig_df["seed"] == 0]
    res_single = compute_paired_ci_verdict(single_df)
    assert res_single["available"] is False
    assert res_single["within_noise"] is None
def test_nodes_status_and_verdict_endpoints(tmp_path: Path) -> None:
    state = OrchestratorState(run_dir=tmp_path, policy="arrro")
    rep = ResourceReport(
        timestamp="2026-12-03T00:00:00Z",
        node_id="node-a",
        sequence=1,
        resources=ResourceMetrics(
            cpu_pct=12.0,
            ram_pct=22.0,
            bandwidth_mbps=150.0,
            latency_ms=14.0,
            queue_length=0,
            reported_at="2026-12-03T00:00:00Z",
        ),
    )
    state.ingest_report(rep)
    app = create_app(state=state)
    client = TestClient(app)
    nodes_resp = client.get("/nodes/status")
    assert nodes_resp.status_code == 200
    nodes = nodes_resp.json()["nodes"]
    assert len(nodes) == 1
    assert nodes[0]["node_id"] == "node-a"
    assert "mean_trust" in nodes[0]
    assert "mean_uncertainty" in nodes[0]
    assert "active_faults" not in nodes[0]
    insp_nodes = client.get("/nodes/status", params={"include_inspector": True}).json()["nodes"]
    assert "active_faults" in insp_nodes[0]
    verdict_resp = client.get("/stats/verdict")
    assert verdict_resp.status_code == 200
def test_inspect_image_distinguishes_uniform_vs_scratched_image(
    tmp_path: Path, monkeypatch: object
) -> None:
    # 1. Verify calibrated MVTec bottle images when downloaded locally (skipped on fresh CI clones)
    mvtec_good = Path("data/photos/good/good_000.png")
    mvtec_def = Path("data/photos/defect/broken_large_000.png")
    if mvtec_good.exists() and mvtec_def.exists():
        res_mvtec_good = inspect_image("good/good_000.png", iterations=1)
        res_mvtec_def = inspect_image("defect/broken_large_000.png", iterations=1)
        assert res_mvtec_good["defective_pred"] == 0.0
        assert res_mvtec_def["defective_pred"] == 1.0
        assert res_mvtec_def["anomaly_score"] > res_mvtec_good["anomaly_score"]
    # 2. Verify uncalibrated fallback mode on synthetic images
    monkeypatch.setattr("src.orchestrator.node_agent.DATA_DIR", tmp_path)  # type: ignore[attr-defined]
    good_img = tmp_path / "good.png"
    rng = np.random.default_rng(7)
    arr_good = np.clip(rng.normal(128.0, 10.0, (256, 256)), 0, 255).astype(np.uint8)
    Image.fromarray(arr_good).save(good_img)
    defect_img = tmp_path / "defect.png"
    arr_def = arr_good.copy()
    arr_def[90:165, 120:132] = 255
    Image.fromarray(arr_def).save(defect_img)
    res_good = inspect_image(str(good_img), iterations=1)
    res_def = inspect_image(str(defect_img), iterations=1)
    assert res_good["defective_pred"] == 0.0
    assert res_def["defective_pred"] == 1.0
    assert res_def["anomaly_score"] > res_good["anomaly_score"]
