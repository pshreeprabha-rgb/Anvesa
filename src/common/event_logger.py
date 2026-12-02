"""Structured JSONL event logger aligned with src/common/schemas.py."""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from typing_extensions import Self

from src.common.schemas import (
    ExecutionResult,
    PlacementDecision,
    ReliabilityEstimate,
    ResourceReport,
)


def now_ms() -> int:
    """Return current UTC epoch time in milliseconds."""
    return int(time.time() * 1000)
def ms_to_tracker_iso(timestamp_ms: int) -> str:
    """Round millisecond epoch time to a whole-second ISO-8601 string for the tracker."""
    whole_seconds = round(timestamp_ms / 1000)
    return datetime.fromtimestamp(whole_seconds, tz=timezone.utc).isoformat()
def get_git_sha() -> str:
    """Return short current git commit SHA, or 'unknown' if unavailable."""
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
class EventLogger:
    """Append-only writer for results/<run>/events.jsonl."""
    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.run_dir / "events.jsonl"
        self._file = self.log_path.open("a", encoding="utf-8")
    def _write(
        self,
        event: str,
        payload: dict[str, Any],
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "ts_ms": ts_ms if ts_ms is not None else now_ms(),
            "event": event,
            **payload,
        }
        self._file.write(json.dumps(record, default=str) + "\n")
        self._file.flush()
        return record
    def log_run_meta(
        self,
        *,
        policy: str,
        seed: int | None,
        config: dict[str, Any],
        git_sha: str | None = None,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        return self._write(
            "run_meta",
            {
                "policy": policy,
                "seed": seed,
                "config": config,
                "git_sha": git_sha or get_git_sha(),
            },
            ts_ms=ts_ms,
        )
    def log_part_released(
        self,
        *,
        photo_id: str,
        thumbnail_ref: str | None,
        deadline_ms: int,
        duration_ms: int | None = None,
        arrival_ms: int | None = None,
        image_path: str | None = None,
        true_label: str | None = None,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        resolved_ts = ts_ms if ts_ms is not None else now_ms()
        payload: dict[str, Any] = {
            "photo_id": photo_id,
            "thumbnail_ref": thumbnail_ref or image_path,
            "deadline_ms": deadline_ms,
            "arrival_ms": arrival_ms if arrival_ms is not None else resolved_ts,
        }
        if duration_ms is not None:
            payload["duration_ms"] = duration_ms
        if image_path is not None:
            payload["image_path"] = image_path
        if true_label is not None:
            payload["true_label"] = true_label
        return self._write("part_released", payload, ts_ms=resolved_ts)
    def log_report_received(
        self,
        report: ResourceReport,
        *,
        report_age_s: float,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        m = report.resources
        return self._write(
            "report_received",
            {
                "node_id": report.node_id,
                "sequence": report.sequence,
                "cpu_pct": m.cpu_pct,
                "ram_pct": m.ram_pct,
                "bandwidth_mbps": m.bandwidth_mbps,
                "latency_ms": m.latency_ms,
                "queue_length": m.queue_length,
                "report_age_s": report_age_s,
            },
            ts_ms=ts_ms,
        )
    def log_ground_truth_observed(
        self,
        *,
        node_id: str,
        real_cpu_pct: float,
        real_ram_pct: float,
        real_bandwidth_mbps: float,
        real_latency_ms: float,
        claimed_cpu_pct: float | None = None,
        claimed_ram_pct: float | None = None,
        claimed_latency_ms: float | None = None,
        active_faults: list[str] | None = None,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        """Inspector-only ground-truth event; never exposed to the scheduler."""
        return self._write(
            "ground_truth_observed",
            {
                "inspector_only": True,
                "node_id": node_id,
                "real_cpu_pct": real_cpu_pct,
                "real_ram_pct": real_ram_pct,
                "real_bandwidth_mbps": real_bandwidth_mbps,
                "real_latency_ms": real_latency_ms,
                "claimed_cpu_pct": claimed_cpu_pct,
                "claimed_ram_pct": claimed_ram_pct,
                "claimed_latency_ms": claimed_latency_ms,
                "active_faults": active_faults or [],
            },
            ts_ms=ts_ms,
        )
    def log_reliability_updated(
        self,
        estimate: ReliabilityEstimate,
        *,
        ts_ms: int | None = None,
    ) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for resource, score in estimate.resources.items():
            records.append(
                self._write(
                    "reliability_updated",
                    {
                        "node_id": estimate.node_id,
                        "resource": resource,
                        "reliability": score.reliability,
                        "uncertainty": score.uncertainty,
                    },
                    ts_ms=ts_ms,
                )
            )
        return records
    def log_placement_decided(
        self,
        decision: PlacementDecision,
        *,
        candidate_breakdown: list[dict[str, Any]] | None = None,
        run_context: dict[str, Any] | None = None,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        """Log placement decision with per-candidate expected time, risk, objective, and lambda."""
        if candidate_breakdown is not None:
            candidates = candidate_breakdown
        else:
            candidates = []
            for c in decision.ranked_candidates:
                entry: dict[str, Any] = {
                    "node_id": c.node_id,
                    "objective": round(c.objective, 4),
                }
                if c.expected_latency_ms is not None:
                    entry["expected_time"] = round(c.expected_latency_ms, 2)
                if c.performance_cost is not None:
                    entry["cost"] = round(c.performance_cost, 4)
                if c.decision_risk is not None:
                    entry["risk"] = round(c.decision_risk, 4)
                candidates.append(entry)
        payload: dict[str, Any] = {
            "timestamp": decision.decision_timestamp,
            "photo_id": decision.task_id,
            "task_id": decision.task_id,
            "chosen_node": decision.selected_node,
            "candidates": candidates,
            "performance_cost": round(decision.performance_cost, 4),
            "decision_risk": round(decision.decision_risk, 4),
            "objective": round(decision.objective, 4),
            "lambda": decision.lambda_param,
            "reason_codes": decision.reason_codes,
        }
        if run_context:
            payload.update(run_context)
        return self._write("placement_decided", payload, ts_ms=ts_ms)
    def log_execution_finished(
        self,
        result: ExecutionResult,
        *,
        start_ms: int,
        finish_ms: int,
        verdict: str | None = None,
        blur_score: float | None = None,
        scratch_score: float | None = None,
        defective_pred: bool | None = None,
        anomaly_score: float | None = None,
        true_label: str | None = None,
        prediction_correct: bool | None = None,
        image_path: str | None = None,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        resolved_verdict = verdict or ("pass" if result.success else "fail")
        resolved_blur = (
            blur_score if blur_score is not None else result.actual.get("sharpness")
        )
        resolved_anomaly = (
            anomaly_score
            if anomaly_score is not None
            else result.actual.get("anomaly_score")
        )
        resolved_scratch = (
            scratch_score if scratch_score is not None else resolved_anomaly
        )
        raw_defective = result.actual.get("defective_pred")
        resolved_defective = (
            defective_pred
            if defective_pred is not None
            else (bool(raw_defective >= 0.5) if raw_defective is not None else None)
        )
        resolved_correct = prediction_correct
        if resolved_correct is None and true_label is not None and resolved_defective is not None:
            actual_defective = true_label.strip().lower() != "good"
            resolved_correct = resolved_defective == actual_defective
        payload: dict[str, Any] = {
            "photo_id": result.task_id,
            "node_id": result.node_id,
            "start_ms": start_ms,
            "finish_ms": finish_ms,
            "success": result.success,
            "verdict": resolved_verdict,
            "blur_score": resolved_blur,
            "scratch_score": resolved_scratch,
            "anomaly_score": resolved_anomaly,
            "defective_pred": resolved_defective,
        }
        if true_label is not None:
            payload["true_label"] = true_label
        if resolved_correct is not None:
            payload["prediction_correct"] = resolved_correct
        if image_path is not None:
            payload["image_path"] = image_path
        return self._write("execution_finished", payload, ts_ms=ts_ms)
    def log_feedback_applied(
        self,
        *,
        photo_id: str,
        node_id: str,
        predicted_time_ms: float,
        actual_time_ms: float,
        updated_trust: float | dict[str, float],
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        return self._write(
            "feedback_applied",
            {
                "photo_id": photo_id,
                "node_id": node_id,
                "predicted_time_ms": predicted_time_ms,
                "actual_time_ms": actual_time_ms,
                "error_ms": actual_time_ms - predicted_time_ms,
                "updated_trust": updated_trust,
            },
            ts_ms=ts_ms,
        )
    def log_fault_injected(
        self,
        *,
        node_id: str,
        fault_type: str,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        return self._write(
            "fault_injected",
            {"node_id": node_id, "fault_type": fault_type},
            ts_ms=ts_ms,
        )
    def log_fault_cleared(
        self,
        *,
        node_id: str,
        fault_type: str,
        ts_ms: int | None = None,
    ) -> dict[str, Any]:
        return self._write(
            "fault_cleared",
            {"node_id": node_id, "fault_type": fault_type},
            ts_ms=ts_ms,
        )
    def close(self) -> None:
        if not self._file.closed:
            self._file.close()
    def __enter__(self) -> Self:
        return self
    def __exit__(self, *_: object) -> None:
        self.close()
