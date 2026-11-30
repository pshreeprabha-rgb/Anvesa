
import argparse
import copy
import os
import random

import matplotlib.pyplot as plt
import pandas as pd
import yaml

from src.evaluation.metrics import (
    compute_experiment_metrics,
)
from src.reliability.tracker import ReliabilityTracker
from src.scheduler.scheduler import ReliabilityAwareScheduler
from src.simulation.execution import ExecutionSimulator
from src.simulation.nodes import create_nodes
from src.simulation.reports import generate_reports
from src.simulation.tasks import generate_task_stream
from src.simulation.unreliability import UnreliabilityInjector


def load_config(config_path):
    if not os.path.exists(config_path):
        raise FileNotFoundError(
            f"Configuration file not found: {config_path}"
        )

    with open(config_path, "r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def generate_experiment_plots(results, metrics, output_dir):
    os.makedirs(output_dir, exist_ok=True)

    # Save individual task results.
    df = pd.DataFrame(results)
    df.to_csv(
        os.path.join(output_dir, "task_execution_results.csv"),
        index=False,
    )

    # Graph 1: Successful vs failed tasks.
    success_count = int(df["success"].sum())
    failure_count = len(df) - success_count

    plt.figure(figsize=(7, 5))
    plt.bar(
        ["Successful", "Failed"],
        [success_count, failure_count],
    )
    plt.title("ARRRO Task Execution Results")
    plt.ylabel("Number of Tasks")
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "task_execution_results.png"))
    plt.close()

    # Graph 2: Experiment performance metrics.
    names = ["Completion Rate (%)", "Failure Rate (%)"]
    values = [
        metrics["completion_rate"],
        metrics["failure_rate"],
    ]

    plt.figure(figsize=(7, 5))
    plt.bar(names, values)
    plt.title("ARRRO Experiment Performance")
    plt.ylabel("Percentage")
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "experiment_performance.png"))
    plt.close()

    print("Experiment graphs and task results saved successfully.")

def run_single_scenario(base_nodes, base_tasks, seed, unreliability_level, lambda_param):
    # Create independent copies for each scenario
    nodes = copy.deepcopy(base_nodes)
    tasks = copy.deepcopy(base_tasks)

    # Independent random generator for report generation
    report_rng = random.Random(seed + 1000)

    injector = UnreliabilityInjector(level=unreliability_level)
    tracker = ReliabilityTracker()
    scheduler = ReliabilityAwareScheduler()
    executor = ExecutionSimulator()

    execution_results = []
    previous_time = 0.0

    for sequence, task in enumerate(tasks, start=1):
        current_time = float(task.arrival_time)

        elapsed = max(0.0, current_time - previous_time)

        for node in nodes:
            executor.decay_node_load(node, elapsed)

        previous_time = current_time

        reports = generate_reports(
            nodes=nodes,
            sequence=sequence,
            timestamp=current_time,
            rng=report_rng,
            unreliability_injector=injector,
        )

        estimates = [
            tracker.process_report(
                report,
                current_time_str=str(current_time)
            )
            for report in reports
        ]

        decision = scheduler.select_node(
            task=task,
            reports=reports,
            estimates=estimates,
            current_time=current_time,
            lambda_param=lambda_param,
        )

        selected_node = next(
            node for node in nodes
            if node["id"] == decision.selected_node
        )

        result = executor.execute_task(
            task=task,
            node=selected_node,
            current_time=current_time,
        )

        execution_results.append(result)
        tracker.process_execution_feedback(result)

    metrics = compute_experiment_metrics(
        [result.model_dump() for result in execution_results]
    )

    return metrics

def run_experiment(config_path):
    config = load_config(config_path)

    seed = config["seed"]
    simulation = config["simulation"]
    scheduler_config = config["scheduler"]
    output_config = config["output"]

    number_of_trials = simulation["number_of_trials"]
    node_count = simulation["node_count"]
    task_count = simulation["task_count"]
    unreliable_level = simulation["unreliability_level"]
    lambda_param = scheduler_config["lambda_param"]

    normal_results = []
    unreliable_results = []
    all_results = []

    print("\n========== ARRRO MULTI-TRIAL EXPERIMENT ==========")
    print("Number of trials:", number_of_trials)
    print("Nodes per trial:", node_count)
    print("Tasks per trial:", task_count)
    print("Normal unreliability: 0.0")
    print("Unreliable level:", unreliable_level)

    for trial in range(1, number_of_trials + 1):

        trial_seed = seed + trial

        # Generate identical initial nodes and tasks for both scenarios
        generation_rng = random.Random(trial_seed)

        base_nodes = create_nodes(node_count, generation_rng)
        base_tasks = generate_task_stream(task_count, generation_rng)

        # Run normal scenario
        normal_metrics = run_single_scenario(
            base_nodes,
            base_tasks,
            trial_seed,
            0.0,
            lambda_param,
        )

        # Run unreliable scenario
        unreliable_metrics = run_single_scenario(
            base_nodes,
            base_tasks,
            trial_seed,
            unreliable_level,
            lambda_param,
        )

        normal_results.append(normal_metrics)
        unreliable_results.append(unreliable_metrics)

        for scenario, metrics in [
            ("Normal", normal_metrics),
            ("Unreliable", unreliable_metrics),
        ]:
            successful = round(
                metrics["total_tasks"] * metrics["completion_rate"] / 100
            )

            failed = metrics["total_tasks"] - successful

            all_results.append({
                "trial": trial,
                "scenario": scenario,
                "unreliability_level": (
                    0.0 if scenario == "Normal" else unreliable_level
                ),
                "total_tasks": metrics["total_tasks"],
                "successful_tasks": successful,
                "failed_tasks": failed,
                "completion_rate": metrics["completion_rate"],
                "failure_rate": metrics["failure_rate"],
                "avg_latency_ms": metrics["avg_latency_ms"],
                "total_energy_j": metrics["total_energy_j"],
            })

        print(
            f"Trial {trial}/{number_of_trials} completed | "
            f"Normal: {normal_metrics['completion_rate']}% | "
            f"Unreliable: {unreliable_metrics['completion_rate']}%"
        )

    # Calculate average completion rates
    avg_normal = sum(
        result["completion_rate"] for result in normal_results
    ) / number_of_trials

    avg_unreliable = sum(
        result["completion_rate"] for result in unreliable_results
    ) / number_of_trials

    difference = avg_normal - avg_unreliable

    print("\n========== FINAL RESULTS ==========")
    print(f"Average normal completion rate: {avg_normal:.2f}%")
    print(f"Average unreliable completion rate: {avg_unreliable:.2f}%")
    print(f"Difference: {difference:.2f} percentage points")

    # Save trial results
    results_dir = output_config["results_dir"]
    os.makedirs(results_dir, exist_ok=True)

    if output_config.get("save_csv", True):
        results_df = pd.DataFrame(all_results)

        csv_path = os.path.join(
            results_dir,
            "ARRRO_trial_results.csv"
        )
        results_df.to_csv(csv_path, index=False)

        print("\nTrial results saved to:", csv_path)

        # Generate comparison graph
        averages = pd.DataFrame({
            "Scenario": ["Normal", "Unreliable"],
            "Average Completion Rate": [
                avg_normal,
                avg_unreliable,
            ],
        })

        plt.figure(figsize=(8, 5))
        plt.bar(
            averages["Scenario"],
            averages["Average Completion Rate"],
        )
        plt.ylabel("Average Completion Rate (%)")
        plt.title("Normal vs Unreliable Resource Reports")
        plt.ylim(0, 100)
        plt.tight_layout()

        graph_path = os.path.join(
            results_dir,
            "ARRRO_success_rate_graph.png"
        )
        plt.savefig(graph_path)
        plt.close()

        print("Comparison graph saved to:", graph_path)

    print("\n========== EXPERIMENT COMPLETED ==========")

    return {
        "average_normal_completion_rate": avg_normal,
        "average_unreliable_completion_rate": avg_unreliable,
        "difference_percentage_points": difference,
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="ARRRO Experiment Runner"
    )

    parser.add_argument(
        "--config",
        type=str,
        default="configs/experiments/smoke.yaml",
    )

    args = parser.parse_args()
    run_experiment(args.config)
