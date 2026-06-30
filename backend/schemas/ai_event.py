"""
AI Event Schemas
────────────────
接收 ai-engine 结构化事件的请求模型。
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class DetectionItem(BaseModel):
    """单个检测项"""
    class_id: int = 0
    class_name: str = ""
    bbox: list[float] = Field(default_factory=list)
    conf: float = 0.0


class SafetyEventPayload(BaseModel):
    """S0 劳保检测事件"""
    event_type: str = "safety"
    frame_id: int
    detections: list[DetectionItem] = Field(default_factory=list)


class SOPDetectionPayload(BaseModel):
    """S1/S3 SOP 检测事件"""
    event_type: str = "sop_detection"
    frame_id: int
    timestamp: float = 0.0
    detections: list[DetectionItem] = Field(default_factory=list)


class HandInteractionPayload(BaseModel):
    """S2 手部交互事件"""
    event_type: str = "hand_interaction"
    frame_id: int
    timestamp: float = 0.0
    hand_keypoints: list[list[float]] = Field(default_factory=list)
    target_bbox: list[float] = Field(default_factory=list)
    distance: float = float("inf")


class RodMotionPayload(BaseModel):
    """S3 杆运动事件"""
    event_type: str = "rod_motion"
    frame_id: int
    track_id: int = 0
    bbox: list[float] = Field(default_factory=list)
    orientation: str = "horizontal"
    delta_cy: float = 0.0
    orientation_changed: bool = False


class AIEventPayload(BaseModel):
    """通用 AI 事件载荷（支持所有事件类型）"""
    event_type: str = Field(..., description="safety|sop_detection|hand_interaction|rod_motion")
    frame_id: int
    timestamp: float = 0.0
    detections: list[DetectionItem] = Field(default_factory=list)
    hand_keypoints: list[list[float]] = Field(default_factory=list)
    target_bbox: list[float] = Field(default_factory=list)
    distance: float = float("inf")
    track_id: int = 0
    bbox: list[float] = Field(default_factory=list)
    orientation: str = ""
    delta_cy: float = 0.0
    orientation_changed: bool = False
