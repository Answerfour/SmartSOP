"""
State Service
─────────────
状态查询业务逻辑。
"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.state_log import StateTransitionLog
from ..models.assessment import Assessment
from ..state_machine.states import STATE_ORDER


class StateService:
    """状态查询服务"""

    def __init__(self, db: AsyncSession):
        self._db = db

    async def get_current_state(self, assessment_id: int) -> dict | None:
        assessment = await self._db.get(Assessment, assessment_id)
        if assessment is None:
            return None

        q = await self._db.execute(
            select(StateTransitionLog)
            .where(StateTransitionLog.assessment_id == assessment_id)
            .order_by(StateTransitionLog.id)
        )
        logs = list(q.scalars().all())

        transitions = []
        for log in logs:
            details = json.loads(log.details_json) if log.details_json else {}
            transitions.append({
                "state": log.state,
                "action": log.action,
                "frame_id": log.frame_id,
                "timestamp_sec": log.timestamp_sec,
                "details": details,
            })

        return {
            "assessment_id": assessment_id,
            "current_state": assessment.final_state or STATE_ORDER[0].value,
            "states_completed": len(logs),
            "states_total": len(STATE_ORDER),
            "transitions": transitions,
        }

    async def get_transitions(self, assessment_id: int) -> list[dict]:
        q = await self._db.execute(
            select(StateTransitionLog)
            .where(StateTransitionLog.assessment_id == assessment_id)
            .order_by(StateTransitionLog.id)
        )
        logs = list(q.scalars().all())
        result = []
        for log in logs:
            details = json.loads(log.details_json) if log.details_json else {}
            result.append({
                "state": log.state,
                "action": log.action,
                "frame_id": log.frame_id,
                "timestamp_sec": log.timestamp_sec,
                "details": details,
            })
        return result
