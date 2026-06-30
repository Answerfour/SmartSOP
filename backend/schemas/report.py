"""
Report Schemas
──────────────
报告相关请求/响应模型。
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ReportResponse(BaseModel):
    id: int
    assessment_id: int
    video_path: str = ""
    report_json: dict = Field(default_factory=dict)
    file_path: Optional[str] = None

    model_config = {"from_attributes": True}


class ReportListResponse(BaseModel):
    items: list[ReportResponse] = Field(default_factory=list)
    total: int = 0
