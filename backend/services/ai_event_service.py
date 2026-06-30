"""
AI Event Service
────────────────
接收 ai-engine 事件 → 转换为内部事件 → 通过 EventBus 分发给状态机 → 持久化日志。
"""

from __future__ import annotations

import json

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.state_log import StateTransitionLog
from ..models.assessment import Assessment
from ..events.event_bus import EventBus
from ..events.event_types import (
    SafetyEvent, SOPDetectionEvent, HandInteractionEvent, RodMotionEvent,
)
from ..state_machine.machine import SOPStateMachine
from ..state_machine.states import STATE_ORDER
from ..config.settings import Settings


class AIEventService:
    """AI 事件处理服务"""

    def __init__(self, db: AsyncSession):
        self._db = db
        self._state_machines: dict[int, SOPStateMachine] = {}
        self._event_buses: dict[int, EventBus] = {}

    def _get_or_create_sm(self, assessment_id: int) -> tuple[SOPStateMachine, EventBus]:
        if assessment_id not in self._state_machines:
            settings = Settings.from_yaml()
            sm = SOPStateMachine(settings=settings)
            bus = EventBus()
            bus.register_state_machine(sm)
            self._state_machines[assessment_id] = sm
            self._event_buses[assessment_id] = bus
        return self._state_machines[assessment_id], self._event_buses[assessment_id]

    async def process_event(self, assessment_id: int, payload: dict) -> dict | None:
        assessment = await self._db.get(Assessment, assessment_id)
        if assessment is None:
            return None

        sm, bus = self._get_or_create_sm(assessment_id)
        prev_log_len = len(sm.events_log)

        event_type = payload.get("event_type", "")
        frame_id = payload.get("frame_id", 0)
        timestamp = payload.get("timestamp", 0.0)

        # 分发事件到状态机
        if event_type == "safety":
            detections = [d.dict() if hasattr(d, "dict") else d for d in payload.get("detections", [])]
            bus.publish_safety(SafetyEvent(frame_id=frame_id, detections=detections))

        elif event_type == "sop_detection":
            detections = [d.dict() if hasattr(d, "dict") else d for d in payload.get("detections", [])]
            bus.publish_sop_detection(SOPDetectionEvent(
                frame_id=frame_id, timestamp=timestamp, detections=detections,
            ))

        elif event_type == "hand_interaction":
            bus.publish_hand_interaction(HandInteractionEvent(
                frame_id=frame_id,
                timestamp=timestamp,
                hand_keypoints=payload.get("hand_keypoints", []),
                target_bbox=payload.get("target_bbox", []),
                distance=payload.get("distance", float("inf")),
            ))

        elif event_type == "rod_motion":
            bus.publish_rod_motion(RodMotionEvent(
                frame_id=frame_id,
                track_id=payload.get("track_id", 0),
                bbox=tuple(payload.get("bbox", [0, 0, 0, 0])),
                orientation=payload.get("orientation", "horizontal"),
                delta_cy=payload.get("delta_cy", 0.0),
                orientation_changed=payload.get("orientation_changed", False),
            ))

        # 检查是否发生了状态转换
        new_logs = sm.events_log[prev_log_len:]
        for log_entry in new_logs:
            details = {k: v for k, v in log_entry.items() if k not in ("state", "frame_id", "action")}
            db_log = StateTransitionLog(
                assessment_id=assessment_id,
                state=log_entry.get("state", ""),
                action=log_entry.get("action", "passed"),
                frame_id=log_entry.get("frame_id", 0),
                timestamp_sec=timestamp,
                details_json=json.dumps(details),
            )
            self._db.add(db_log)

            # 更新 assessment 的当前状态
            assessment.final_state = sm.current_state.value

        await self._db.commit()

        return {
            "assessment_id": assessment_id,
            "current_state": sm.current_state.value,
            "transitions": len(new_logs),
            "safety": sm.get_safety_status(),
            "lever": sm.get_lever_status(),
            "clean": sm.get_clean_status(),
            "rod": sm.get_rod_status(),
        }
