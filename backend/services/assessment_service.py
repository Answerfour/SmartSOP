"""
Assessment Service
──────────────────
考评会话业务逻辑：启动/结束考评，驱动状态机。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models.assessment import Assessment
from ..models.task import Task
from ..state_machine.machine import SOPStateMachine
from ..state_machine.states import STATE_ORDER
from ..config.settings import Settings


class AssessmentService:
    """考评会话服务"""

    def __init__(self, db: AsyncSession):
        self._db = db

    async def start_assessment(self, task_id: int) -> Assessment | None:
        task = await self._db.get(Task, task_id)
        if task is None:
            return None

        assessment = Assessment(task_id=task_id, final_state=STATE_ORDER[0].value)
        self._db.add(assessment)
        task.status = "running"
        await self._db.commit()
        await self._db.refresh(assessment)
        return assessment

    async def finish_assessment(
        self, assessment_id: int, final_state: str = "", total_frames: int = 0, fps: float = 0.0,
    ) -> Assessment | None:
        assessment = await self._db.get(Assessment, assessment_id)
        if assessment is None:
            return None
        assessment.ended_at = datetime.now()
        assessment.final_state = final_state or assessment.final_state
        assessment.total_frames = total_frames
        assessment.fps = fps
        await self._db.commit()
        await self._db.refresh(assessment)
        return assessment

    async def get_assessment(self, assessment_id: int) -> Assessment | None:
        q = await self._db.execute(
            select(Assessment)
            .options(selectinload(Assessment.state_logs), selectinload(Assessment.scores))
            .where(Assessment.id == assessment_id)
        )
        return q.scalar_one_or_none()

    async def list_assessments(self, offset: int = 0, limit: int = 20) -> tuple[list[Assessment], int]:
        count_q = await self._db.execute(select(func.count(Assessment.id)))
        total = count_q.scalar_one()
        q = await self._db.execute(
            select(Assessment).order_by(Assessment.started_at.desc()).offset(offset).limit(limit)
        )
        return list(q.scalars().all()), total
