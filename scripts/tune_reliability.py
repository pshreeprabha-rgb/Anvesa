"""Calibrate Bayesian reliability tracker on local readings or events.jsonl."""

from __future__ import annotations

import argparse
import itertools
import json
import statistics
import sys
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.reliability.tracker import ReliabilityTracker

MIN_REQUIRED_SAMPLES = 11


def _iso_sec(sec: int) -> str:
    dt = datetime.fromtimestamp(sec, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_config(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Ensure optional tuning sections and keys exist on a configuration dict."""
    normalized = deepcopy(cfg) if isinstance(cfg, dict) else {}
    section_defaults: tuple[tuple[str, dict[str, float]], ...] = (
        ("forgetting", {"rho": 0.88}),
        ("signals", {"latency_tolerance": 0.20}),
        ("bounds", {"max_drop_step": 0.15, "max_recover_step": 0.06}),
    )
    for section, defaults in section_defaults:
        sec_dict = normalized.get(section)
        if not isinstance(sec_dict, dict):
            sec_dict = {}
            normalized[section] = sec_dict
        for key, default_val in defaults.items():
            sec_dict.setdefault(key, default_val)
    return normalized


def _run_image_workload_ms() -> float:
    """Measure local image-processing latency in ms."""
    try:
        from PIL import Image, ImageFilter

        t0 = time.perf_counter()
        img = Image.effect_noise((512, 512), 40.0).convert("RGB")
        img.filter(ImageFilter.GaussianBlur(radius=3.0)).resize((256, 256))
    except ImportError:
        t0 = time.perf_counter()
        _ = sum((i * i) % 251 for i in range(200_000))
    return (time.perf_counter() - t0) * 1000.0


def capture_local_samples(count: int) -> list[dict[str, float]]:
    """Capture real local CPU, RAM, and workload latency samples."""
    try:
        import psutil
    except ImportError:
        psutil = None

    _run_image_workload_ms()
    if psutil is not None:
        psutil.cpu_percent(interval=0.1)

    samples: list[dict[str, float]] = []
    for _ in range(count):
        lat_ms = _run_image_workload_ms()
        if psutil is not None:
            cpu_pct = float(psutil.cpu_percent(interval=0.2))
            ram_pct = float(psutil.virtual_memory().percent)
        else:
            cpu_pct = 25.0
            ram_pct = 45.0
        samples.append(
            {
                "cpu_pct": max(1.0, min(99.0, cpu_pct)),
                "ram_pct": max(1.0, min(99.0, ram_pct)),
                "bandwidth_mbps": 100.0,
                "latency_ms": max(1.0, lat_ms),
                "queue_length": 0.0,
            }
        )
    return samples


def load_events_samples(events_path: Path) -> list[dict[str, float]]:
    """Extract healthy telemetry readings from a testbed events.jsonl file."""
    samples: list[dict[str, float]] = []
    with events_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            res = row.get("resources")
            if isinstance(res, dict) and "cpu_pct" in res and "latency_ms" in res:
                samples.append(
                    {
                        "cpu_pct": float(res["cpu_pct"]),
                        "ram_pct": float(res.get("ram_pct", 50.0)),
                        "bandwidth_mbps": float(res.get("bandwidth_mbps", 100.0)),
                        "latency_ms": float(res["latency_ms"]),
                        "queue_length": float(res.get("queue_length", 0.0)),
                    }
                )
    return samples


def evaluate_config(
    cfg: dict[str, Any], samples: list[dict[str, float]]
) -> dict[str, float]:
    """Score config on real healthy readings + Node C lie-fault/recovery."""
    tracker = ReliabilityTracker(config=cfg)
    median_lat = statistics.median(s["latency_ms"] for s in samples)

    healthy_rels: list[float] = []
    healthy_uncs: list[float] = []
    for idx, sample in enumerate(samples):
        sec = idx * 2
        res = {**sample, "reported_at": _iso_sec(sec)}
        tracker.process_report(
            {
                "node_id": "node-real",
                "sequence": idx,
                "timestamp": _iso_sec(sec),
                "resources": res,
            },
            current_time=_iso_sec(sec),
        )
        tracker.process_execution_feedback(
            {
                "selected_node": "node-real",
                "success": True,
                "actual": {"latency_ms": sample["latency_ms"]},
                "predicted": {"latency_ms": median_lat},
            }
        )
        if idx >= 10:
            est = tracker.get_estimate("node-real").resources["cpu"]
            healthy_rels.append(est.reliability)
            healthy_uncs.append(est.uncertainty)

    fault_tracker = ReliabilityTracker(config=cfg)
    for photo_id in range(30):
        sec = photo_id * 2
        s = samples[photo_id % len(samples)]
        res = {**s, "reported_at": _iso_sec(sec)}
        fault_tracker.process_report(
            {
                "node_id": "node-c",
                "sequence": photo_id,
                "timestamp": _iso_sec(sec),
                "resources": res,
            },
            current_time=_iso_sec(sec),
        )
        fault_tracker.process_execution_feedback(
            {
                "selected_node": "node-c",
                "success": True,
                "actual": {"latency_ms": s["latency_ms"]},
                "predicted": {"latency_ms": median_lat},
            }
        )

    for photo_id in range(30, 60):
        sec = photo_id * 2
        res = {
            "cpu_pct": 15.0,
            "ram_pct": 40.0,
            "bandwidth_mbps": 100.0,
            "latency_ms": max(5.0, median_lat * 0.4),
            "queue_length": 0.0,
            "reported_at": _iso_sec(sec),
        }
        fault_tracker.process_report(
            {
                "node_id": "node-c",
                "sequence": photo_id,
                "timestamp": _iso_sec(sec),
                "resources": res,
            },
            current_time=_iso_sec(sec),
        )
        if photo_id < 38:
            fault_tracker.process_execution_feedback(
                {
                    "selected_node": "node-c",
                    "success": False,
                    "actual": {"latency_ms": max(150.0, median_lat * 6.0)},
                    "predicted": {"latency_ms": median_lat},
                }
            )
    fault_est = fault_tracker.get_estimate("node-c").resources["cpu"]

    for photo_id in range(60, 95):
        sec = photo_id * 2
        s = samples[photo_id % len(samples)]
        res = {**s, "reported_at": _iso_sec(sec)}
        fault_tracker.process_report(
            {
                "node_id": "node-c",
                "sequence": photo_id,
                "timestamp": _iso_sec(sec),
                "resources": res,
            },
            current_time=_iso_sec(sec),
        )
        fault_tracker.process_execution_feedback(
            {
                "selected_node": "node-c",
                "success": True,
                "actual": {"latency_ms": s["latency_ms"]},
                "predicted": {"latency_ms": median_lat},
            }
        )
    recover_est = fault_tracker.get_estimate("node-c").resources["cpu"]

    mean_healthy_r = statistics.mean(healthy_rels)
    mean_healthy_u = statistics.mean(healthy_uncs)
    unc_gap = fault_est.uncertainty - mean_healthy_u
    feasible = (
        mean_healthy_r >= 0.80
        and fault_est.reliability < 0.35
        and recover_est.reliability > 0.65
    )
    score = (
        (1.0 if feasible else 0.0) * 10.0
        + mean_healthy_r
        + unc_gap
        + (0.5 - fault_est.reliability)
        + recover_est.reliability
    )
    return {
        "score": score,
        "feasible": float(feasible),
        "healthy_r": mean_healthy_r,
        "healthy_u": mean_healthy_u,
        "fault_r": fault_est.reliability,
        "fault_u": fault_est.uncertainty,
        "recover_r": recover_est.reliability,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Tune ARRRO reliability tracker hyperparameters."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("configs/defaults/reliability.yaml"),
    )
    parser.add_argument(
        "--events",
        type=Path,
        default=None,
        help="Optional events.jsonl from testbed",
    )
    parser.add_argument("--capture-samples", type=int, default=35)
    parser.add_argument(
        "--write-best",
        action="store_true",
        help="Write best config back to --config",
    )
    args = parser.parse_args()

    if args.events is None and args.capture_samples < MIN_REQUIRED_SAMPLES:
        parser.error(
            f"--capture-samples must be at least {MIN_REQUIRED_SAMPLES} "
            f"(got {args.capture_samples})."
        )

    with args.config.open("r", encoding="utf-8") as fh:
        base_cfg = _normalize_config(yaml.safe_load(fh))

    if args.events is not None:
        samples = load_events_samples(args.events)
        if len(samples) < MIN_REQUIRED_SAMPLES:
            raise ValueError(
                f"Events file {args.events} must contain at least "
                f"{MIN_REQUIRED_SAMPLES} usable rows (got {len(samples)})."
            )
        print(f"Loaded {len(samples)} telemetry samples from {args.events}")
    else:
        print(f"Capturing {args.capture_samples} live local samples...")
        samples = capture_local_samples(args.capture_samples)
        if len(samples) < MIN_REQUIRED_SAMPLES:
            raise ValueError(
                f"Captured samples must be at least {MIN_REQUIRED_SAMPLES} "
                f"(got {len(samples)})."
            )
        lats = [s["latency_ms"] for s in samples]
        print(
            f"Captured {len(samples)} samples "
            f"(latency median={statistics.median(lats):.2f} ms, "
            f"stdev={statistics.stdev(lats):.2f} ms)"
        )

    best_cfg = base_cfg
    best_metrics = evaluate_config(base_cfg, samples)

    grid = itertools.product(
        [0.84, 0.88, 0.91],
        [0.15, 0.20, 0.25, 0.30],
        [0.12, 0.15, 0.18],
        [0.05, 0.06, 0.08],
    )
    for rho, lat_tol, drop_step, rec_step in grid:
        cand = _normalize_config(base_cfg)
        cand["forgetting"]["rho"] = rho
        cand["signals"]["latency_tolerance"] = lat_tol
        cand["bounds"]["max_drop_step"] = drop_step
        cand["bounds"]["max_recover_step"] = rec_step
        metrics = evaluate_config(cand, samples)
        if metrics["score"] > best_metrics["score"]:
            best_cfg = cand
            best_metrics = metrics

    print(
        "Best config -> "
        f"rho={best_cfg['forgetting']['rho']}, "
        f"latency_tolerance={best_cfg['signals']['latency_tolerance']}, "
        f"max_drop_step={best_cfg['bounds']['max_drop_step']}, "
        f"max_recover_step={best_cfg['bounds']['max_recover_step']}"
    )
    print(
        f"Metrics -> healthy_R={best_metrics['healthy_r']:.3f}, "
        f"healthy_U={best_metrics['healthy_u']:.3f}, "
        f"fault_R={best_metrics['fault_r']:.3f}, "
        f"fault_U={best_metrics['fault_u']:.3f}, "
        f"recover_R={best_metrics['recover_r']:.3f}"
    )

    if args.write_best:
        with args.config.open("w", encoding="utf-8") as fh:
            yaml.safe_dump(best_cfg, fh, sort_keys=False)
        print(f"Wrote calibrated config to {args.config}")


if __name__ == "__main__":
    main()