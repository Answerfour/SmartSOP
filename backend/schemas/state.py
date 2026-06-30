"""
State Schemas
─────────────
状态查询相关请求/响应模型。
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class StateTransitionResponse(BaseModel):
    state: str
    action: str
    frame_id: int
    timestamp_sec: float
    details: dict = Field(default_factory=dict)


class StateResponse(BaseModel):
    assessment_id: int
    current_state: str
    states_completed: int
    states_total: int
    transitions: list[StateTransitionResponse] = Field(default_factory=list)
