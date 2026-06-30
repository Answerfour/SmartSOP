"""
Event Types
───────────
感知层 → 后端的事件定义。
所有事件由 app/ 编排层从 PerceptionResult 转换而来，喂给状态机驱动状态流转。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SafetyEvent:
    """劳保检测事件（S0 触发）"""
    frame_id: int
    detections: list[dict] = field(default_factory=list)
    # 每个 dict: {class_id, class_name, bbox, conf}


@dataclass
class RodMotionEvent:
    """杆运动事件（S3 触发）"""
    frame_id: int
    track_id: int
    bbox: tuple  # (x1, y1, x2, y2)
    orientation: str  # "horizontal" | "vertical"
    delta_cy: float  # Y 中心位移（负值=上移）
    orientation_changed: bool
    person_keypoints: list | None = None  # (17, 3) 关键点列表


@dataclass
class SOPDetectionEvent:
    """SOP 目标检测事件（S1/S3 触发）"""
    frame_id: int
    timestamp: float = 0.0
    detections: list[dict] = field(default_factory=list)
    # 每个 dict: {class_id, class_name, bbox, conf}


@dataclass
class HandInteractionEvent:
    """手部-物体交互事件（S2 触发：手与清洁剂交互）"""
    frame_id: int
    timestamp: float = 0.0
    hand_keypoints: list = field(default_factory=list)
    # 手腕关键点坐标 [[x, y, conf], ...]
    target_bbox: list = field(default_factory=list)
    # 目标物体 bbox [x1, y1, x2, y2]
    distance: float = float("inf")
    # 手部到目标的最短距离（像素）
