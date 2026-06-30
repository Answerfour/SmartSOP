"""Helper script: train a custom YOLO model for SmartSOP object detection.

Usage:
    python scripts/train_yolo.py --data datasets/sop.yaml --epochs 100

The dataset YAML should define:
    path: /path/to/dataset
    train: images/train
    val: images/val
    names:
      0: person
      1: ball_head
      2: sleeve
      3: wrench
      4: gasket
      5: grease
      6: qr_code
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ultralytics import YOLO


def main() -> None:
    parser = argparse.ArgumentParser(description="Train YOLO for SmartSOP")
    parser.add_argument("--model", default="yolov8n.pt", help="Pretrained model name or path")
    parser.add_argument("--data", required=True, help="Path to dataset YAML")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0", help="'cpu' or GPU id")
    parser.add_argument("--project", default="runs/train", help="Output directory")
    parser.add_argument("--name", default="smartsop_yolo")
    args = parser.parse_args()

    model = YOLO(args.model)
    results = model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        project=args.project,
        name=args.name,
        patience=20,
        save=True,
        save_period=10,
    )

    # Copy best weights to the expected location
    best = Path(args.project) / args.name / "weights" / "best.pt"
    dest = Path(__file__).resolve().parents[1] / "weights" / "best.pt"
    if best.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        import shutil

        shutil.copy2(best, dest)
        print(f"Best weights copied to: {dest}")
    else:
        print(f"Warning: best.pt not found at {best}")


if __name__ == "__main__":
    main()
