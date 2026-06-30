"""
Rod Detector
────────────
YOLO-based height adjustment rod detection.
Pure detection, no tracking or business logic.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from ultralytics import YOLO

import config


class RodDetector:
    """
    YOLO rod detector.

    Detects height adjustment rods in a frame, applies ROI filtering,
    and keeps only the highest-confidence detection (single-rod scenario).
    """

    def __init__(
        self,
        model_path: str = config.DEFAULT_ROD_MODEL,
        conf_threshold: float = config.DEFAULT_CONF_THRESHOLD,
        device: str = "cpu",
    ):
        self.conf_threshold = conf_threshold
        self._yolo_device = f"cuda:{device}" if device.isdigit() else device

        print(f"[RodDetector] Loading model: {model_path}")
        self.model = YOLO(model_path)
        self.model.to(self._yolo_device)
        self.class_names = self.model.names
        print(f"[RodDetector] Classes: {self.class_names}")
        print(f"[RodDetector] Device: {device}")

    def detect(
        self,
        frame: np.ndarray,
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
    ) -> tuple[np.ndarray, np.ndarray]:
        """
        Detect rods in a frame.

        Args:
            frame: BGR image (H, W, 3)
            roi:   (x, y, w, h) ROI region, None = no filtering
            imgsz: YOLO input resolution

        Returns:
            (boxes, confs) where:
                boxes: (N, 4) ndarray of [x1, y1, x2, y2]
                confs: (N,) ndarray of confidence scores
            At most 1 detection is returned (single-rod, best confidence).
        """
        results = self.model.predict(
            frame,
            conf=self.conf_threshold,
            verbose=False,
            device=self._yolo_device,
            imgsz=imgsz,
        )

        result = results[0]
        if result.boxes is None or len(result.boxes) == 0:
            return np.array([]), np.array([])

        boxes = result.boxes.xyxy.cpu().numpy()
        confs = result.boxes.conf.cpu().numpy()

        # Keep only highest confidence detection (single-rod scenario)
        if len(boxes) > 1:
            best_idx = np.argmax(confs)
            boxes = boxes[best_idx:best_idx + 1]
            confs = confs[best_idx:best_idx + 1]

        # ROI post-filter: discard detections whose center is outside ROI
        if roi:
            rx, ry, rw, rh = roi
            cx = (boxes[:, 0] + boxes[:, 2]) / 2
            cy = (boxes[:, 1] + boxes[:, 3]) / 2
            mask = (cx >= rx) & (cx <= rx + rw) & (cy >= ry) & (cy <= ry + rh)
            boxes = boxes[mask]
            confs = confs[mask]

        return boxes, confs

    def detect_batch(
        self,
        frames: list[np.ndarray],
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
    ) -> list[tuple[np.ndarray, np.ndarray]]:
        """批量检测多帧杆目标（单次 GPU 推理）"""
        if not frames:
            return []
        results = self.model.predict(
            frames,
            conf=self.conf_threshold,
            verbose=False,
            device=self._yolo_device,
            imgsz=imgsz,
        )
        all_results: list[tuple[np.ndarray, np.ndarray]] = []
        for result in results:
            if result.boxes is None or len(result.boxes) == 0:
                all_results.append((np.array([]), np.array([])))
                continue
            boxes = result.boxes.xyxy.cpu().numpy()
            confs = result.boxes.conf.cpu().numpy()
            if len(boxes) > 1:
                best_idx = np.argmax(confs)
                boxes = boxes[best_idx:best_idx + 1]
                confs = confs[best_idx:best_idx + 1]
            if roi:
                rx, ry, rw, rh = roi
                cx = (boxes[:, 0] + boxes[:, 2]) / 2
                cy = (boxes[:, 1] + boxes[:, 3]) / 2
                mask = (cx >= rx) & (cx <= rx + rw) & (cy >= ry) & (cy <= ry + rh)
                boxes = boxes[mask]
                confs = confs[mask]
            all_results.append((boxes, confs))
        return all_results
