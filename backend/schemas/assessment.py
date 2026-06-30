"""
Assessment Schemas
──────────────────
考评会话相关请求/响应模型。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class AssessmentCreate(BaseModel):
    task_id: int


class AssessmentResponse(BaseModel):
    id: int
    task_id: int
    started_at: datetime
    ended_at: Optional[datetime] = None
    final_state: str
    total_frames: int
    fps: float

    model_config = {"from_attributes": True}


class AssessmentDetailResponse(AssessmentResponse):
    state_transitions: list[dict] = Field(default_factory=list)
    scores: list[dict] = Field(default_factory=list)


class AssessmentListResponse(BaseModel):
    items: list[AssessmentResponse] = Field(default_factory=list)
    total: int = 0
