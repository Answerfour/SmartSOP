"""
SOP Detector
────────────
通用 YOLO 检测器，用于 SOP 状态检测（lever, rod, detergent 等）。
类别名从 model.names 动态读取，不写死任何业务流程。
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from ultralytics import YOLO

import config


class SOPDetector:
    """
    通用 SOP 目标检测器。

    检测场景中所有目标（lever, rod, detergent, ball_joint 等），
    返回全部检测结果，不做数量限制。
    """

    def __init__(
        self,
        model_path: str = config.DEFAULT_SOP_MODEL,
        conf_threshold: float = config.DEFAULT_SOP_CONF_THRESHOLD,
        device: str = "cpu",
    ):
        self.conf_threshold = conf_threshold
        self._yolo_device = f"cuda:{device}" if device.isdigit() else device

        print(f"[SOPDetector] Loading model: {model_path}")
        self.model = YOLO(model_path)
        self.model.to(self._yolo_device)
        # 动态读取类别名
        self.class_names: dict[int, str] = self.model.names
        print(f"[SOPDetector] Classes: {self.class_names}")
        print(f"[SOPDetector] Device: {device}")

    def detect(
        self,
        frame: np.ndarray,
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
    ) -> list[dict]:
        """
        检测帧中所有 SOP 相关目标。

        Args:
            frame: BGR image (H, W, 3)
            roi:   (x, y, w, h) ROI region, None = no filtering
            imgsz: YOLO input resolution

        Returns:
            list[dict]: Each dict contains
                {class_id: int, class_name: str, bbox: list[float], conf: float}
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

        if result.boxes is None or len(result.boxes) == 0:
            return detections

        boxes = result.boxes.xyxy.cpu().numpy()
        confs = result.boxes.conf.cpu().numpy()
        classes = result.boxes.cls.cpu().numpy().astype(int)

        # ROI 过滤
        if roi:
            rx, ry, rw, rh = roi
            cx = (boxes[:, 0] + boxes[:, 2]) / 2
            cy = (boxes[:, 1] + boxes[:, 3]) / 2
            mask = (cx >= rx) & (cx <= rx + rw) & (cy >= ry) & (cy <= ry + rh)
            boxes = boxes[mask]
            confs = confs[mask]
            classes = classes[mask]

        for i in range(len(boxes)):
            cls_id = int(classes[i])
            detections.append({
                "class_id": cls_id,
                "class_name": self.class_names.get(cls_id, f"class_{cls_id}"),
                "bbox": boxes[i].tolist(),
                "conf": float(confs[i]),
            })

        return detections

    def detect_batch(
        self,
        frames: list[np.ndarray],
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
    ) -> list[list[dict]]:
        """批量检测多帧 SOP 目标（单次 GPU 推理）"""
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
            if result.boxes is None or len(result.boxes) == 0:
                all_dets.append(dets)
                continue
            boxes = result.boxes.xyxy.cpu().numpy()
            confs = result.boxes.conf.cpu().numpy()
            classes = result.boxes.cls.cpu().numpy().astype(int)
            if roi:
                rx, ry, rw, rh = roi
                cx = (boxes[:, 0] + boxes[:, 2]) / 2
                cy = (boxes[:, 1] + boxes[:, 3]) / 2
                mask = (cx >= rx) & (cx <= rx + rw) & (cy >= ry) & (cy <= ry + rh)
                boxes = boxes[mask]
                confs = confs[mask]
                classes = classes[mask]
            for i in range(len(boxes)):
                cls_id = int(classes[i])
                dets.append({
                    "class_id": cls_id,
                    "class_name": self.class_names.get(cls_id, f"class_{cls_id}"),
                    "bbox": boxes[i].tolist(),
                    "conf": float(confs[i]),
                })
            all_dets.append(dets)
        return all_dets
