"""Download real MVTec AD bottle images and calibrate DEFECT_THRESHOLD."""
from __future__ import annotations

import argparse
import csv
import json
import urllib.request
from pathlib import Path

from src.orchestrator.node_agent import inspect_image

HF_BASE = "https://huggingface.co/datasets/foersben/mvtec-ad/resolve/main/bottle/test"
SAMPLES: list[tuple[str, str, str]] = [
    ("good", "000.png", "good/good_000.png"),
    ("good", "001.png", "good/good_001.png"),
    ("good", "002.png", "good/good_002.png"),
    ("good", "003.png", "good/good_003.png"),
    ("good", "004.png", "good/good_004.png"),
    ("good", "005.png", "good/good_005.png"),
    ("good", "006.png", "good/good_006.png"),
    ("good", "007.png", "good/good_007.png"),
    ("good", "008.png", "good/good_008.png"),
    ("good", "009.png", "good/good_009.png"),
    ("broken_large", "000.png", "defect/broken_large_000.png"),
    ("broken_large", "001.png", "defect/broken_large_001.png"),
    ("broken_large", "002.png", "defect/broken_large_002.png"),
    ("broken_small", "000.png", "defect/broken_small_000.png"),
    ("broken_small", "001.png", "defect/broken_small_001.png"),
    ("broken_small", "002.png", "defect/broken_small_002.png"),
    ("contamination", "000.png", "defect/contamination_000.png"),
    ("contamination", "001.png", "defect/contamination_001.png"),
    ("contamination", "002.png", "defect/contamination_002.png"),
    ("contamination", "003.png", "defect/contamination_003.png"),
]
def download_mvtec(data_dir: Path) -> list[dict[str, str]]:
    """Download real MVTec AD bottle test samples and write manifest.csv."""
    (data_dir / "good").mkdir(parents=True, exist_ok=True)
    (data_dir / "defect").mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, str]] = []
    for idx, (category, remote_name, local_rel) in enumerate(SAMPLES):
        dest = data_dir / local_rel
        url = f"{HF_BASE}/{category}/{remote_name}"
        if not dest.exists() or dest.stat().st_size < 50_000:
            print(f"Downloading {url} -> {dest}")
            urllib.request.urlretrieve(url, dest)
        rows.append(
            {
                "image_id": f"{idx:03d}",
                "filename": Path(local_rel).name,
                "label": "good" if category == "good" else "defect",
                "defect_type": category,
                "source_path": local_rel,
            }
        )
    manifest_path = data_dir / "manifest.csv"
    with manifest_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["image_id", "filename", "label", "defect_type", "source_path"]
        )
        writer.writeheader()
        writer.writerows(rows)
    return rows
def calibrate_threshold(data_dir: Path, rows: list[dict[str, str]]) -> dict[str, object]:
    """Evaluate anomaly_score on real images and select best balanced-accuracy threshold."""
    scored: list[tuple[str, float, bool]] = []
    for row in rows:
        res = inspect_image(str(data_dir / row["source_path"]), iterations=1)
        is_def = row["label"] != "good"
        scored.append((row["source_path"], float(res["anomaly_score"]), is_def))
    best_thresh = 0.55
    best_bal_acc = -1.0
    for step in range(5, 96):
        t = round(step / 100.0, 2)
        tp = sum(1 for _, s, d in scored if d and s >= t)
        fn = sum(1 for _, s, d in scored if d and s < t)
        tn = sum(1 for _, s, d in scored if not d and s < t)
        fp = sum(1 for _, s, d in scored if not d and s >= t)
        tpr = tp / max(1, tp + fn)
        tnr = tn / max(1, tn + fp)
        bal_acc = 0.5 * (tpr + tnr)
        if bal_acc > best_bal_acc:
            best_bal_acc = bal_acc
            best_thresh = t
    cal = {
        "threshold": best_thresh,
        "balanced_accuracy": round(best_bal_acc, 4),
        "sample_count": len(scored),
        "scores": [
            {"path": p, "anomaly_score": s, "is_defective": d} for p, s, d in scored
        ],
    }
    (data_dir / "calibration.json").write_text(json.dumps(cal, indent=2), encoding="utf-8")
    return cal
def main() -> None:
    parser = argparse.ArgumentParser(description="Download real MVTec AD photos and calibrate defect threshold.")
    parser.add_argument("--data-dir", default="data/photos")
    parser.add_argument("--calibrate-only", action="store_true")
    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    if args.calibrate_only:
        with (data_dir / "manifest.csv").open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    else:
        rows = download_mvtec(data_dir)
    cal = calibrate_threshold(data_dir, rows)
    print(
        f"Calibrated DEFECT_THRESHOLD={cal['threshold']} "
        f"(balanced_accuracy={cal['balanced_accuracy']:.2%}, n={cal['sample_count']})"
    )
if __name__ == "__main__":
    main()
