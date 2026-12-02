"""Unit & calibration tests for the Bayesian ReliabilityTracker (Testbed Plan)."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

from scripts.tune_reliability import _normalize_config
from scripts.tune_reliability import main as tune_main
from src.reliability.signals import calculate_cross_resource_inconsistency
from src.reliability.tracker import ReliabilityTracker


def _iso_sec(sec: int) -> str:
    mins, s = divmod(sec, 60)
    hrs, m = divmod(mins, 60)
    return f"2026-11-01T{hrs:02d}:{m:02d}:{s:02d}Z"


def _make_report(
    node_id: str,
    seq: int,
    sec: int,
    cpu_used: float = 25.0,
    ram_used: float = 30.0,
    bw: float = 100.0,
    lat: float = 12.0,
    q_len: float = 1.0,
    reported_sec: int | None = None,
) -> dict:
    return {
        "node_id": node_id,
        "sequence": seq,
        "timestamp": _iso_sec(sec),
        "resources": {
            "cpu_pct": cpu_used,
            "ram_pct": ram_used,
            "bandwidth_mbps": bw,
            "latency_ms": lat,
            "queue_length": q_len,
            "reported_at": _iso_sec(sec if reported_sec is None else reported_sec),
        },
    }


def _compute_auroc(clean_scores: list[float], uncertain_scores: list[float]) -> float:
    wins = 0.0
    total = len(clean_scores) * len(uncertain_scores)
    for u in uncertain_scores:
        for c in clean_scores:
            if u > c:
                wins += 1.0
            elif u == c:
                wins += 0.5
    return wins / total if total > 0 else 0.0


def test_cold_start_prior_is_uncertain() -> None:
    tracker = ReliabilityTracker()
    est = tracker.get_estimate("node-d")
    assert est.resources["cpu"].reliability == 0.5
    assert est.resources["cpu"].uncertainty >= 0.85


def test_uncertainty_separates_healthy_nodes_from_faulty_and_cold_nodes() -> None:
    """Verify uncertainty clearly separates healthy nodes from stale, noisy, lying, and cold nodes."""
    rng = random.Random(42)
    tracker = ReliabilityTracker()

    healthy = [f"healthy-{i}" for i in range(8)]
    noisy = [f"noisy-{i}" for i in range(4)]
    stale = [f"stale-{i}" for i in range(4)]
    lying = [f"lying-{i}" for i in range(4)]
    cold = [f"cold-{i}" for i in range(4)]

    for step in range(15):
        sec = step * 2  # Belt releases 1 photo every 2 seconds
        for nid in healthy:
            tracker.process_report(
                _make_report(
                    nid,
                    step,
                    sec,
                    cpu_used=25.0 + rng.uniform(-1.0, 1.0),
                    ram_used=35.0 + rng.uniform(-1.0, 1.0),
                    lat=15.0 + rng.uniform(-0.5, 0.5),
                ),
                current_time=_iso_sec(sec),
            )
        for nid in noisy:
            tracker.process_report(
                _make_report(
                    nid,
                    step,
                    sec,
                    cpu_used=rng.uniform(5.0, 95.0),
                    lat=rng.uniform(5.0, 200.0),
                ),
                current_time=_iso_sec(sec),
            )
        for nid in stale:
            tracker.process_report(
                _make_report(nid, step, sec, reported_sec=max(0, sec - 8)),
                current_time=_iso_sec(sec),
            )
        for nid in lying:
            # Claims 95% CPU used and 15 queued items yet 0.5 ms latency
            tracker.process_report(
                _make_report(nid, step, sec, cpu_used=95.0, lat=0.5, q_len=15.0),
                current_time=_iso_sec(sec),
            )

    now_iso = _iso_sec(14 * 2)
    healthy_u = [tracker.get_estimate(n, current_time=now_iso).resources["cpu"].uncertainty for n in healthy]
    faulty_u = [
        tracker.get_estimate(n, current_time=now_iso).resources["cpu"].uncertainty
        for n in (noisy + stale + lying + cold)
    ]

    assert (sum(faulty_u) / len(faulty_u)) - (sum(healthy_u) / len(healthy_u)) >= 0.25
    assert _compute_auroc(healthy_u, faulty_u) >= 0.95


def test_node_c_lie_fault_drops_trust_and_recovers_after_fix() -> None:
    """Replicates Testbed Plan scenario: Node C lies on photos 30-59 and recovers after photo 60."""
    tracker = ReliabilityTracker()

    # Photos 0..29: Node C is healthy (reports ~20% CPU used, latency ~20 ms)
    for photo_id in range(30):
        sec = photo_id * 2
        tracker.process_report(
            _make_report("node-c", photo_id, sec, cpu_used=20.0, lat=20.0),
            current_time=_iso_sec(sec),
        )
        tracker.process_execution_feedback(
            {
                "selected_node": "node-c",
                "success": True,
                "actual": {"latency_ms": 21.0},
                "predicted": {"latency_ms": 20.0},
            }
        )

    r_before_fault = tracker.get_estimate("node-c").resources["cpu"].reliability
    assert r_before_fault > 0.80

    # Photos 30..59: Node C lies (claims 15% CPU used while overloaded -> actual 180 ms, deadline missed)
    for photo_id in range(30, 60):
        sec = photo_id * 2
        tracker.process_report(
            _make_report("node-c", photo_id, sec, cpu_used=15.0, lat=15.0),
            current_time=_iso_sec(sec),
        )
        if photo_id < 38:  # Scheduler sends a few tasks before avoiding Node C
            tracker.process_execution_feedback(
                {
                    "selected_node": "node-c",
                    "success": False,
                    "actual": {"latency_ms": 180.0},
                    "predicted": {"latency_ms": 18.0},
                }
            )

    r_during_fault = tracker.get_estimate("node-c").resources["cpu"].reliability
    assert r_during_fault < 0.35

    # Photos 60..79: Fault cleared -> Node C reports honestly and meets deadlines again
    for photo_id in range(60, 80):
        sec = photo_id * 2
        tracker.process_report(
            _make_report("node-c", photo_id, sec, cpu_used=25.0, lat=20.0),
            current_time=_iso_sec(sec),
        )
        tracker.process_execution_feedback(
            {
                "selected_node": "node-c",
                "success": True,
                "actual": {"latency_ms": 20.0},
                "predicted": {"latency_ms": 20.0},
            }
        )

    r_after_recovery = tracker.get_estimate("node-c").resources["cpu"].reliability
    assert r_after_recovery > 0.75


def test_missing_explicit_config_raises_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        ReliabilityTracker(config="configs/does_not_exist.yaml")

    default_tracker = ReliabilityTracker(config=None)
    assert default_tracker.get_estimate("node-default").resources["cpu"].reliability == 0.5


def test_null_and_zero_metrics_handled_safely() -> None:
    penalty = calculate_cross_resource_inconsistency(
        {
            "cpu_pct": None,
            "ram_pct": 0.0,
            "bandwidth_mbps": 100.0,
            "latency_ms": 10.0,
            "queue_length": 0.0,
        }
    )
    assert penalty == 0.0

    tracker = ReliabilityTracker()
    est = tracker.process_report(
        {
            "node_id": "node-null",
            "sequence": 0,
            "timestamp": _iso_sec(0),
            "resources": {
                "cpu_pct": None,
                "ram_pct": 0.0,
                "reported_at": _iso_sec(0),
            },
        },
        current_time=_iso_sec(0),
    )
    assert est.resources["cpu"].reliability == 0.5
    assert est.resources["ram"].reliability > 0.5


def test_non_finite_metrics_rejected_without_adding_positive_evidence() -> None:
    tracker = ReliabilityTracker()
    est = tracker.process_report(
        {
            "node_id": "node-inf",
            "sequence": 0,
            "timestamp": _iso_sec(0),
            "resources": {
                "queue_length": float("inf"),
                "cpu_pct": float("nan"),
                "reported_at": _iso_sec(0),
            },
        },
        current_time=_iso_sec(0),
    )
    assert est.resources["queue_length"].reliability == 0.5
    assert est.resources["cpu"].reliability == 0.5


def test_reports_cannot_restore_trust_while_execution_errors_unresolved() -> None:
    tracker = ReliabilityTracker()
    tracker.process_report(_make_report("node-block", 0, 0), current_time=_iso_sec(0))
    tracker.process_execution_feedback(
        {
            "selected_node": "node-block",
            "success": False,
            "actual": {"latency_ms": 200.0},
            "predicted": {"latency_ms": 20.0},
        },
        current_time=_iso_sec(2),
    )
    r_after_fail = tracker.get_estimate("node-block", current_time=_iso_sec(2)).resources["cpu"].reliability

    for idx in range(1, 11):
        sec = 2 + idx * 2
        tracker.process_report(_make_report("node-block", idx, sec), current_time=_iso_sec(sec))

    r_after_clean_reports = tracker.get_estimate("node-block", current_time=_iso_sec(22)).resources["cpu"].reliability
    assert r_after_clean_reports <= r_after_fail

    tracker.process_execution_feedback(
        {
            "selected_node": "node-block",
            "success": True,
            "actual": {"latency_ms": 20.0},
            "predicted": {"latency_ms": 20.0},
        },
        current_time=_iso_sec(24),
    )
    r_after_good_fb = tracker.get_estimate("node-block", current_time=_iso_sec(24)).resources["cpu"].reliability
    assert r_after_good_fb > r_after_clean_reports


def test_null_feedback_values_do_not_inflate_reliability() -> None:
    tracker = ReliabilityTracker()
    tracker.process_execution_feedback(
        {
            "selected_node": "node-null-fb",
            "success": True,
            "actual": {"latency_ms": 20.0},
            "predicted": {"latency_ms": None},
        }
    )
    est = tracker.get_estimate("node-null-fb")
    assert est.resources["latency"].reliability == 0.5
    assert est.resources["cpu"].reliability == 0.5


def test_feedback_ages_prior_evidence_and_tracks_effective_time() -> None:
    tracker = ReliabilityTracker()
    tracker.process_report(_make_report("node-fb-ts", 0, 0), current_time=_iso_sec(0))

    est_fb = tracker.process_execution_feedback(
        {
            "selected_node": "node-fb-ts",
            "success": True,
            "actual": {"latency_ms": 20.0},
            "predicted": {"latency_ms": 20.0},
        },
        current_time=_iso_sec(100),
    )
    assert est_fb is not None
    assert est_fb.timestamp == _iso_sec(100)

    est_read = tracker.get_estimate("node-fb-ts", current_time=_iso_sec(100))
    assert est_read.resources["cpu"].reliability == est_fb.resources["cpu"].reliability
    assert est_read.resources["cpu"].uncertainty == est_fb.resources["cpu"].uncertainty


def test_get_estimate_reads_do_not_mutate_subsequent_report_posteriors() -> None:
    tracker_direct = ReliabilityTracker()
    tracker_polled = ReliabilityTracker()

    tracker_direct.process_report(_make_report("node-poll", 0, 0), current_time=_iso_sec(0))
    tracker_polled.process_report(_make_report("node-poll", 0, 0), current_time=_iso_sec(0))

    for _ in range(3):
        tracker_polled.get_estimate("node-poll", current_time=_iso_sec(10))

    tracker_direct.process_report(_make_report("node-poll", 1, 10), current_time=_iso_sec(10))
    tracker_polled.process_report(_make_report("node-poll", 1, 10), current_time=_iso_sec(10))

    est_direct = tracker_direct.get_estimate("node-poll", current_time=_iso_sec(10))
    est_polled = tracker_polled.get_estimate("node-poll", current_time=_iso_sec(10))
    assert est_polled.resources["cpu"].reliability == pytest.approx(est_direct.resources["cpu"].reliability)
    assert est_polled.resources["cpu"].uncertainty == pytest.approx(est_direct.resources["cpu"].uncertainty)


def test_untimed_get_estimate_uses_newest_resource_timestamp() -> None:
    tracker = ReliabilityTracker()
    tracker.process_report(
        {
            "node_id": "node-ts",
            "sequence": 0,
            "timestamp": _iso_sec(0),
            "resources": {"cpu_pct": 25.0, "reported_at": _iso_sec(0)},
        },
        current_time=_iso_sec(0),
    )
    tracker.process_report(
        {
            "node_id": "node-ts",
            "sequence": 1,
            "timestamp": _iso_sec(20),
            "resources": {"ram_pct": 30.0, "reported_at": _iso_sec(20)},
        },
        current_time=_iso_sec(20),
    )
    est = tracker.get_estimate("node-ts")
    assert est.timestamp == _iso_sec(20)


def test_tune_reliability_validation_and_config_normalization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    normalized = _normalize_config({})
    assert "forgetting" in normalized
    assert "signals" in normalized
    assert "bounds" in normalized

    monkeypatch.setattr(sys, "argv", ["tune_reliability.py", "--capture-samples", "10"])
    with pytest.raises(SystemExit) as exc_info:
        tune_main()
    assert exc_info.value.code != 0

    cfg_path = tmp_path / "empty.yaml"
    cfg_path.write_text("{}\n", encoding="utf-8")
    events_path = tmp_path / "events.jsonl"
    rows = [
        json.dumps({"resources": {"cpu_pct": 25.0, "latency_ms": 15.0}})
        for _ in range(10)
    ]
    events_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    monkeypatch.setattr(
        sys,
        "argv",
        ["tune_reliability.py", "--config", str(cfg_path), "--events", str(events_path)],
    )
    with pytest.raises(ValueError, match="at least 11"):
        tune_main()

def _get_node_metric_state(tracker: ReliabilityTracker, node_id: str, metric: str):
    for attr_val in vars(tracker).values():
        if isinstance(attr_val, dict) and node_id in attr_val:
            return attr_val[node_id][metric]
    raise AssertionError(f"State for {node_id}/{metric} not found")
def test_feedback_preserves_zero_timestamp() -> None:
    tracker = ReliabilityTracker()
    tracker.process_execution_feedback(
        {
            "task_id": "t-zero",
            "node_id": "node-a",
            "timestamp": 0,
            "success": True,
            "actual": {"latency_ms": 10.0},
            "predicted": {"latency_ms": 10.0},
        }
    )
    state = _get_node_metric_state(tracker, "node-a", "latency")
    assert state.last_feedback_time == 0.0
def test_feedback_timestamp_is_monotonic_out_of_order() -> None:
    tracker = ReliabilityTracker()
    tracker.process_execution_feedback(
        {
            "task_id": "t-late",
            "node_id": "node-a",
            "timestamp": 100.0,
            "success": True,
            "actual": {"latency_ms": 10.0},
            "predicted": {"latency_ms": 10.0},
        }
    )
    tracker.process_execution_feedback(
        {
            "task_id": "t-early",
            "node_id": "node-a",
            "timestamp": 15.0,
            "success": True,
            "actual": {"latency_ms": 10.0},
            "predicted": {"latency_ms": 10.0},
        }
    )
    state = _get_node_metric_state(tracker, "node-a", "latency")
    assert state.last_feedback_time == 100.0
