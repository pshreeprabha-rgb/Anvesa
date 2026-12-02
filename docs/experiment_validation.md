# ARRRO Integration and Experimental Validation

## 1. Integrated Pipeline Architecture

`src/evaluation/run_experiment.py` now wires the full ARRRO stack end-to-end:

1. **Simulation & Fault Injection (`src/simulation/`)**:
   - `generate_nodes`, `generate_task_stream`, `generate_reports`, `UnreliabilityInjector`
   - `apply_fault_scenario` (`src/simulation/faults.py`) supporting `normal`, `increased_latency`, `intermittent_failures`, `high_latency_nodes`, and `unreliable_degraded`.
2. **Reliability & Trust Tracking**:
   - `ReliabilityTracker` (`src/reliability/tracker.py`) for multi-resource reliability/uncertainty.
   - `NodeLevelTrustTracker` (`src/scheduler/node_trust.py`) for scalar node trust baseline.
3. **Policy Dispatch & Normalized Cost (`src/scheduler/`)**:
   - `PolicyScheduler` (`src/scheduler/policies.py`) dispatching `arrro`, `greedy`, `no_feedback`, `no_risk`, `node_level_trust`, and `online_ml`.
   - `calculate_cost(..., normalize=True)` (`src/scheduler/cost.py`, `src/scheduler/performance_model.py`) scaling cost to `[0, 1]` so `lambda_param = 2.0` meaningfully trades off cost and risk, while preserving `raw_cost` for evaluation.
   - `OnlineLatencyPredictor` (`src/scheduler/predictor.py`) generating latency predictions, influencing `online_ml` placement decisions, and updating on valid execution latency feedback.
4. **Candidate Event Logging & Evaluation**:
   - `log_placement_decision` (`src/scheduler/logging.py`) writing `events.jsonl`.
   - `summarize_policy_run` (`src/evaluation/metrics.py`) and `plots.py` generating `summary.csv`, `tasks.csv`, `experiment.json`, and PNG figures.

## 2. Executed Experiments & Reproducibility

### Experiment A: Unreliability Sweep (`configs/experiments/sweep.yaml`)
- **Command:** `python -m src.evaluation.run_experiment --config configs/experiments/sweep.yaml`
- **Parameters:** `nodes=10`, `tasks=100`, `levels=[0.0, 0.1, 0.2, 0.3, 0.4]`, `seeds=[1, 2, 3, 4, 5]`, `lambda=2.0`, `normalize_cost=True`
- **Outputs:** `results/sweep/summary.csv`, `results/sweep/tasks.csv`, `results/sweep/events.jsonl`, `results/sweep/experiment.json`, `results/sweep/figures/`

### Experiment B: Node-Level Fault Scenarios (`configs/experiments/fault_scenarios.yaml`)
- **Command:** `python -m src.evaluation.run_experiment --config configs/experiments/fault_scenarios.yaml`
- **Parameters:** `nodes=10`, `tasks=100`, `unreliability=0.2`, `seeds=[1, 2, 3, 4, 5]`, `lambda=2.0`, `normalize_cost=True`
- **Scenarios:** `normal`, `increased_latency`, `intermittent_failures`, `high_latency_nodes`, `unreliable_degraded`
- **Outputs:** `results/faults/summary.csv`, `results/faults/tasks.csv`, `results/faults/events.jsonl`, `results/faults/experiment.json`, `results/faults/figures/`
