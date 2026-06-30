"""
Task Schemas
────────────
任务相关请求/响应模型。
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class TaskCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    workstation: str = Field(default="", max_length=128)
    video_path: str = Field(..., min_length=1, max_length=512)


class TaskUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=256)
    workstation: Optional[str] = Field(default=None, max_length=128)
    video_path: Optional[str] = Field(default=None, max_length=512)
    status: Optional[str] = Field(default=None, pattern="^(pending|running|completed|failed)$")


class TaskResponse(BaseModel):
    id: int
    name: str
    workstation: str
    video_path: str
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TaskListResponse(BaseModel):
    items: list[TaskResponse] = Field(default_factory=list)
    total: int = 0
