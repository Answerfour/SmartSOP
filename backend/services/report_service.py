"""
Report Service
──────────────
报告业务逻辑：调用 ReportGenerator 生成并持久化报告。
"""

from __future__ import annotations

import json

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models.assessment import Assessment
from ..models.state_log import StateTransitionLog
from ..reports.generator import ReportGenerator
from ..config.settings import Settings


class ReportService:
    """报告服务"""

    def __init__(self, db: AsyncSession):
        self._db = db

    async def generate_report(self, assessment_id: int) -> dict | None:
        assessment = await self._db.get(Assessment, assessment_id)
        if assessment is None:
            return None

        # 获取任务信息
        task = assessment.task
        video_path = task.video_path if task else ""
        fps = assessment.fps or 30.0

        # 获取状态转换日志
        q = await self._db.execute(
            select(StateTransitionLog)
            .where(StateTransitionLog.assessment_id == assessment_id)
            .order_by(StateTransitionLog.id)
        )
        logs = list(q.scalars().all())

        # 构建报告
        gen = ReportGenerator(video_path=video_path, fps=fps)
        for log in logs:
            details = json.loads(log.details_json) if log.details_json else {}
            gen.add_state_transition(
                state=log.state,
                frame_id=log.frame_id,
                timestamp=log.timestamp_sec,
                details=details,
            )
        gen.set_final_state(assessment.final_state)
        gen.set_frame_count(assessment.total_frames)

        report = gen.generate()

        # 保存报告文件
        settings = Settings.from_yaml()
        file_path = gen.save(settings.reports.output_dir)

        return {
            "assessment_id": assessment_id,
            "report": report,
            "file_path": str(file_path),
        }

    async def list_reports(self, offset: int = 0, limit: int = 20) -> tuple[list[dict], int]:
        # 列出有报告的 assessment
        q = await self._db.execute(
            select(Assessment)
            .where(Assessment.ended_at.isnot(None))
            .order_by(Assessment.started_at.desc())
            .offset(offset).limit(limit)
        )
        assessments = list(q.scalars().all())

        count_q = await self._db.execute(
            select(func.count(Assessment.id)).where(Assessment.ended_at.isnot(None))
        )
        total = count_q.scalar_one()

        items = []
        for a in assessments:
            items.append({
                "id": a.id,
                "assessment_id": a.id,
                "video_path": a.task.video_path if a.task else "",
                "final_state": a.final_state,
                "total_frames": a.total_frames,
            })
        return items, total
