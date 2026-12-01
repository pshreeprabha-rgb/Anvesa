"""Bayesian Beta Reliability & Uncertainty Tracker with Exponential Forgetting."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from src.common.schemas import ReliabilityEstimate, ResourceReliability
from src.reliability.signals import (
    calculate_cross_resource_inconsistency,
    calculate_prediction_error,
    calculate_staleness,
    calculate_temporal_instability,
    clamp01,
)

RESOURCE_KEY_MAP: dict[str, str] = {
    "cpu_pct": "cpu",
    "cpu": "cpu",
    "ram_pct": "ram",
    "ram": "ram",
    "bandwidth_mbps": "bandwidth",
    "bandwidth": "bandwidth",
    "latency_ms": "latency",
    "latency": "latency",
    "queue_length": "queue_length",
}

CANONICAL_RESOURCES: tuple[str, ...] = ("cpu", "ram", "bandwidth", "latency", "queue_length")


@dataclass
class _BetaState:
    alpha: float
    beta: float
    displayed_reliability: float
    last_sequence: int = -1
    last_update_time: float | None = None
    value_history: deque[float] = field(default_factory=lambda: deque(maxlen=10))
    error_history: deque[float] = field(default_factory=lambda: deque(maxlen=5))
    latest_signals: dict[str, float] = field(
        default_factory=lambda: {
            "staleness": 0.0,
            "history_error": 0.0,
            "temporal_instability": 0.0,
            "cross_resource_inconsistency": 0.0,
        }
    )


def _to_whole_second(ts: Any) -> float | None:
    """Parse ISO string or numeric timestamp and truncate to whole seconds."""
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return float(int(ts))
    if isinstance(ts, datetime):
        return float(int(ts.timestamp()))
    if isinstance(ts, str):
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return float(int(dt.timestamp()))
        except ValueError:
            return None
    return None


def _to_iso_whole_second(epoch_sec: float | None) -> str:
    """Format whole-second epoch float into an ISO-8601 UTC string."""
    sec = 0 if epoch_sec is None else int(epoch_sec)
    return datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class ReliabilityTracker:
    """Per-node, per-resource Bayesian Beta tracker with exponential forgetting."""

    def __init__(
        self,
        config: dict[str, Any] | str | Path | None = None,
        use_feedback: bool = True,
        constant_reliability: bool = False,
    ) -> None:
        self.cfg = self._load_config(config)
        self.use_feedback = use_feedback
        self.constant_reliability = constant_reliability

        prior_cfg = self.cfg.get("prior", {})
        self.alpha_0 = float(prior_cfg.get("alpha_0", 1.0))
        self.beta_0 = float(prior_cfg.get("beta_0", 1.0))

        forget_cfg = self.cfg.get("forgetting", {})
        self.rho = float(forget_cfg.get("rho", 0.88))
        self.time_decay_tau_s = float(forget_cfg.get("time_decay_tau_s", 10.0))

        sig_cfg = self.cfg.get("signals", {})
        self.max_staleness_s = float(sig_cfg.get("max_staleness_s", 4.0))
        self.history_window = int(sig_cfg.get("history_window", 10))
        self.feedback_window = int(sig_cfg.get("feedback_window", 5))
        self.latency_tolerance = float(sig_cfg.get("latency_tolerance", 0.20))

        w_cfg = self.cfg.get("observation_weights", {})
        self.w_error = float(w_cfg.get("error", 0.45))
        self.w_inconsistency = float(w_cfg.get("inconsistency", 0.25))
        self.w_staleness = float(w_cfg.get("staleness", 0.20))
        self.w_instability = float(w_cfg.get("instability", 0.10))

        u_cfg = self.cfg.get("uncertainty", {})
        self.w_vac = float(u_cfg.get("vacuity_weight", 0.65))
        self.w_std = float(u_cfg.get("std_weight", 0.35))
        self.w_sig = float(u_cfg.get("signal_weight", 0.35))

        b_cfg = self.cfg.get("bounds", {})
        self.max_drop_step = float(b_cfg.get("max_drop_step", 0.15))
        self.max_recover_step = float(b_cfg.get("max_recover_step", 0.06))
        self.const_rel = float(b_cfg.get("constant_reliability_value", 0.80))
        self.const_unc = float(b_cfg.get("constant_uncertainty_value", 0.20))

        self._states: dict[str, dict[str, _BetaState]] = {}

    @staticmethod
    def _load_config(config: dict[str, Any] | str | Path | None) -> dict[str, Any]:
        if isinstance(config, dict):
            return config
        path = Path(config) if config is not None else Path("configs/defaults/reliability.yaml")
        if path.exists():
            with path.open("r", encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}
        return {}

    def _new_state(self) -> _BetaState:
        init_r = self.alpha_0 / (self.alpha_0 + self.beta_0)
        return _BetaState(
            alpha=self.alpha_0,
            beta=self.beta_0,
            displayed_reliability=init_r,
            value_history=deque(maxlen=self.history_window),
            error_history=deque(maxlen=self.feedback_window),
        )

    def _ensure_node(self, node_id: str) -> dict[str, _BetaState]:
        if node_id not in self._states:
            self._states[node_id] = {res: self._new_state() for res in CANONICAL_RESOURCES}
        return self._states[node_id]

    def _apply_forgetting(self, state: _BetaState, current_time: float | None = None) -> None:
        """Exponential forgetting toward prior so repaired nodes recover and silent nodes decay."""
        effective_rho = self.rho
        if (
            current_time is not None
            and state.last_update_time is not None
            and self.time_decay_tau_s > 0.0
        ):
            dt = max(0.0, current_time - state.last_update_time)
            if dt > self.max_staleness_s:
                steps = dt / self.time_decay_tau_s
                effective_rho = self.rho ** max(1.0, steps)

        state.alpha = effective_rho * state.alpha + (1.0 - effective_rho) * self.alpha_0
        state.beta = effective_rho * state.beta + (1.0 - effective_rho) * self.beta_0

    def _step_displayed_reliability(self, state: _BetaState) -> None:
        """Advance displayed reliability toward Beta posterior mean within per-step bounds."""
        total = state.alpha + state.beta
        raw_mean = clamp01(state.alpha / total)
        delta = raw_mean - state.displayed_reliability
        if delta < 0.0:
            step = max(delta, -self.max_drop_step)
        else:
            step = min(delta, self.max_recover_step)
        state.displayed_reliability = clamp01(state.displayed_reliability + step)

    def _compute_posterior_metrics(self, state: _BetaState) -> tuple[float, float]:
        """Compute bounded reliability R and Beta posterior uncertainty U in [0, 1]."""
        if self.constant_reliability:
            return self.const_rel, self.const_unc

        total = state.alpha + state.beta
        prior_strength = self.alpha_0 + self.beta_0
        vacuity = clamp01(prior_strength / total)
        variance = (state.alpha * state.beta) / ((total**2) * (total + 1.0))
        std_dev = math.sqrt(max(0.0, variance))
        peak_signal = max(
            state.latest_signals.get("staleness", 0.0),
            state.latest_signals.get("temporal_instability", 0.0),
            state.latest_signals.get("cross_resource_inconsistency", 0.0),
            state.latest_signals.get("history_error", 0.0),
        )
        uncertainty = clamp01(
            self.w_vac * vacuity + self.w_std * (2.0 * std_dev) + self.w_sig * peak_signal
        )
        return state.displayed_reliability, uncertainty

    def process_report(
        self,
        report: Any,
        current_time: Any = None,
    ) -> ReliabilityEstimate:
        """Ingest a ResourceReport (with whole-second ISO or numeric timestamp)."""
        node_id = str(_get_field(report, "node_id", "unknown"))
        sequence = int(_get_field(report, "sequence", 0))
        raw_resources = _get_field(report, "resources", {}) or {}
        if not isinstance(raw_resources, dict):
            raw_resources = (
                raw_resources.model_dump()
                if hasattr(raw_resources, "model_dump")
                else vars(raw_resources)
            )

        rep_ts = _to_whole_second(
            raw_resources.get("reported_at", _get_field(report, "timestamp", None))
        )
        now_ts = _to_whole_second(current_time) if current_time is not None else rep_ts

        node_states = self._ensure_node(node_id)
        inconsistency = calculate_cross_resource_inconsistency(raw_resources)
        staleness = calculate_staleness(now_ts, rep_ts, self.max_staleness_s)

        for raw_key, raw_val in raw_resources.items():
            canon_key = RESOURCE_KEY_MAP.get(raw_key)
            if canon_key is None or raw_val is None:
                continue
            val = float(raw_val)
            if math.isnan(val):
                continue

            state = node_states[canon_key]
            if sequence < state.last_sequence and state.last_sequence >= 0:
                continue

            state.value_history.append(val)
            instability = calculate_temporal_instability(state.value_history)
            recent_err = (
                sum(state.error_history) / len(state.error_history)
                if state.error_history
                else 0.0
            )

            report_anomaly = (
                self.w_inconsistency * inconsistency
                + self.w_staleness * staleness
                + self.w_instability * instability
            )
            # A node with recent ground-truth execution errors cannot self-report its way
            # back into trust until new execution feedback confirms honest reporting.
            anomaly = clamp01(max(recent_err, self.w_error * recent_err + report_anomaly))
            quality = 1.0 - anomaly

            peak_anomaly = max(staleness, instability, inconsistency, recent_err)
            evidence_weight = max(0.25, 1.0 - 0.65 * peak_anomaly)

            self._apply_forgetting(state, now_ts)
            state.alpha += evidence_weight * quality
            state.beta += evidence_weight * (1.0 - quality)
            state.last_sequence = sequence
            if now_ts is not None:
                state.last_update_time = now_ts

            state.latest_signals = {
                "staleness": staleness,
                "history_error": clamp01(recent_err),
                "temporal_instability": instability,
                "cross_resource_inconsistency": inconsistency,
            }
            self._step_displayed_reliability(state)

        return self.get_estimate(node_id, current_time=now_ts)

    def process_execution_feedback(
        self,
        result: Any,
        task: Any = None,
    ) -> ReliabilityEstimate | None:
        """Update posteriors from actual vs. predicted ExecutionResult within tolerance."""
        node_id = str(
            _get_field(result, "selected_node", None)
            or _get_field(result, "node_id", "unknown")
        )
        if not self.use_feedback or self.constant_reliability:
            return self.get_estimate(node_id)

        node_states = self._ensure_node(node_id)
        actual = _get_field(result, "actual", {}) or {}
        predicted = _get_field(result, "predicted", {}) or {}
        if not isinstance(actual, dict):
            actual = actual.model_dump() if hasattr(actual, "model_dump") else vars(actual)
        if not isinstance(predicted, dict):
            predicted = (
                predicted.model_dump() if hasattr(predicted, "model_dump") else vars(predicted)
            )

        success = bool(_get_field(result, "success", True))
        task_weights = _get_field(task, "weights", {}) or {}
        if not isinstance(task_weights, dict) and task is not None:
            task_weights = (
                task_weights.model_dump()
                if hasattr(task_weights, "model_dump")
                else vars(task_weights)
            )

        updated_any = False
        for raw_key, canon_key in RESOURCE_KEY_MAP.items():
            if raw_key in actual and raw_key in predicted:
                tol = self.latency_tolerance if canon_key == "latency" else 0.15
                err = calculate_prediction_error(actual[raw_key], predicted[raw_key], tolerance=tol)
                if not success:
                    err = max(err, 0.90)
                state = node_states[canon_key]
                state.error_history.append(err)
                self._apply_forgetting(state)
                quality = 1.0 - err
                state.alpha += 2.0 * quality
                state.beta += 2.0 * (1.0 - quality)
                state.latest_signals["history_error"] = clamp01(
                    sum(state.error_history) / len(state.error_history)
                )
                self._step_displayed_reliability(state)
                updated_any = True

        if "latency_ms" in actual and "latency_ms" in predicted:
            lat_err = calculate_prediction_error(
                actual["latency_ms"], predicted["latency_ms"], tolerance=self.latency_tolerance
            )
            if not success:
                lat_err = max(lat_err, 0.90)

            weights_to_apply = task_weights or {"cpu": 0.7, "queue_length": 0.3}
            for res_name, weight in weights_to_apply.items():
                canon_key = RESOURCE_KEY_MAP.get(res_name, res_name)
                if canon_key in node_states and canon_key != "latency" and float(weight) > 0.0:
                    w = clamp01(float(weight))
                    state = node_states[canon_key]
                    state.error_history.append(lat_err)
                    self._apply_forgetting(state)
                    ev = 2.0 * w
                    state.alpha += ev * (1.0 - lat_err)
                    state.beta += ev * lat_err
                    state.latest_signals["history_error"] = clamp01(
                        sum(state.error_history) / len(state.error_history)
                    )
                    self._step_displayed_reliability(state)
                    updated_any = True

        if not updated_any and not success:
            for state in node_states.values():
                state.error_history.append(0.90)
                self._apply_forgetting(state)
                state.beta += 1.5
                state.latest_signals["history_error"] = clamp01(
                    sum(state.error_history) / len(state.error_history)
                )
                self._step_displayed_reliability(state)

        return self.get_estimate(node_id)

    def get_estimate(
        self,
        node_id: str,
        current_time: Any = None,
    ) -> ReliabilityEstimate:
        """Return schema-compliant ReliabilityEstimate for node_id."""
        now_ts = _to_whole_second(current_time)
        node_states = self._ensure_node(node_id)
        res_out: dict[str, ResourceReliability] = {}
        sig_out: dict[str, dict[str, float]] = {}

        latest_known_ts = now_ts
        for canon_key, state in node_states.items():
            if (
                now_ts is not None
                and state.last_update_time is not None
                and (now_ts - state.last_update_time) > self.max_staleness_s
            ):
                self._apply_forgetting(state, now_ts)
                state.last_update_time = now_ts
                self._step_displayed_reliability(state)
            if latest_known_ts is None and state.last_update_time is not None:
                latest_known_ts = state.last_update_time

            rel, unc = self._compute_posterior_metrics(state)
            res_out[canon_key] = ResourceReliability(
                reliability=rel,
                uncertainty=unc,
            )
            sig_out[canon_key] = dict(state.latest_signals)

        return ReliabilityEstimate(
            node_id=node_id,
            timestamp=_to_iso_whole_second(latest_known_ts),
            resources=res_out,
            signals=sig_out,
        )

    def to_event_records(self, estimate: ReliabilityEstimate) -> list[dict[str, Any]]:
        """Format estimate into 'reliability_updated' rows for results/<run>/events.jsonl."""
        return [
            {
                "event": "reliability_updated",
                "node": estimate.node_id,
                "resource": res_name,
                "reliability": round(res_est.reliability, 4),
                "uncertainty": round(res_est.uncertainty, 4),
            }
            for res_name, res_est in estimate.resources.items()
        ]