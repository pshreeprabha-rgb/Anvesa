"""FastAPI Orchestrator service wrapping ReliabilityTracker, decide(), and EventLogger."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.common.event_logger import EventLogger, get_git_sha, ms_to_tracker_iso, now_ms
from src.common.schemas import (
    ExecutionResult,
    PlacementDecision,
    ReliabilityEstimate,
    ResourceReport,
    Task,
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
class OrchestratorState:
    """In-memory state holding the tracker, latest reports/estimates, and event logger."""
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
        deadline_ms = t0_ms + int(task.requirements.max_latency_ms)
        self.logger.log_part_released(
            photo_id=task.task_id,
            thumbnail_ref=thumbnail_ref,
            deadline_ms=deadline_ms,
            ts_ms=t0_ms,
        )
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
        return decision
    def ingest_result(
        self,
        result: ExecutionResult,
        start_ms: int | None = None,
        finish_ms: int | None = None,
    ) -> dict[str, float]:
        end_ms = finish_ms if finish_ms is not None else now_ms()
        actual_lat = result.actual.get("latency_ms", 0.0)
        begin_ms = (
            start_ms if start_ms is not None else max(0, end_ms - int(actual_lat))
        )
        self.tracker.process_execution_feedback(result)
        latest_rep_for_ml = self.latest_reports.get(result.node_id)
        if latest_rep_for_ml is not None and "latency_ms" in result.actual:
            # Update online latency predictor using latest report and a lightweight task proxy
            from src.common.schemas import TaskRequirements, TaskWeights
            proxy_task = Task(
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
                task=proxy_task,
                actual_latency_ms=float(result.actual["latency_ms"]),
            )
        self.node_trust_tracker.record_execution_outcome(
            node_id=result.node_id,
            success=result.success,
            actual_latency_ms=result.actual.get("latency_ms"),
        )
        self.logger.log_execution_finished(
            result,
            start_ms=begin_ms,
            finish_ms=end_ms,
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
        pred_lat = result.predicted.get("latency_ms", actual_lat)
        self.logger.log_feedback_applied(
            photo_id=result.task_id,
            node_id=result.node_id,
            predicted_time_ms=pred_lat,
            actual_time_ms=actual_lat,
            updated_trust=trust_map,
            ts_ms=end_ms,
        )
        return trust_map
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
def create_app(state: OrchestratorState | None = None) -> FastAPI:
    """Create and configure the Orchestrator FastAPI application."""
    app = FastAPI(title="ARRRO Orchestrator", version="0.1.0")
    app.state.orch = state or OrchestratorState(
        run_dir=os.getenv("ARRRO_RUN_DIR", "results/live"),
        policy=os.getenv("ARRRO_POLICY", "arrro"),
    )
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
        return {
            "policies": [{"name": p.value} for p in PolicyType]
        }
    @app.post("/results")
    def post_result(result: ExecutionResult) -> dict[str, Any]:
        orch: OrchestratorState = app.state.orch
        trust_map = orch.ingest_result(result)
        return {"status": "recorded", "updated_trust": trust_map}
    @app.post("/feedback")
    def post_feedback(result: ExecutionResult) -> dict[str, Any]:
        return post_result(result)
    @app.post("/dispatch")
    async def dispatch_task(req: DispatchRequest) -> dict[str, Any]:
        """Poll node /report endpoints, schedule task, execute via /run-task, and log feedback."""
        orch: OrchestratorState = app.state.orch
        t0_ms = now_ms()
        async with httpx.AsyncClient(timeout=10.0) as client:
            for node_id, base_url in req.node_urls.items():
                resp = await client.get(f"{base_url.rstrip('/')}/report")
                resp.raise_for_status()
                report = ResourceReport.model_validate(resp.json())
                if report.node_id != node_id:
                    report = report.model_copy(update={"node_id": node_id})
                orch.ingest_report(report)
            try:
                decision = orch.schedule_task(
                    req.task,
                    lambda_param=req.lambda_param,
                    thumbnail_ref=req.thumbnail_ref,
                    release_ms=t0_ms,
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            target_url = req.node_urls[decision.selected_node].rstrip("/")
            start_ms = now_ms()
            exec_resp = await client.post(
                f"{target_url}/run-task",
                json=req.task.model_dump(mode="json"),
            )
            exec_resp.raise_for_status()
            finish_ms = now_ms()
            exec_result = ExecutionResult.model_validate(exec_resp.json())
            trust_map = orch.ingest_result(
                exec_result, start_ms=start_ms, finish_ms=finish_ms
            )
        return {
            "decision": decision.model_dump(by_alias=True),
            "result": exec_result.model_dump(),
            "updated_trust": trust_map,
            "end_to_end_ms": finish_ms - t0_ms,
        }
    return app
app = create_app()