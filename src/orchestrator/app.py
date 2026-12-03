"""FastAPI Orchestrator service wrapping ReliabilityTracker, PolicyScheduler, and EventLogger."""
from __future__ import annotations

import asyncio
import csv
import json
import os
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.common.event_logger import EventLogger, get_git_sha, ms_to_tracker_iso, now_ms
from src.common.schemas import (
    ExecutionResult,
    PlacementDecision,
    ReliabilityEstimate,
    ResourceReport,
    Task,
    TaskRequirements,
    TaskWeights,
)
from src.reliability.tracker import ReliabilityTracker
from src.scheduler.node_trust import NodeLevelTrustTracker
from src.scheduler.policies import PolicyScheduler, PolicyType
from src.scheduler.predictor import OnlineLatencyPredictor


class ScheduleRequest(BaseModel):
    task: Task
    lambda_param: float = 2.0
    thumbnail_ref: str | None = None
class DispatchRequest(BaseModel):
    task: Task
    node_urls: dict[str, str] = Field(
        ..., description="Mapping of node_id -> base URL (e.g. http://node-a:8001)"
    )
    lambda_param: float = 2.0
    thumbnail_ref: str | None = None
class NodeFaultProxyRequest(BaseModel):
    node_url: str | None = None
    stale: bool = False
    stale_age_s: float = 45.0
    lie: bool = False
    overload: bool = False
    overload_delay_ms: float = 180.0
class OrchestratorState:
    """In-memory state holding the tracker, predictor, scheduler, and event logger."""
    def __init__(
        self,
        run_dir: str | Path = "results/live",
        policy: str = "arrro",
        lambda_param: float = 2.0,
        tracker_kwargs: dict[str, Any] | None = None,
    ) -> None:
        self.policy = policy
        self.lambda_param = lambda_param
        self.tracker = ReliabilityTracker(**(tracker_kwargs or {}))
        self.predictor = OnlineLatencyPredictor()
        self.node_trust_tracker = NodeLevelTrustTracker()
        self.policy_scheduler = PolicyScheduler(
            predictor=self.predictor,
            node_trust_tracker=self.node_trust_tracker,
        )
        self.latest_reports: dict[str, ResourceReport] = {}
        self.latest_estimates: dict[str, ReliabilityEstimate] = {}
        self.node_urls: dict[str, str] = {}
        self.node_fault_states: dict[str, dict[str, bool]] = {}
        self.task_metadata: dict[str, dict[str, str | None]] = {}
        self.logger = EventLogger(run_dir)
        self.logger.log_run_meta(
            policy=policy,
            seed=None,
            config={"mode": "orchestrator_service", "lambda_param": lambda_param},
            git_sha=get_git_sha(),
        )
    def ingest_report(
        self, report: ResourceReport, arrival_ms: int | None = None
    ) -> ReliabilityEstimate:
        ts_ms = arrival_ms if arrival_ms is not None else now_ms()
        tracker_iso = ms_to_tracker_iso(ts_ms)
        estimate = self.tracker.process_report(report, tracker_iso)
        self.latest_reports[report.node_id] = report
        self.latest_estimates[report.node_id] = estimate
        age_s = self._compute_report_age_s(report.resources.reported_at, ts_ms)
        self.logger.log_report_received(report, report_age_s=age_s, ts_ms=ts_ms)
        self.logger.log_reliability_updated(estimate, ts_ms=ts_ms)
        return estimate
    def schedule_task(
        self,
        task: Task,
        lambda_param: float | None = None,
        thumbnail_ref: str | None = None,
        release_ms: int | None = None,
    ) -> PlacementDecision:
        if not self.latest_reports:
            raise ValueError("No node reports available for scheduling")
        t0_ms = release_ms if release_ms is not None else now_ms()
        duration_ms = int(task.requirements.max_latency_ms)
        deadline_ms = t0_ms + duration_ms
        self.task_metadata[task.task_id] = {
            "image_path": task.image_path,
            "true_label": task.true_label,
            "task": task,
        }
        self.logger.log_part_released(
            photo_id=task.task_id,
            thumbnail_ref=thumbnail_ref or task.image_path,
            deadline_ms=deadline_ms,
            duration_ms=duration_ms,
            arrival_ms=t0_ms,
            image_path=task.image_path,
            true_label=task.true_label,
            ts_ms=t0_ms,
        )
        # Scheduler receives ONLY claimed reports and reliability estimates (never ground truth)
        reports = list(self.latest_reports.values())
        estimates = [self.latest_estimates[r.node_id] for r in reports]
        lam = lambda_param if lambda_param is not None else self.lambda_param
        decision_iso = ms_to_tracker_iso(t0_ms)
        decision = self.policy_scheduler.schedule(
            policy=self.policy,
            task=task,
            reports=reports,
            estimates=estimates,
            lambda_value=lam,
            decision_time=decision_iso,
            normalize_cost=True,
        )
        t1_ms = now_ms()
        self.logger.log_placement_decided(decision, ts_ms=t1_ms)
        chosen_id = decision.selected_node
        if chosen_id in self.latest_reports:
            try:
                self.task_metadata[task.task_id]["predicted_latency_ms"] = self.predictor.predict(
                    chosen_id, self.latest_reports[chosen_id], task
                )
            except (ValueError, KeyError):
                pass
        return decision
    def ingest_result(
        self,
        result: ExecutionResult,
        start_ms: int | None = None,
        finish_ms: int | None = None,
        image_path: str | None = None,
        true_label: str | None = None,
    ) -> dict[str, float]:
        end_ms = finish_ms if finish_ms is not None else now_ms()
        actual_lat = result.actual.get("latency_ms", 0.0)
        begin_ms = (
            start_ms if start_ms is not None else max(0, end_ms - int(actual_lat))
        )
        self.tracker.process_execution_feedback(result)
        meta = self.task_metadata.get(result.task_id, {})
        latest_rep_for_ml = self.latest_reports.get(result.node_id)
        if latest_rep_for_ml is not None and "latency_ms" in result.actual:
            scheduled_task = meta.get("task") or Task(
                task_id=result.task_id,
                task_type="image_inspection",
                arrival_time=result.started_at,
                requirements=TaskRequirements(
                    cpu_pct=result.predicted.get("cpu_pct", 25.0),
                    ram_pct=result.predicted.get("ram_pct", 20.0),
                    min_bandwidth_mbps=20.0,
                    max_latency_ms=100.0,
                ),
                weights=TaskWeights(cpu=0.3, ram=0.2, bandwidth=0.15, latency=0.35),
            )
            self.predictor.update(
                node_id=result.node_id,
                report=latest_rep_for_ml,
                task=scheduled_task,
                actual_latency_ms=float(result.actual["latency_ms"]),
            )
        self.node_trust_tracker.record_execution_outcome(
            node_id=result.node_id,
            success=result.success,
            actual_latency_ms=result.actual.get("latency_ms"),
        )
        resolved_image = image_path if image_path is not None else meta.get("image_path")
        resolved_label = true_label if true_label is not None else meta.get("true_label")
        self.logger.log_execution_finished(
            result,
            start_ms=begin_ms,
            finish_ms=end_ms,
            image_path=resolved_image,
            true_label=resolved_label,
            ts_ms=end_ms,
        )
        trust_map: dict[str, float] = {}
        latest_rep = self.latest_reports.get(result.node_id)
        if latest_rep is not None:
            refreshed = self.tracker.process_report(
                latest_rep, ms_to_tracker_iso(end_ms)
            )
            self.latest_estimates[result.node_id] = refreshed
            trust_map = {
                k: round(v.reliability, 4) for k, v in refreshed.resources.items()
            }
        pred_lat = (
            meta["predicted_latency_ms"]
            if meta.get("predicted_latency_ms") is not None
            else result.predicted.get("latency_ms", actual_lat)
        )
        self.logger.log_feedback_applied(
            photo_id=result.task_id,
            node_id=result.node_id,
            predicted_time_ms=pred_lat,
            actual_time_ms=actual_lat,
            updated_trust=trust_map,
            ts_ms=end_ms,
        )
        return trust_map
    def record_fault_transition(
        self, node_id: str, confirmed_faults: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Compare previous vs confirmed fault flags and emit fault_injected / fault_cleared."""
        prev = self.node_fault_states.get(
            node_id, {"stale": False, "lie": False, "overload": False}
        )
        curr = {
            "stale": bool(confirmed_faults.get("stale", False)),
            "lie": bool(confirmed_faults.get("lie", False)),
            "overload": bool(confirmed_faults.get("overload", False)),
        }
        emitted: list[dict[str, Any]] = []
        for fault_type in ("stale", "lie", "overload"):
            if not prev[fault_type] and curr[fault_type]:
                emitted.append(
                    self.logger.log_fault_injected(node_id=node_id, fault_type=fault_type)
                )
            elif prev[fault_type] and not curr[fault_type]:
                emitted.append(
                    self.logger.log_fault_cleared(node_id=node_id, fault_type=fault_type)
                )
        self.node_fault_states[node_id] = curr
        return emitted
    def get_nodes_status(self, include_inspector: bool = False) -> list[dict[str, Any]]:
        """Return per-node trust, uncertainty, and claimed metrics (ground-truth faults only if include_inspector=True)."""
        node_ids = sorted(
            set(self.latest_reports.keys())
            | set(self.latest_estimates.keys())
            | set(self.node_urls.keys())
        )
        rows: list[dict[str, Any]] = []
        for nid in node_ids:
            rep = self.latest_reports.get(nid)
            est = self.latest_estimates.get(nid)
            faults_map = self.node_fault_states.get(
                nid, {"stale": False, "lie": False, "overload": False}
            )
            active_faults = [k for k, v in faults_map.items() if v]
            trust_by_res: dict[str, float] = {}
            unc_by_res: dict[str, float] = {}
            if est is not None:
                for res_name, score in est.resources.items():
                    trust_by_res[res_name] = round(float(score.reliability), 4)
                    unc_by_res[res_name] = round(float(score.uncertainty), 4)
            mean_trust = (
                round(sum(trust_by_res.values()) / len(trust_by_res), 4)
                if trust_by_res
                else 0.5
            )
            mean_unc = (
                round(sum(unc_by_res.values()) / len(unc_by_res), 4)
                if unc_by_res
                else 1.0
            )
            rows.append(
                {
                    "node_id": nid,
                    "node_url": self.node_urls.get(nid),
                    "mean_trust": mean_trust,
                    "mean_uncertainty": mean_unc,
                    "trust": trust_by_res,
                    "uncertainty": unc_by_res,
                    **({"active_faults": active_faults} if include_inspector else {}),
                    "claimed": rep.resources.model_dump() if rep is not None else None,
                    "sequence": rep.sequence if rep is not None else None,
                }
            )
        return rows
    def reset(
        self,
        policy: str | None = None,
        lambda_param: float | None = None,
        clear_log: bool = True,
        run_dir: str | Path | None = None,
    ) -> None:
        """Reset tracker, predictor, caches, and optionally truncate events.jsonl for a fresh run."""
        if policy is not None:
            self.policy = policy
        if lambda_param is not None:
            self.lambda_param = lambda_param
        self.tracker = ReliabilityTracker()
        self.predictor = OnlineLatencyPredictor()
        self.node_trust_tracker = NodeLevelTrustTracker()
        self.policy_scheduler = PolicyScheduler(
            predictor=self.predictor,
            node_trust_tracker=self.node_trust_tracker,
        )
        self.latest_reports.clear()
        self.latest_estimates.clear()
        self.node_fault_states.clear()
        self.task_metadata.clear()
        target_dir = Path(run_dir) if run_dir is not None else self.logger.run_dir
        if clear_log:
            self.logger.close()
            target_log = target_dir / "events.jsonl"
            if target_log.exists():
                target_log.unlink()
            self.logger = EventLogger(target_dir)
        self.logger.log_run_meta(
            policy=self.policy,
            seed=None,
            config={"mode": "orchestrator_service", "lambda_param": self.lambda_param},
            git_sha=get_git_sha(),
        )
    @staticmethod
    def _compute_report_age_s(reported_at: str, now_epoch_ms: int) -> float:
        try:
            rep_dt = datetime.fromisoformat(reported_at.replace("Z", "+00:00"))
            if rep_dt.tzinfo is None:
                rep_dt = rep_dt.replace(tzinfo=timezone.utc)
            now_dt = datetime.fromtimestamp(now_epoch_ms / 1000.0, tz=timezone.utc)
            return round(max(0.0, (now_dt - rep_dt).total_seconds()), 3)
        except ValueError:
            return 0.0
def _resolve_image_file(image_id: str, data_dir: Path) -> Path | None:
    """Resolve an image_id (e.g. '000') or relative path via manifest.csv or direct path."""
    direct = (data_dir / image_id).resolve()
    if data_dir.resolve() in direct.parents and direct.is_file():
        return direct
    manifest_path = data_dir / "manifest.csv"
    if manifest_path.exists():
        with manifest_path.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if row.get("image_id") == image_id or row.get("filename") == image_id:
                    rel = row.get("source_path", "")
                    if rel:
                        candidate = (data_dir / rel).resolve()
                        if data_dir.resolve() in candidate.parents and candidate.is_file():
                            return candidate
    return None
class FaultScheduleItem(BaseModel):
    at_seq: int = Field(..., ge=1, description="Trigger fault change before this 1-based task sequence")
    node_id: str
    stale: bool = False
    stale_age_s: float = 45.0
    lie: bool = False
    overload: bool = False
    overload_delay_ms: float = 180.0
class ExperimentStartRequest(BaseModel):
    policy: str | None = None
    lambda_param: float = 2.0
    count: int = Field(default=40, ge=1, le=1000)
    interval_s: float = Field(default=0.5, ge=0.0, le=60.0)
    seed: int = 42
    node_urls: dict[str, str] = Field(
        default_factory=lambda: {
            "node-a": "http://node-a:8001",
            "node-b": "http://node-b:8002",
            "node-c": "http://node-c:8003",
            "node-d": "http://node-d:8004",
        }
    )
    fault_schedule: list[FaultScheduleItem] = Field(default_factory=list)
    reset_before_start: bool = True
class ExperimentController:
    """Manages background conveyor belt execution with start/pause/resume/reset lifecycle."""
    def __init__(self, orch: OrchestratorState) -> None:
        self.orch = orch
        self.status: str = "idle"  # idle | running | paused | completed | error
        self.total_tasks: int = 0
        self.completed_tasks: int = 0
        self.passed_tasks: int = 0
        self.failed_tasks: int = 0
        self.last_error: str | None = None
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._task: asyncio.Task[None] | None = None
    def snapshot(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "policy": self.orch.policy,
            "lambda_param": self.orch.lambda_param,
            "total_tasks": self.total_tasks,
            "completed_tasks": self.completed_tasks,
            "passed_tasks": self.passed_tasks,
            "failed_tasks": self.failed_tasks,
            "last_error": self.last_error,
        }
    async def start(self, req: ExperimentStartRequest) -> dict[str, Any]:
        if self.status in ("running", "paused") and self._task and not self._task.done():
            raise HTTPException(
                status_code=409,
                detail=f"Experiment already {self.status}; call /experiment/reset first.",
            )
        if req.reset_before_start:
            self.orch.reset(
                policy=req.policy or self.orch.policy,
                lambda_param=req.lambda_param,
                clear_log=True,
            )
        elif req.policy is not None:
            self.orch.policy = req.policy
        self.total_tasks = req.count
        self.completed_tasks = 0
        self.passed_tasks = 0
        self.failed_tasks = 0
        self.last_error = None
        self.status = "running"
        self._pause_event.set()
        self._task = asyncio.create_task(self._run_loop(req))
        return self.snapshot()
    def pause(self) -> dict[str, Any]:
        if self.status != "running":
            raise HTTPException(status_code=409, detail=f"Cannot pause from state '{self.status}'.")
        self._pause_event.clear()
        self.status = "paused"
        return self.snapshot()
    def resume(self) -> dict[str, Any]:
        if self.status != "paused":
            raise HTTPException(status_code=409, detail=f"Cannot resume from state '{self.status}'.")
        self.status = "running"
        self._pause_event.set()
        return self.snapshot()
    async def reset(self, policy: str | None = None) -> dict[str, Any]:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self._pause_event.set()
        self.orch.reset(policy=policy, clear_log=True)
        self.status = "idle"
        self.total_tasks = 0
        self.completed_tasks = 0
        self.passed_tasks = 0
        self.failed_tasks = 0
        self.last_error = None
        return self.snapshot()
    async def _run_loop(self, req: ExperimentStartRequest) -> None:
        from scripts.run_belt import build_trace_from_manifest, load_manifest
        try:
            data_dir = Path(os.getenv("DATA_DIR", "data/photos"))
            rows = load_manifest(data_dir / "manifest.csv")
            trace = build_trace_from_manifest(
                rows, count=req.count, interval_s=req.interval_s, seed=req.seed
            )
            schedule_by_seq: dict[int, list[FaultScheduleItem]] = {}
            for item in req.fault_schedule:
                schedule_by_seq.setdefault(item.at_seq, []).append(item)
            async with httpx.AsyncClient(timeout=15.0) as client:
                for item in trace:
                    await self._pause_event.wait()
                    seq = int(item["seq"])
                    for f_item in schedule_by_seq.get(seq, []):
                        base = req.node_urls.get(f_item.node_id)
                        if base:
                            resp = await client.post(
                                f"{base.rstrip('/')}/faults",
                                json={
                                    "stale": f_item.stale,
                                    "stale_age_s": f_item.stale_age_s,
                                    "lie": f_item.lie,
                                    "overload": f_item.overload,
                                    "overload_delay_ms": f_item.overload_delay_ms,
                                },
                            )
                            resp.raise_for_status()
                            self.orch.record_fault_transition(f_item.node_id, resp.json())
                    if seq > 1 and req.interval_s > 0:
                        await asyncio.sleep(req.interval_s)
                        await self._pause_event.wait()
                    arrival_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                    task_obj = Task(
                        task_id=item["task_id"],
                        task_type="image_inspection",
                        arrival_time=arrival_iso,
                        requirements=TaskRequirements(**item["requirements"]),
                        weights=TaskWeights(**item["weights"]),
                        image_path=item["image_path"],
                        true_label=item.get("label", "good"),
                    )
                    outcome = await _execute_single_dispatch(
                        client=client,
                        orch=self.orch,
                        task=task_obj,
                        node_urls=req.node_urls,
                        lambda_param=req.lambda_param,
                        thumbnail_ref=item["image_path"],
                    )
                    self.completed_tasks += 1
                    if outcome["result"]["success"]:
                        self.passed_tasks += 1
                    else:
                        self.failed_tasks += 1
            self.status = "completed"
        except asyncio.CancelledError:
            raise
        except (httpx.HTTPError, OSError, ValueError, RuntimeError) as exc:
            self.last_error = str(exc)
            self.status = "error"
    async def run_comparison(
        self,
        *,
        comparison_id: str,
        base_dir: Path,
        count: int,
        interval_s: float,
        seed: int,
        lambda_param: float,
        node_urls: dict[str, str],
        fault_schedule: list[FaultScheduleItem],
        policies: list[str],
    ) -> dict[str, Any]:
        """Run greedy and arrro back-to-back on identical seed & fault_schedule."""
        if self.status in ("running", "paused") and self._task and not self._task.done():
            raise HTTPException(
                status_code=409,
                detail=f"Experiment currently {self.status}; reset before running comparison.",
            )
        comp_dir = base_dir / "comparisons" / comparison_id
        comp_dir.mkdir(parents=True, exist_ok=True)
        default_run_dir = self.orch.logger.run_dir
        policy_results: dict[str, Any] = {}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                for pol in policies:
                    for base_url in node_urls.values():
                        try:
                            await client.post(
                                f"{base_url.rstrip('/')}/faults",
                                json={"stale": False, "lie": False, "overload": False},
                            )
                        except httpx.HTTPError:
                            pass
                    pol_dir = comp_dir / pol
                    self.orch.reset(
                        policy=pol,
                        lambda_param=lambda_param,
                        clear_log=True,
                        run_dir=pol_dir,
                    )
                    req = ExperimentStartRequest(
                        policy=pol,
                        lambda_param=lambda_param,
                        count=count,
                        interval_s=interval_s,
                        seed=seed,
                        node_urls=node_urls,
                        fault_schedule=fault_schedule,
                        reset_before_start=False,
                    )
                    self.total_tasks = count
                    self.completed_tasks = 0
                    self.passed_tasks = 0
                    self.failed_tasks = 0
                    self.last_error = None
                    self.status = "running"
                    self._pause_event.set()
                    await self._run_loop(req)
                    latencies: list[float] = []
                    selections: dict[str, int] = {}
                    ev_path = pol_dir / "events.jsonl"
                    if ev_path.exists():
                        for line in ev_path.read_text(encoding="utf-8").splitlines():
                            if not line.strip():
                                continue
                            rec = json.loads(line)
                            if rec.get("event") == "placement_decided":
                                cn = rec.get("chosen_node", "unknown")
                                selections[cn] = selections.get(cn, 0) + 1
                            elif rec.get("event") == "feedback_applied":
                                latencies.append(float(rec.get("actual_time_ms", 0.0)))
                    avg_lat = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
                    comp_pct = round((self.passed_tasks / max(1, count)) * 100.0, 2)
                    policy_results[pol] = {
                        "policy": pol,
                        "total_tasks": count,
                        "passed_tasks": self.passed_tasks,
                        "failed_tasks": self.failed_tasks,
                        "completion_rate_pct": comp_pct,
                        "avg_latency_ms": avg_lat,
                        "node_selections": selections,
                        "events_path": str(ev_path),
                    }
        finally:
            self.orch.policy = "arrro"
            self.orch.logger.close()
            self.orch.logger = EventLogger(default_run_dir)
            self.status = "idle"
        summary = {
            "comparison_id": comparison_id,
            "execution_mode": "sequential_replay",
            "seed": seed,
            "count": count,
            "interval_s": interval_s,
            "lambda_param": lambda_param,
            "fault_schedule": [f.model_dump() for f in fault_schedule],
            "policies": policy_results,
        }
        (comp_dir / "comparison.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        return summary
async def _execute_single_dispatch(
    *,
    client: httpx.AsyncClient,
    orch: OrchestratorState,
    task: Task,
    node_urls: dict[str, str],
    lambda_param: float,
    thumbnail_ref: str | None = None,
) -> dict[str, Any]:
    t0_ms = now_ms()
    orch.node_urls.update({k: v.rstrip("/") for k, v in node_urls.items()})
    for node_id, base_url in node_urls.items():
        resp = await client.get(f"{base_url.rstrip('/')}/report")
        resp.raise_for_status()
        report = ResourceReport.model_validate(resp.json())
        if report.node_id != node_id:
            report = report.model_copy(update={"node_id": node_id})
        orch.ingest_report(report)
    try:
        decision = orch.schedule_task(
            task,
            lambda_param=lambda_param,
            thumbnail_ref=thumbnail_ref,
            release_ms=t0_ms,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    for node_id, base_url in node_urls.items():
        try:
            insp_resp = await client.get(f"{base_url.rstrip('/')}/inspect")
            if insp_resp.status_code == 200:
                gt = insp_resp.json()
                claimed = orch.latest_reports.get(node_id)
                orch.logger.log_ground_truth_observed(
                    node_id=node_id,
                    real_cpu_pct=float(gt["real_cpu_pct"]),
                    real_ram_pct=float(gt["real_ram_pct"]),
                    real_bandwidth_mbps=float(gt["real_bandwidth_mbps"]),
                    real_latency_ms=float(gt["real_latency_ms"]),
                    claimed_cpu_pct=claimed.resources.cpu_pct if claimed else None,
                    claimed_ram_pct=claimed.resources.ram_pct if claimed else None,
                    claimed_latency_ms=claimed.resources.latency_ms if claimed else None,
                    active_faults=gt.get("active_faults", []),
                )
        except httpx.HTTPError:
            pass
    target_url = node_urls[decision.selected_node].rstrip("/")
    start_ms = now_ms()
    exec_resp = await client.post(
        f"{target_url}/run-task",
        json=task.model_dump(mode="json"),
    )
    exec_resp.raise_for_status()
    finish_ms = now_ms()
    exec_result = ExecutionResult.model_validate(exec_resp.json())
    trust_map = orch.ingest_result(
        exec_result,
        start_ms=start_ms,
        finish_ms=finish_ms,
        image_path=task.image_path,
        true_label=task.true_label,
    )
    return {
        "decision": decision.model_dump(by_alias=True),
        "result": exec_result.model_dump(),
        "updated_trust": trust_map,
        "end_to_end_ms": finish_ms - t0_ms,
    }
def create_app(state: OrchestratorState | None = None) -> FastAPI:
    """Create and configure the Orchestrator FastAPI application."""
    app = FastAPI(title="ARRRO Orchestrator", version="0.2.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.orch = state or OrchestratorState(
        run_dir=os.getenv("ARRRO_RUN_DIR", "results/live"),
        policy=os.getenv("ARRRO_POLICY", "arrro"),
    )
    app.state.experiment = ExperimentController(app.state.orch)
    @app.get("/experiment/status")
    def experiment_status() -> dict[str, Any]:
        return app.state.experiment.snapshot()
    @app.post("/experiment/start")
    async def experiment_start(req: ExperimentStartRequest) -> dict[str, Any]:
        return await app.state.experiment.start(req)
    @app.post("/experiment/pause")
    def experiment_pause() -> dict[str, Any]:
        return app.state.experiment.pause()
    @app.post("/experiment/resume")
    def experiment_resume() -> dict[str, Any]:
        return app.state.experiment.resume()
    @app.post("/experiment/reset")
    async def experiment_reset(policy: str | None = None) -> dict[str, Any]:
        return await app.state.experiment.reset(policy=policy)
    @app.get("/nodes/status")
    def nodes_status(
        include_inspector: bool = Query(
            default=False,
            description="Include ground-truth active_faults (Inspector view only; never use in Scheduler view).",
        ),
    ) -> dict[str, Any]:
        orch: OrchestratorState = app.state.orch
        return {
            "policy": orch.policy,
            "nodes": orch.get_nodes_status(include_inspector=include_inspector),
        }
    @app.post("/experiment/compare")
    async def experiment_compare(req: ExperimentStartRequest) -> dict[str, Any]:
        """Run greedy and arrro back-to-back on identical seed & fault_schedule."""
        comp_id = f"cmp-{now_ms()}"
        base_dir = Path(os.getenv("ARRRO_RUN_DIR", "results/live")).parent
        return await app.state.experiment.run_comparison(
            comparison_id=comp_id,
            base_dir=base_dir,
            count=req.count,
            interval_s=req.interval_s,
            seed=req.seed,
            lambda_param=req.lambda_param,
            node_urls=req.node_urls,
            fault_schedule=req.fault_schedule,
            policies=["greedy", "arrro"],
        )
    @app.get("/comparisons")
    def list_comparisons() -> dict[str, Any]:
        base_dir = Path(os.getenv("ARRRO_RUN_DIR", "results/live")).parent / "comparisons"
        if not base_dir.exists():
            return {"comparisons": []}
        items: list[dict[str, Any]] = []
        for p in sorted(base_dir.glob("*/comparison.json"), reverse=True):
            items.append(json.loads(p.read_text(encoding="utf-8")))
        return {"comparisons": items}
    @app.get("/comparisons/{comparison_id}")
    def get_comparison(comparison_id: str) -> dict[str, Any]:
        base_dir = Path(os.getenv("ARRRO_RUN_DIR", "results/live")).parent / "comparisons"
        comp_file = (base_dir / comparison_id / "comparison.json").resolve()
        if base_dir.resolve() not in comp_file.parents or not comp_file.exists():
            raise HTTPException(status_code=404, detail=f"Comparison '{comparison_id}' not found.")
        return json.loads(comp_file.read_text(encoding="utf-8"))
    @app.get("/comparisons/{comparison_id}/{policy_name}/events")
    def get_comparison_events(comparison_id: str, policy_name: str) -> dict[str, Any]:
        base_dir = Path(os.getenv("ARRRO_RUN_DIR", "results/live")).parent / "comparisons"
        ev_file = (base_dir / comparison_id / policy_name / "events.jsonl").resolve()
        if base_dir.resolve() not in ev_file.parents or not ev_file.exists():
            raise HTTPException(status_code=404, detail="Comparison events not found.")
        events = [
            json.loads(line)
            for line in ev_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        return {"comparison_id": comparison_id, "policy": policy_name, "events": events}
    @app.get("/stats/verdict")
    def stats_verdict(
        tasks_path: str = Query(
            default="results/faults/tasks.csv",
            description="Path to per-task evaluation CSV (default: results/faults/tasks.csv).",
        ),
        scenario: str | None = Query(
            default=None,
            description="Optional fault_scenario filter (e.g. normal, node_c_lie).",
        ),
        metric: str = Query(default="completion_rate"),
    ) -> dict[str, Any]:
        import pandas as pd

        from src.dashboard.stats import compute_tasks_csv_verdict
        path = Path(tasks_path)
        if not path.exists() or not path.is_file():
            res = compute_tasks_csv_verdict(pd.DataFrame(), scenario=scenario, metric=metric)
            res["tasks_path"] = str(path)
            return res
        df = pd.read_csv(path)
        res = compute_tasks_csv_verdict(df, scenario=scenario, metric=metric)
        res["tasks_path"] = str(path)
        return res

    @app.get("/health")
    def health() -> dict[str, Any]:
        orch: OrchestratorState = app.state.orch
        return {
            "status": "ok",
            "policy": orch.policy,
            "known_nodes": sorted(orch.latest_reports.keys()),
        }
    @app.post("/reports", response_model=ReliabilityEstimate)
    def post_report(report: ResourceReport) -> ReliabilityEstimate:
        orch: OrchestratorState = app.state.orch
        return orch.ingest_report(report)
    @app.post("/schedule", response_model=PlacementDecision)
    def post_schedule(req: ScheduleRequest) -> PlacementDecision:
        orch: OrchestratorState = app.state.orch
        try:
            return orch.schedule_task(
                req.task,
                lambda_param=req.lambda_param,
                thumbnail_ref=req.thumbnail_ref,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    @app.get("/policies")
    def list_policies() -> dict[str, list[dict[str, str]]]:
        return {"policies": [{"name": p.value} for p in PolicyType]}
    @app.post("/results")
    def post_result(result: ExecutionResult) -> dict[str, Any]:
        orch: OrchestratorState = app.state.orch
        trust_map = orch.ingest_result(result)
        return {"status": "recorded", "updated_trust": trust_map}
    @app.post("/feedback")
    def post_feedback(result: ExecutionResult) -> dict[str, Any]:
        return post_result(result)
    @app.post("/nodes/{node_id}/faults")
    async def proxy_node_faults(
        node_id: str, req: NodeFaultProxyRequest
    ) -> dict[str, Any]:
        """Forward fault switch updates to a node agent and log fault_injected/cleared after confirmation."""
        orch: OrchestratorState = app.state.orch
        base_url = req.node_url or orch.node_urls.get(node_id)
        if not base_url:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown node_id '{node_id}'; supply node_url in request body.",
            )
        orch.node_urls[node_id] = base_url.rstrip("/")
        fault_payload = {
            "stale": req.stale,
            "stale_age_s": req.stale_age_s,
            "lie": req.lie,
            "overload": req.overload,
            "overload_delay_ms": req.overload_delay_ms,
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{base_url.rstrip('/')}/faults", json=fault_payload
            )
            resp.raise_for_status()
            confirmed = resp.json()
        emitted = orch.record_fault_transition(node_id, confirmed)
        return {
            "node_id": node_id,
            "confirmed_faults": confirmed,
            "emitted_events": emitted,
        }
    @app.get("/image/{image_id:path}")
    def get_image(image_id: str) -> FileResponse:
        """Serve an MVTec image by image_id (e.g. '000') or relative path."""
        data_dir = Path(os.getenv("DATA_DIR", "data/photos"))
        resolved = _resolve_image_file(image_id, data_dir)
        if resolved is None:
            raise HTTPException(
                status_code=404,
                detail=f"Image '{image_id}' not found under {data_dir}.",
            )
        return FileResponse(resolved, media_type="image/png")
    @app.get("/events")
    def get_events(
        since: int | None = Query(default=None, description="Return events with ts_ms > since"),
        offset: int = Query(default=0, ge=0, description="Line offset in events.jsonl"),
        limit: int = Query(default=500, ge=1, le=5000),
    ) -> dict[str, Any]:
        """Return historical or incremental events from events.jsonl."""
        orch: OrchestratorState = app.state.orch
        log_path = orch.logger.log_path
        if not log_path.exists():
            return {"events": [], "next_offset": 0}
        events: list[dict[str, Any]] = []
        current_line = 0
        with log_path.open("r", encoding="utf-8") as f:
            for line in f:
                if current_line < offset:
                    current_line += 1
                    continue
                current_line += 1
                stripped = line.strip()
                if not stripped:
                    continue
                rec = json.loads(stripped)
                if since is not None and int(rec.get("ts_ms", 0)) <= since:
                    continue
                events.append(rec)
                if len(events) >= limit:
                    break
        return {"events": events, "next_offset": current_line}
    @app.get("/events/stream")
    async def stream_events(
        from_start: bool = Query(default=True, description="Replay existing lines before tailing"),
    ) -> StreamingResponse:
        """Server-Sent Events (SSE) stream tailing events.jsonl in real time."""
        orch: OrchestratorState = app.state.orch
        log_path = orch.logger.log_path
        async def event_generator() -> AsyncIterator[str]:
            pos = 0
            if log_path.exists() and not from_start:
                pos = log_path.stat().st_size
            while True:
                if log_path.exists():
                    with log_path.open("r", encoding="utf-8") as f:
                        f.seek(pos)
                        lines = f.readlines()
                        pos = f.tell()
                    for line in lines:
                        stripped = line.strip()
                        if stripped:
                            yield f"data: {stripped}\n\n"
                yield ": keepalive\n\n"
                await asyncio.sleep(0.25)
        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )
    @app.post("/dispatch")
    async def dispatch_task(req: DispatchRequest) -> dict[str, Any]:
        """Poll node /report, schedule task, log inspector ground truth, run task, and log feedback."""
        orch: OrchestratorState = app.state.orch
        async with httpx.AsyncClient(timeout=10.0) as client:
            return await _execute_single_dispatch(
                client=client,
                orch=orch,
                task=req.task,
                node_urls=req.node_urls,
                lambda_param=req.lambda_param,
                thumbnail_ref=req.thumbnail_ref,
            )
    return app
app = create_app()
