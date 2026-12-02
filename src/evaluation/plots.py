import os

import matplotlib.pyplot as plt
import pandas as pd


def generate_experiment_plots(
    results_csv_path: str, output_dir: str = "data/sample/figures"
):
    """
    Reads experiment results from CSV and generates comparison plots across unreliability levels:
    - Average Latency (ms) vs. Unreliability Level (%)
    - Completion Rate (%) vs. Unreliability Level (%)

    Raises:
        ValueError: If the results file does not exist or required columns are missing.
    """
    if not os.path.exists(results_csv_path):
        raise ValueError(f"Results file not found: {results_csv_path}")

    df = pd.read_csv(results_csv_path)

    required_cols = {
        "policy",
        "unreliability_level",
        "avg_latency_ms",
        "completion_rate",
    }
    if not required_cols.issubset(df.columns):
        raise ValueError(
            f"Missing required columns in CSV: {required_cols - set(df.columns)}"
        )

    os.makedirs(output_dir, exist_ok=True)

    # 1. Latency vs Unreliability
    plt.figure(figsize=(8, 5))
    for policy, group in df.groupby("policy"):
        plt.plot(
            group["unreliability_level"],
            group["avg_latency_ms"],
            marker="o",
            linewidth=2,
            label=policy,
        )
    plt.title("Average Latency vs. Unreliability Level")
    plt.xlabel("Unreliability Level")
    plt.ylabel("Average Latency (ms)")
    plt.grid(True, linestyle="--", alpha=0.7)
    plt.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "latency_vs_unreliability.png"))
    plt.close()

    # 2. Completion Rate vs Unreliability
    plt.figure(figsize=(8, 5))
    for policy, group in df.groupby("policy"):
        plt.plot(
            group["unreliability_level"],
            group["completion_rate"],
            marker="s",
            linewidth=2,
            label=policy,
        )
    plt.title("Task Completion Rate vs. Unreliability Level")
    plt.xlabel("Unreliability Level")
    plt.ylabel("Completion Rate (%)")
    plt.grid(True, linestyle="--", alpha=0.7)
    plt.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(output_dir, "completion_vs_unreliability.png"))
    plt.close()

    print(f"[Member 4 Plots] Figures generated successfully in: {output_dir}")


def generate_fault_scenario_plots(
    results_csv_path: str, output_dir: str = "results/faults/figures"
) -> None:
    """Generate grouped bar charts comparing policies across fault scenarios."""
    if not os.path.exists(results_csv_path):
        raise ValueError(f"Results file not found: {results_csv_path}")

    df = pd.read_csv(results_csv_path)
    required_cols = {
        "policy",
        "fault_scenario",
        "avg_latency_ms",
        "completion_rate",
    }
    if not required_cols.issubset(df.columns):
        raise ValueError(
            f"Missing required columns in CSV: {required_cols - set(df.columns)}"
        )

    os.makedirs(output_dir, exist_ok=True)

    for metric, ylabel, title, filename in [
        (
            "completion_rate",
            "Completion Rate (%)",
            "Task Completion Rate by Fault Scenario",
            "completion_by_fault_scenario.png",
        ),
        (
            "avg_latency_ms",
            "Average Latency (ms)",
            "Average Execution Latency by Fault Scenario",
            "latency_by_fault_scenario.png",
        ),
    ]:
        pivot = df.pivot_table(
            index="fault_scenario", columns="policy", values=metric, aggfunc="mean"
        )
        ax = pivot.plot(kind="bar", figsize=(10, 5), width=0.8)
        ax.set_title(title)
        ax.set_xlabel("Fault Scenario")
        ax.set_ylabel(ylabel)
        ax.grid(True, axis="y", linestyle="--", alpha=0.6)
        ax.legend(title="Policy", bbox_to_anchor=(1.02, 1), loc="upper left")
        plt.xticks(rotation=20, ha="right")
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, filename))
        plt.close()

    print(f"[Member 4 Plots] Fault scenario figures saved in: {output_dir}")
