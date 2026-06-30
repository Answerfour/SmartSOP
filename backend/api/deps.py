"""
API Dependencies
────────────────
FastAPI 依赖注入：DB session、service 工厂。
"""

from __future__ import annotations

from typing import AsyncGenerator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.database import async_session_factory
from ..services.task_service import TaskService
from ..services.assessment_service import AssessmentService
from ..services.state_service import StateService
from ..services.score_service import ScoreService
from ..services.report_service import ReportService
from ..services.ai_event_service import AIEventService


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """提供异步 DB session"""
    factory = async_session_factory()
    async with factory() as session:
        yield session


async def get_task_service(db: AsyncSession = Depends(get_db)) -> TaskService:
    return TaskService(db)


async def get_assessment_service(db: AsyncSession = Depends(get_db)) -> AssessmentService:
    return AssessmentService(db)


async def get_state_service(db: AsyncSession = Depends(get_db)) -> StateService:
    return StateService(db)


async def get_score_service(db: AsyncSession = Depends(get_db)) -> ScoreService:
    return ScoreService(db)


async def get_report_service(db: AsyncSession = Depends(get_db)) -> ReportService:
    return ReportService(db)


async def get_ai_event_service(db: AsyncSession = Depends(get_db)) -> AIEventService:
    return AIEventService(db)
