"""
Safety Equipment Detector
─────────────────────────
YOLO-based PPE detection: safety hat, work clothes, safety shoes, gloves.
Pure detection, no state machine or confirmation logic.
"""

from __future__ import annotations

import numpy as np
from ultralytics import YOLO

import config


class SafetyDetector:
    """
    Raw PPE detector (pure perception, no state machine).

    Returns a list of detections per frame. No multi-frame confirmation
    or pass/fail logic -- that belongs in the backend state machine.
    """

    def __init__(
        self,
        model_path: str = config.DEFAULT_SAFETY_MODEL,
        conf_threshold: float = config.DEFAULT_SAFETY_CONF_THRESHOLD,
        device: str = "cpu",
    ):
        self.conf_threshold = conf_threshold
        self._yolo_device = f"cuda:{device}" if device.isdigit() else device

        print(f"[SafetyDetector] Loading model: {model_path}")
        self.model = YOLO(model_path)
        self.model.to(self._yolo_device)
        print(f"[SafetyDetector] Classes: {self.model.names}")
        print(f"[SafetyDetector] Device: {device}")

    def detect(
        self,
        frame: np.ndarray,
        imgsz: int = 640,
    ) -> list[dict]:
        """
        Detect PPE items in a frame.

        Args:
            frame: BGR image (H, W, 3)
            imgsz: YOLO input resolution

        Returns:
            list[dict]: Each dict contains
                {class_id: int, class_name: str, bbox: list, conf: float}
        """
        results = self.model.predict(
            frame,
            conf=self.conf_threshold,
            verbose=False,
            device=self._yolo_device,
            imgsz=imgsz,
        )

        detections: list[dict] = []
        result = results[0]

        if result.boxes is not None and len(result.boxes) > 0:
            boxes = result.boxes.xyxy.cpu().numpy()
            confs = result.boxes.conf.cpu().numpy()
            classes = result.boxes.cls.cpu().numpy().astype(int)

            for i in range(len(boxes)):
                cls_id = int(classes[i])
                detections.append({
                    "class_id": cls_id,
                    "class_name": config.PPE_NAMES.get(cls_id, f"class_{cls_id}"),
                    "bbox": boxes[i].tolist(),
                    "conf": float(confs[i]),
                })

        return detections

    def detect_batch(
        self,
        frames: list[np.ndarray],
        imgsz: int = 640,
    ) -> list[list[dict]]:
        """批量检测多帧 PPE（单次 GPU 推理）"""
        if not frames:
            return []
        results = self.model.predict(
            frames,
            conf=self.conf_threshold,
            verbose=False,
            device=self._yolo_device,
            imgsz=imgsz,
        )
        all_dets: list[list[dict]] = []
        for result in results:
            dets: list[dict] = []
            if result.boxes is not None and len(result.boxes) > 0:
                boxes = result.boxes.xyxy.cpu().numpy()
                confs = result.boxes.conf.cpu().numpy()
                classes = result.boxes.cls.cpu().numpy().astype(int)
                for i in range(len(boxes)):
                    cls_id = int(classes[i])
                    dets.append({
                        "class_id": cls_id,
                        "class_name": config.PPE_NAMES.get(cls_id, f"class_{cls_id}"),
                        "bbox": boxes[i].tolist(),
                        "conf": float(confs[i]),
                    })
            all_dets.append(dets)
        return all_dets
