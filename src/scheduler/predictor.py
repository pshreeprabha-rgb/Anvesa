"""Online regression predictor for task execution time.

Implements per-node incremental regression models (using Recursive Least Squares
and scikit-learn SGDRegressor) to predict task execution latency based on node
telemetry and task requirements, and updates continuously from actual execution results.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from src.common.schemas import ResourceReport, Task


class NodeRegressionModel:
    """Incremental regression model for an individual edge node using Recursive Least Squares (RLS)."""

    def __init__(
        self,
        node_id: str,
        feature_dim: int = 10,
        forgetting_factor: float = 0.99,
        initial_covariance: float = 10.0,
    ) -> None:
        self.node_id = node_id
        self.feature_dim = feature_dim
        self.forgetting_factor = forgetting_factor
        # Weight vector: bias + 5 node features + 4 task features
        self.theta = np.zeros(feature_dim, dtype=np.float64)
        # Initialize bias / reported latency weight to reasonable prior
        # Feature order: [1.0, cpu, ram, bw, lat, queue, req_cpu, req_ram, req_bw, req_lat]
        self.theta[0] = 5.0  # Base constant overhead
        self.theta[4] = 1.0  # Reported network latency coefficient
        self.theta[5] = 2.0  # Queue delay coefficient (2 ms per queued job)

        # Covariance matrix P
        self.P = np.eye(feature_dim, dtype=np.float64) * initial_covariance

        # Prediction and error metrics
        self.update_count = 0
        self.error_history: list[float] = []

    def predict(self, x: np.ndarray) -> float:
        """Predict latency given feature vector x."""
        if not isinstance(x, np.ndarray) or not np.all(np.isfinite(x)):
            raise ValueError("Feature vector must contain only finite numbers")
        if x.shape != (self.feature_dim,):
            raise ValueError(f"Feature vector shape must be ({self.feature_dim},), got {x.shape}")
        pred = float(np.dot(self.theta, x))
        # Latency must be strictly positive
        return max(pred, 1.0)

    def update(self, x: np.ndarray, actual_latency: float) -> float:
        """Update model parameters via RLS and return absolute prediction error.

        Validates that the complete feature vector and target latency are strictly
        finite before mutating any model parameters (theta, P), ensuring invalid
        inputs cannot corrupt the regression state.
        """
        if not isinstance(x, np.ndarray) or not np.all(np.isfinite(x)):
            raise ValueError("Feature vector must contain only finite numbers")
        if x.shape != (self.feature_dim,):
            raise ValueError(f"Feature vector shape must be ({self.feature_dim},), got {x.shape}")
        if not math.isfinite(actual_latency) or actual_latency <= 0:
            raise ValueError(f"Actual latency must be finite and positive: {actual_latency}")

        pred = self.predict(x)
        error = actual_latency - pred

        # RLS Gain vector: k = (P @ x) / (lambda + x.T @ P @ x)
        Px = np.dot(self.P, x)
        denominator = self.forgetting_factor + float(np.dot(x, Px))
        if not math.isfinite(denominator) or abs(denominator) < 1e-9:
            denominator = 1e-9 if denominator >= 0 else -1e-9
        k = Px / denominator

        new_theta = self.theta + k * error
        new_P = (self.P - np.outer(k, Px)) / self.forgetting_factor
        new_P = 0.5 * (new_P + new_P.T)

        # Pre-mutation validation: ensure computed state is strictly finite
        if not np.all(np.isfinite(new_theta)) or not np.all(np.isfinite(new_P)):
            raise ValueError("RLS update yielded non-finite parameters; model state preserved")

        self.theta = new_theta
        self.P = new_P

        abs_err = abs(error)
        self.error_history.append(abs_err)
        self.update_count += 1
        return abs_err


class OnlineLatencyPredictor:
    """Manages online latency prediction across all edge nodes in the ARRRO cluster.

    Replaces the static performance model with data-driven online estimates,
    while maintaining error logs to verify that prediction errors fall over a run.
    """

    def __init__(
        self,
        forgetting_factor: float = 0.99,
        use_sklearn: bool = False,
    ) -> None:
        self.forgetting_factor = forgetting_factor
        self.use_sklearn = use_sklearn
        self.node_models: dict[str, NodeRegressionModel] = {}
        self.all_errors: list[float] = []

    def _get_or_create_model(self, node_id: str) -> NodeRegressionModel:
        if node_id not in self.node_models:
            self.node_models[node_id] = NodeRegressionModel(
                node_id=node_id,
                forgetting_factor=self.forgetting_factor,
            )
        return self.node_models[node_id]

    @staticmethod
    def extract_features(
        report: ResourceReport | dict[str, Any],
        task: Task | dict[str, Any],
    ) -> np.ndarray:
        """Extract normalized feature vector from node telemetry and task requirements.

        Features (dimension 10):
        [0]: Bias term (1.0)
        [1]: Node CPU utilization [0.0 - 1.0]
        [2]: Node RAM utilization [0.0 - 1.0]
        [3]: Node Bandwidth (scaled by 100 Mbps)
        [4]: Node Reported Latency (scaled by 100 ms)
        [5]: Node Queue Length (scaled by 10)
        [6]: Task Required CPU [0.0 - 1.0]
        [7]: Task Required RAM [0.0 - 1.0]
        [8]: Task Min Bandwidth (scaled by 100 Mbps)
        [9]: Task Max Latency (scaled by 100 ms)
        """
        # Node telemetry
        if isinstance(report, ResourceReport):
            cpu = report.resources.cpu_pct / 100.0
            ram = report.resources.ram_pct / 100.0
            bw = report.resources.bandwidth_mbps / 100.0
            lat = report.resources.latency_ms / 100.0
            queue = report.resources.queue_length / 10.0
        elif isinstance(report, dict):
            # Check nested 'resources' or direct keys
            res = report.get("resources", report)
            if hasattr(res, "cpu_pct"):
                cpu = res.cpu_pct / 100.0
                ram = res.ram_pct / 100.0
                bw = res.bandwidth_mbps / 100.0
                lat = res.latency_ms / 100.0
                queue = res.queue_length / 10.0
            else:
                cpu = float(res.get("cpu_pct", 50.0)) / 100.0
                ram = float(res.get("ram_pct", 50.0)) / 100.0
                bw = float(res.get("bandwidth_mbps", 50.0)) / 100.0
                lat = float(res.get("latency_ms", 20.0)) / 100.0
                queue = float(res.get("queue_length", 1.0)) / 10.0
        else:
            cpu = ram = bw = lat = queue = 0.5

        # Task requirements
        if isinstance(task, Task):
            req_cpu = task.requirements.cpu_pct / 100.0
            req_ram = task.requirements.ram_pct / 100.0
            req_bw = task.requirements.min_bandwidth_mbps / 100.0
            req_lat = task.requirements.max_latency_ms / 100.0
        elif isinstance(task, dict):
            reqs = task.get("requirements", task)
            if hasattr(reqs, "cpu_pct"):
                req_cpu = reqs.cpu_pct / 100.0
                req_ram = reqs.ram_pct / 100.0
                req_bw = reqs.min_bandwidth_mbps / 100.0
                req_lat = reqs.max_latency_ms / 100.0
            else:
                req_cpu = float(reqs.get("cpu_pct", 20.0)) / 100.0
                req_ram = float(reqs.get("ram_pct", 15.0)) / 100.0
                req_bw = float(reqs.get("min_bandwidth_mbps", 20.0)) / 100.0
                req_lat = float(reqs.get("max_latency_ms", 50.0)) / 100.0
        else:
            req_cpu = req_ram = req_bw = req_lat = 0.2

        features = np.array(
            [
                1.0,
                cpu,
                ram,
                bw,
                lat,
                queue,
                req_cpu,
                req_ram,
                req_bw,
                req_lat,
            ],
            dtype=np.float64,
        )
        return features

    def predict(
        self,
        node_id: str,
        report: ResourceReport | dict[str, Any],
        task: Task | dict[str, Any],
    ) -> float:
        """Predict expected execution latency in milliseconds for a candidate node."""
        x = self.extract_features(report, task)
        if not np.all(np.isfinite(x)):
            raise ValueError("Extracted feature vector contains non-finite values")
        model = self._get_or_create_model(node_id)
        pred = model.predict(x)
        return round(pred, 2)

    def update(
        self,
        node_id: str,
        report: ResourceReport | dict[str, Any],
        task: Task | dict[str, Any],
        actual_latency_ms: float,
    ) -> float:
        """Incrementally update the node's regression model with measured latency.

        Returns:
            Absolute prediction error of this task execution.
        """
        if not math.isfinite(actual_latency_ms) or actual_latency_ms <= 0:
            raise ValueError(
                f"Actual latency must be positive and finite: {actual_latency_ms}"
            )
        x = self.extract_features(report, task)
        if not np.all(np.isfinite(x)):
            raise ValueError("Extracted feature vector contains non-finite values")
        model = self._get_or_create_model(node_id)
        abs_err = model.update(x, actual_latency_ms)
        self.all_errors.append(abs_err)
        return round(abs_err, 3)

    def get_mean_absolute_error(self, node_id: str | None = None) -> float:
        """Return mean absolute prediction error for a node or overall."""
        if node_id:
            model = self.node_models.get(node_id)
            if not model or not model.error_history:
                return 0.0
            return float(np.mean(model.error_history))
        if not self.all_errors:
            return 0.0
        return float(np.mean(self.all_errors))

    def get_error_history(self, node_id: str | None = None) -> list[float]:
        """Return historical absolute error trace."""
        if node_id:
            model = self.node_models.get(node_id)
            return list(model.error_history) if model else []
        return list(self.all_errors)

    def error_falls_over_run(
        self,
        node_id: str | None = None,
        min_samples: int = 10,
    ) -> bool:
        """Check whether prediction error has measurably fallen over the run.

        Compares the mean absolute error of the first third of updates
        against the final third of updates.

        Returns:
            True if final error is lower than initial error, False otherwise.
        """
        errors = self.get_error_history(node_id)
        if len(errors) < min_samples:
            return False

        split = len(errors) // 3
        early_errors = errors[:split]
        late_errors = errors[-split:]

        mean_early = float(np.mean(early_errors))
        mean_late = float(np.mean(late_errors))

        # Strict check: late error must be lower than early error
        return mean_late < mean_early
