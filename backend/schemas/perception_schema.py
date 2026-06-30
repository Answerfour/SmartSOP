"""
Perception Output Schema
─────────────────────────
AI 输出统一 JSON 格式定义（Pydantic model）。
"""

from __future__ import annotations

from typing import Optional

try:
    from pydantic import BaseModel, Field

    class RodDetection(BaseModel):
        """单根杆检测结果"""
        track_id: int
        bbox: list[float] = Field(..., description="[x1, y1, x2, y2]")
        conf: float
        orientation: str = Field(..., description="horizontal | vertical")

    class SafetyDetection(BaseModel):
        """单个劳保用品检测结果"""
        class_id: int
        class_name: str
        bbox: list[float] = Field(..., description="[x1, y1, x2, y2]")
        conf: float

    class PerceptionOutput(BaseModel):
        """
        AI 感知层统一输出 JSON 格式

        用于前后端通信、日志记录。
        """
        frame_id: int
        timestamp: float = 0.0
        rods: list[RodDetection] = Field(default_factory=list)
        poses: dict = Field(default_factory=dict, description="{track_id: [[x,y,conf], ...]}")
        safety: list[SafetyDetection] = Field(default_factory=list)

except ImportError:
    # Pydantic 未安装时使用 dataclass 回退
    from dataclasses import dataclass, field

    @dataclass
    class RodDetection:
        track_id: int
        bbox: list[float]
        conf: float
        orientation: str

    @dataclass
    class SafetyDetection:
        class_id: int
        class_name: str
        bbox: list[float]
        conf: float

    @dataclass
    class PerceptionOutput:
        frame_id: int
        timestamp: float = 0.0
        rods: list = field(default_factory=list)
        poses: dict = field(default_factory=dict)
        safety: list = field(default_factory=list)
