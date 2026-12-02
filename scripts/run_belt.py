"""Conveyor belt workload generator with record/replay trace support for ARRRO testbed."""
from __future__ import annotations

import argparse
import csv
import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

DEFAULT_NODE_URLS = {
    "node-a": "http://localhost:8001",
    "node-b": "http://localhost:8002",
    "node-c": "http://localhost:8003",
    "node-d": "http://localhost:8004",
}
DOCKER_NODE_URLS = {
    "node-a": "http://node-a:8001",
    "node-b": "http://node-b:8002",
    "node-c": "http://node-c:8003",
    "node-d": "http://node-d:8004",
}
def load_manifest(manifest_path: Path) -> list[dict[str, str]]:
    """Load image rows from MVTec AD manifest CSV."""
    with manifest_path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))
def build_trace_from_manifest(
    rows: list[dict[str, str]],
    count: int = 100,
    interval_s: float = 2.0,
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Generate a reproducible arrival trace of image inspection tasks."""
    rng = random.Random(seed)
    trace: list[dict[str, Any]] = []
    for idx in range(count):
        row = rows[idx % len(rows)]
        is_defective = row.get("label", "good") != "good"
        # Tighter deadlines on every 3rd item to stress overloaded/lying nodes
        tight = (idx % 3 == 0)
        trace.append(
            {
                "seq": idx + 1,
                "delay_s": 0.0 if idx == 0 else interval_s,
                "task_id": f"belt-{idx + 1:04d}-{row['image_id']}",
                "image_path": row["source_path"],
                "label": row.get("label", "good"),
                "defect_type": row.get("defect_type", ""),
                "requirements": {
                    "cpu_pct": round(rng.uniform(25.0, 45.0) if is_defective else rng.uniform(15.0, 30.0), 1),
                    "ram_pct": round(rng.uniform(20.0, 35.0), 1),
                    "min_bandwidth_mbps": 20.0,
                    "max_latency_ms": 95.0 if tight else 180.0,
                },
                "weights": {
                    "cpu": 0.30,
                    "ram": 0.20,
                    "bandwidth": 0.15,
                    "latency": 0.35,
                },
            }
        )
    return trace
def save_trace(trace: list[dict[str, Any]], trace_path: Path) -> None:
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    with trace_path.open("w", encoding="utf-8", newline="\n") as f:
        for item in trace:
            f.write(json.dumps(item) + "\n")
def load_trace(trace_path: Path) -> list[dict[str, Any]]:
    with trace_path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
def run_belt(
    orchestrator_url: str,
    node_urls: dict[str, str],
    trace: list[dict[str, Any]],
    pace: bool = True,
    lambda_param: float = 2.0,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Dispatch trace items sequentially to the orchestrator and summarize outcomes."""
    records: list[dict[str, Any]] = []
    completed = 0
    failed = 0
    latencies: list[float] = []
    node_counts: dict[str, int] = {nid: 0 for nid in node_urls}
    with httpx.Client(timeout=15.0) as client:
        for item in trace:
            if pace and item.get("delay_s", 0.0) > 0:
                time.sleep(float(item["delay_s"]))
            arrival_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            payload = {
                "task": {
                    "schema_version": "1.0",
                    "task_id": item["task_id"],
                    "task_type": "image_inspection",
                    "arrival_time": arrival_iso,
                    "requirements": item["requirements"],
                    "weights": item["weights"],
                    "image_path": item["image_path"],
                    "true_label": item.get("label", "good"),
                },
                "node_urls": node_urls,
                "lambda_param": lambda_param,
            }
            resp = client.post(f"{orchestrator_url.rstrip('/')}/dispatch", json=payload)
            resp.raise_for_status()
            body = resp.json()
            selected = body["decision"]["selected_node"]
            success = bool(body["result"]["success"])
            lat_ms = float(body["result"]["actual"].get("latency_ms", 0.0))
            node_counts[selected] = node_counts.get(selected, 0) + 1
            latencies.append(lat_ms)
            if success:
                completed += 1
            else:
                failed += 1
            records.append(
                {
                    "task_id": item["task_id"],
                    "image_path": item["image_path"],
                    "label": item.get("label", "good"),
                    "selected_node": selected,
                    "success": success,
                    "latency_ms": lat_ms,
                    "end_to_end_ms": body.get("end_to_end_ms"),
                    "updated_trust": body.get("updated_trust", {}),
                }
            )
    total = len(trace)
    summary = {
        "total_tasks": total,
        "completed": completed,
        "failed": failed,
        "completion_rate_pct": round((completed / total) * 100.0, 2) if total else 0.0,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "node_selections": node_counts,
        "records": records,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
    return summary
def main() -> None:
    parser = argparse.ArgumentParser(description="Run ARRRO conveyor belt workload.")
    parser.add_argument("--manifest", type=Path, default=Path("data/photos/manifest.csv"))
    parser.add_argument("--count", type=int, default=40, help="Number of belt arrivals.")
    parser.add_argument("--interval", type=float, default=2.0, help="Seconds between arrivals.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--record", type=Path, default=None, help="Save generated trace JSONL.")
    parser.add_argument("--replay", type=Path, default=None, help="Replay an existing trace JSONL.")
    parser.add_argument("--no-pace", action="store_true", help="Send without sleeping between items.")
    parser.add_argument("--orchestrator", default="http://localhost:8000")
    parser.add_argument("--docker", action="store_true", help="Use Docker Compose service hostnames for nodes.")
    parser.add_argument("--lambda-param", type=float, default=2.0)
    parser.add_argument("--output", type=Path, default=Path("results/live/belt_summary.json"))
    args = parser.parse_args()
    if args.replay is not None:
        trace = load_trace(args.replay)
    else:
        rows = load_manifest(args.manifest)
        trace = build_trace_from_manifest(rows, count=args.count, interval_s=args.interval, seed=args.seed)
        if args.record is not None:
            save_trace(trace, args.record)
    summary = run_belt(
        orchestrator_url=args.orchestrator,
        node_urls=DOCKER_NODE_URLS if args.docker else DEFAULT_NODE_URLS,
        trace=trace,
        pace=not args.no_pace,
        lambda_param=args.lambda_param,
        output_path=args.output,
    )
    print(
        f"[BELT] Completed {summary['completed']}/{summary['total_tasks']} "
        f"({summary['completion_rate_pct']}%) | avg_latency={summary['avg_latency_ms']}ms | "
        f"selections={summary['node_selections']}"
    )
if __name__ == "__main__":
    main()
