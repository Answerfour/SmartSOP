"""
Score Schemas
─────────────
评分相关请求/响应模型。
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ScoreDetailResponse(BaseModel):
    state: str
    score: Optional[float] = None
    deductions: list[dict] = Field(default_factory=list)


class ScoreResponse(BaseModel):
    assessment_id: int
    total_score: Optional[float] = None
    step_scores: list[ScoreDetailResponse] = Field(default_factory=list)
