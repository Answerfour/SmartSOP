"""
Safety Equipment Detection
──────────────────────────
劳保用品检测 — 基于 YOLO 检测安全帽、工作服、安全鞋、手套。

状态机:
    PENDING → PASSED ✓

触发条件:
    所有必需的劳保用品在连续 N 帧中被检测到 → 状态变为 PASSED
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from ultralytics import YOLO


class SafetyStatus(str, Enum):
    """劳保检查状态"""
    PENDING = "待检查"          # 尚未通过检查
    PASSED = "劳保检查通过"     # 已通过检查


# ── 默认模型路径 ─────────────────────────────────────────────────────────────
DEFAULT_SAFETY_MODEL = str(
    Path(__file__).resolve().parent.parent.parent / "models" / "detection" / "yolo12s-safety.pt"
)

# ── 类别 ID → 中文名 ─────────────────────────────────────────────────────────
PPE_NAMES = {
    0: "安全帽",
    1: "工作服",
    2: "安全鞋",
    3: "手套",
}

# ── 检测颜色 (BGR) ──────────────────────────────────────────────────────────
PPE_COLORS = {
    0: (0, 255, 255),   # 安全帽 - 黄色
    1: (0, 255, 0),     # 工作服 - 绿色
    2: (255, 0, 0),     # 安全鞋 - 蓝色
    3: (255, 128, 0),   # 手套 - 青色
}


@dataclass
class SafetyDetection:
    """单帧劳保用品检测结果"""
    class_id: int
    class_name: str       # 中文名
    bbox: np.ndarray      # (x1, y1, x2, y2)
    confidence: float


@dataclass
class SafetyResult:
    """单帧安全检查综合结果"""
    status: SafetyStatus
    detections: list[SafetyDetection] = field(default_factory=list)
    confirmed_items: set[int] = field(default_factory=set)   # 已确认的 PPE 类别 ID
    missing_items: set[int] = field(default_factory=set)     # 缺失的 PPE 类别 ID


class SafetyDetector:
    """
    劳保用品检测器

    使用 YOLO 模型检测安全帽、工作服、安全鞋、手套。
    通过连续帧计数确认检测可靠性，避免单帧误检。
    """

    def __init__(
        self,
        model_path: str = DEFAULT_SAFETY_MODEL,
        conf_threshold: float = 0.4,
        required_items: Optional[set[int]] = None,
        confirm_frames: int = 3,
        device: str = "cpu",
    ):
        """
        Args:
            model_path:      YOLO 模型路径
            conf_threshold:  检测置信度阈值
            required_items:  必需检测的 PPE 类别 ID 集合，None=全部四类
            confirm_frames:  连续检测帧数阈值（达到后视为已确认）
            device:          推理设备 "cpu" / "0" / "cuda:0"
        """
        self.conf_threshold = conf_threshold
        self.required_items = required_items if required_items is not None else {0, 1, 2, 3}
        self.confirm_frames = confirm_frames

        # YOLO .to() 需要 "cuda:0" 格式
        self._yolo_device = f"cuda:{device}" if device.isdigit() else device

        # 加载模型
        print(f"[Safety] 加载 YOLO 劳保检测模型: {model_path}")
        self.model = YOLO(model_path)
        self.model.to(self._yolo_device)
        print(f"[Safety] 类别: {self.model.names}")
        print(f"[Safety] 已加载到设备: {device}")

        # 状态
        self._status = SafetyStatus.PENDING
        self._confirmed_items: set[int] = set()
        # 各类别连续检测计数 {class_id: count}
        self._frame_counts: dict[int, int] = {cid: 0 for cid in self.required_items}

    def detect(
        self,
        frame: np.ndarray,
        imgsz: int = 640,
    ) -> SafetyResult:
        """
        对一帧进行劳保用品检测。

        Args:
            frame: BGR 图像 (H, W, 3)
            imgsz: YOLO 输入分辨率

        Returns:
            SafetyResult: 包含状态、检测列表、已确认项、缺失项
        """
        # 已通过检查 → 直接返回
        if self._status == SafetyStatus.PASSED:
            return SafetyResult(
                status=self._status,
                confirmed_items=self._confirmed_items.copy(),
                missing_items=set(),
            )

        # YOLO 推理
        results = self.model.predict(
            frame,
            conf=self.conf_threshold,
            verbose=False,
            device=self._yolo_device,
            imgsz=imgsz,
        )

        result = results[0]
        detections: list[SafetyDetection] = []

        # 统计本帧检测到的各类别
        detected_classes: set[int] = set()

        if result.boxes is not None and len(result.boxes) > 0:
            boxes = result.boxes.xyxy.cpu().numpy()
            confs = result.boxes.conf.cpu().numpy()
            classes = result.boxes.cls.cpu().numpy().astype(int)

            for i in range(len(boxes)):
                cls_id = classes[i]
                det = SafetyDetection(
                    class_id=cls_id,
                    class_name=PPE_NAMES.get(cls_id, f"class_{cls_id}"),
                    bbox=boxes[i],
                    confidence=float(confs[i]),
                )
                detections.append(det)
                detected_classes.add(cls_id)

        # 更新连续帧计数
        for cid in self.required_items:
            if cid in detected_classes:
                self._frame_counts[cid] += 1
            else:
                # 未检测到 → 重置计数（要求连续帧）
                self._frame_counts[cid] = 0

            # 达到确认帧数 → 标记为已确认
            if self._frame_counts[cid] >= self.confirm_frames:
                self._confirmed_items.add(cid)

        # 计算缺失项
        missing = self.required_items - self._confirmed_items

        # 全部确认 → 通过
        if len(missing) == 0:
            self._status = SafetyStatus.PASSED

        return SafetyResult(
            status=self._status,
            detections=detections,
            confirmed_items=self._confirmed_items.copy(),
            missing_items=missing,
        )

    def reset(self) -> None:
        """重置检查状态"""
        self._status = SafetyStatus.PENDING
        self._confirmed_items = set()
        self._frame_counts = {cid: 0 for cid in self.required_items}

    @property
    def status(self) -> SafetyStatus:
        return self._status

    @property
    def is_passed(self) -> bool:
        return self._status == SafetyStatus.PASSED

    # ── 可视化 ────────────────────────────────────────────────────────────────

    @staticmethod
    def draw_results(
        frame: np.ndarray,
        result: SafetyResult,
    ) -> None:
        """在帧上绘制劳保检测结果"""
        h, w = frame.shape[:2]

        # ── 绘制每个检测框 ─────────────────────────────────────────────────
        for det in result.detections:
            color = PPE_COLORS.get(det.class_id, (255, 255, 255))
            x1, y1, x2, y2 = map(int, det.bbox)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

            label = f"{det.class_name} {det.confidence:.0%}"
            font_scale = 0.5
            thickness = 1
            (tw, th_text), _ = cv2.getTextSize(
                label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness
            )
            cv2.rectangle(frame, (x1, y1 - th_text - 6), (x1 + tw + 4, y1), color, -1)
            cv2.putText(
                frame, label, (x1 + 2, y1 - 3),
                cv2.FONT_HERSHEY_SIMPLEX, font_scale,
                (255, 255, 255), thickness, cv2.LINE_AA,
            )

        # ── 顶部状态栏 ──────────────────────────────────────────────────────
        bar_y = h - 40
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, bar_y), (w, h), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

        if result.status == SafetyStatus.PASSED:
            status_text = "SAFETY CHECK PASSED"
            status_color = (0, 255, 0)
        else:
            confirmed_names = " ".join(
                PPE_NAMES.get(cid, str(cid)) for cid in sorted(result.confirmed_items)
            )
            missing_names = " ".join(
                PPE_NAMES.get(cid, str(cid)) for cid in sorted(result.missing_items)
            )
            status_text = f"SAFETY: OK=[{confirmed_names}]  MISSING=[{missing_names}]"
            status_color = (0, 165, 255)  # 橙色

        cv2.putText(
            frame, status_text,
            (10, bar_y + 28),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6,
            status_color, 2, cv2.LINE_AA,
        )
