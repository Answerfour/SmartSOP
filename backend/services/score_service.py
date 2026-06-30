"""
Score Service
─────────────
评分业务逻辑：调用 RulesEngine 进行评分并持久化。
"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models.score import ScoreRecord
from ..models.assessment import Assessment
from ..models.state_log import StateTransitionLog
from ..rules.engine import RulesEngine
from ..state_machine.states import SOPState


class ScoreService:
    """评分服务"""

    def __init__(self, db: AsyncSession):
        self._db = db

    async def evaluate_assessment(self, assessment_id: int) -> dict | None:
        assessment = await self._db.get(Assessment, assessment_id)
        if assessment is None:
            return None

        # 获取状态日志用于评分
        q = await self._db.execute(
            select(StateTransitionLog)
            .where(StateTransitionLog.assessment_id == assessment_id)
            .order_by(StateTransitionLog.id)
        )
        logs = list(q.scalars().all())

        engine = RulesEngine()
        step_scores = []

        for log in logs:
            state_enum = None
            for s in SOPState:
                if s.value == log.state:
                    state_enum = s
                    break
            if state_enum is None:
                continue

            events = [json.loads(log.details_json) if log.details_json else {}]
            result = engine.evaluate_step(state_enum, events)

            record = ScoreRecord(
                assessment_id=assessment_id,
                state=log.state,
                score=result.get("score"),
                deductions_json=json.dumps(result.get("deductions", [])),
            )
            self._db.add(record)
            step_scores.append(result)

        await self._db.commit()

        total = engine.get_total_score()
        return {
            "assessment_id": assessment_id,
            "total_score": total.get("total_score"),
            "step_scores": step_scores,
        }

    async def get_scores(self, assessment_id: int) -> dict:
        q = await self._db.execute(
            select(ScoreRecord)
            .where(ScoreRecord.assessment_id == assessment_id)
            .order_by(ScoreRecord.id)
        )
        records = list(q.scalars().all())

        step_scores = []
        for r in records:
            deductions = json.loads(r.deductions_json) if r.deductions_json else []
            step_scores.append({
                "state": r.state,
                "score": r.score,
                "deductions": deductions,
            })

        total = None
        if step_scores:
            scores = [s["score"] for s in step_scores if s["score"] is not None]
            if scores:
                total = sum(scores)

        return {
            "assessment_id": assessment_id,
            "total_score": total,
            "step_scores": step_scores,
        }
