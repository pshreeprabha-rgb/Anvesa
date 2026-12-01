"""Unit & calibration tests for the Bayesian ReliabilityTracker (Testbed Plan)."""

from __future__ import annotations

import random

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