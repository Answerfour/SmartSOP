"""
Backend Schemas Package
────────────────────────
DTO / 数据模型定义（Pydantic v2 + 兼容回退）。
"""

from .common import ApiResponse, PaginationParams, PaginatedResponse
from .task import TaskCreate, TaskUpdate, TaskResponse, TaskListResponse
from .assessment import (
    AssessmentCreate, AssessmentResponse, AssessmentDetailResponse, AssessmentListResponse,
)
from .state import StateResponse, StateTransitionResponse
from .score import ScoreResponse, ScoreDetailResponse
from .report import ReportResponse, ReportListResponse
from .ai_event import (
    AIEventPayload, SafetyEventPayload, SOPDetectionPayload,
    HandInteractionPayload, RodMotionPayload, DetectionItem,
)
from .perception_schema import PerceptionOutput

__all__ = [
    "ApiResponse", "PaginationParams", "PaginatedResponse",
    "TaskCreate", "TaskUpdate", "TaskResponse", "TaskListResponse",
    "AssessmentCreate", "AssessmentResponse", "AssessmentDetailResponse", "AssessmentListResponse",
    "StateResponse", "StateTransitionResponse",
    "ScoreResponse", "ScoreDetailResponse",
    "ReportResponse", "ReportListResponse",
    "AIEventPayload", "SafetyEventPayload", "SOPDetectionPayload",
    "HandInteractionPayload", "RodMotionPayload", "DetectionItem",
    "PerceptionOutput",
]
"""
Backend Schemas Package
────────────────────────
DTO / 数据模型定义。
"""

from .perception_schema import PerceptionOutput

__all__ = ["PerceptionOutput"]
