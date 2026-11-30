import random

from src.common.schemas import ResourceReport


def generate_reports(
    nodes: list[dict],
    sequence: int,
    timestamp: float,
    rng: random.Random,
    unreliability_injector=None,
) -> list[ResourceReport]:
    """Generate scheduler-visible reports without modifying true node state."""
    reports = []
    timestamp_str = str(timestamp)

    for node in nodes:
        raw_resources = {
            "cpu_pct": node["true_state"]["cpu_pct"],
            "ram_pct": node["true_state"]["ram_pct"],
            "bandwidth_mbps": node["true_state"]["bandwidth_mbps"],
            "latency_ms": node["true_state"]["latency_ms"],
            "queue_length": node["true_state"]["queue_length"],
            "reported_at": timestamp_str,
        }

        if unreliability_injector:
            raw_resources = unreliability_injector.apply(
                node["id"], raw_resources, rng
            )

        reports.append(
            ResourceReport(
                node_id=str(node["id"]),
                sequence=sequence,
                timestamp=timestamp_str,
                resources=raw_resources,
            )
        )

    return reports
