"""
Event Bus
─────────
事件总线：接收感知层事件 → 过滤 → 缓存 → 分发给状态机 → 广播到 WebSocket。

双通道分发：
  1. 状态机通道（同步）：驱动状态流转
  2. WebSocket 通道（异步）：实时推送到前端
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Optional

from .event_types import SafetyEvent, RodMotionEvent, SOPDetectionEvent, HandInteractionEvent

logger = logging.getLogger(__name__)


class EventBus:
    """
    事件总线

    职责:
      1. 接收来自 app 编排层的事件
      2. 过滤无效事件
      3. 缓存最近 N 条事件
      4. 分发给已注册的状态机
      5. 异步广播到 WebSocket（可选）
    """

    def __init__(self, max_cache: int = 100):
        self._state_machines: list = []
        self._broadcaster = None  # 延迟注入 EventBroadcaster
        self._session_id: Optional[str] = None

        self._safety_cache: deque[SafetyEvent] = deque(maxlen=max_cache)
        self._rod_motion_cache: deque[RodMotionEvent] = deque(maxlen=max_cache)
        self._sop_detection_cache: deque[SOPDetectionEvent] = deque(maxlen=max_cache)
        self._hand_interaction_cache: deque[HandInteractionEvent] = deque(maxlen=max_cache)

    def register_state_machine(self, sm) -> None:
        """注册状态机（接收事件分发）"""
        self._state_machines.append(sm)

    def set_broadcaster(self, broadcaster, session_id: str = "default") -> None:
        """
        注入 WebSocket 广播器

        Args:
            broadcaster: EventBroadcaster 实例
            session_id: 关联的会话 ID
        """
        self._broadcaster = broadcaster
        self._session_id = session_id
        logger.info(f"[EventBus] Broadcaster attached for session={session_id}")

    def _broadcast_ai_result(self, event_type: str, data: dict) -> None:
        """内部：异步广播 AI 结果到 WebSocket"""
        if self._broadcaster is None:
            return
        try:
            self._broadcaster.publish_ai_result(
                self._session_id or "default",
                {"event_type": event_type, **data},
            )
        except Exception as e:
            logger.debug(f"[EventBus] WS broadcast error: {e}")

    def _broadcast_state_change(self, old_state: str, new_state: str) -> None:
        """内部：异步广播状态变更到 WebSocket"""
        if self._broadcaster is None:
            return
        try:
            self._broadcaster.publish_state_change(
                self._session_id or "default",
                old_state=old_state,
                new_state=new_state,
            )
        except Exception as e:
            logger.debug(f"[EventBus] WS broadcast error: {e}")

    # ── S0: 劳保事件 ─────────────────────────────────────────────────────────

    def publish_safety(self, event: SafetyEvent) -> None:
        """发布劳保检测事件"""
        if not event.detections:
            return
        self._safety_cache.append(event)

        for sm in self._state_machines:
            old_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            sm.handle_safety_event(event)
            new_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            if old_state != new_state:
                self._broadcast_state_change(old_state, new_state)

        self._broadcast_ai_result("safety", {
            "frame_id": event.frame_id,
            "detections": [
                {"class_name": d.get("class_name", ""), "conf": d.get("conf", 0)}
                for d in event.detections
            ],
        })

    # ── S1/S3: SOP 检测事件 ──────────────────────────────────────────────────

    def publish_sop_detection(self, event: SOPDetectionEvent) -> None:
        """发布 SOP 目标检测事件"""
        if not event.detections:
            return
        self._sop_detection_cache.append(event)

        for sm in self._state_machines:
            old_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            sm.handle_sop_detection(event)
            new_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            if old_state != new_state:
                self._broadcast_state_change(old_state, new_state)

        self._broadcast_ai_result("sop_detection", {
            "frame_id": event.frame_id,
            "detections": [
                {"class_name": d.get("class_name", ""), "conf": d.get("conf", 0)}
                for d in event.detections
            ],
        })

    # ── S2: 手部交互事件 ─────────────────────────────────────────────────────

    def publish_hand_interaction(self, event: HandInteractionEvent) -> None:
        """发布手部-物体交互事件"""
        self._hand_interaction_cache.append(event)

        for sm in self._state_machines:
            old_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            sm.handle_hand_interaction(event)
            new_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            if old_state != new_state:
                self._broadcast_state_change(old_state, new_state)

        self._broadcast_ai_result("hand_interaction", {
            "frame_id": event.frame_id,
            "distance": event.distance,
        })

    # ── S3: 杆运动事件（兼容旧接口）──────────────────────────────────────────

    def publish_rod_motion(self, event: RodMotionEvent) -> None:
        """发布杆运动事件"""
        self._rod_motion_cache.append(event)

        for sm in self._state_machines:
            old_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            sm.handle_rod_motion(event)
            new_state = sm.current_state.value if hasattr(sm, "current_state") else ""
            if old_state != new_state:
                self._broadcast_state_change(old_state, new_state)

    # ── 评分 & 任务完成 ──────────────────────────────────────────────────────

    def publish_score(self, score: int | float, reason: str = "") -> None:
        """发布评分更新"""
        if self._broadcaster is None:
            return
        try:
            self._broadcaster.publish_score_update(
                self._session_id or "default",
                score=score,
                reason=reason,
            )
        except Exception as e:
            logger.debug(f"[EventBus] Score broadcast error: {e}")

    def publish_task_complete(self, result: str = "PASS") -> None:
        """发布任务完成"""
        if self._broadcaster is None:
            return
        try:
            self._broadcaster.publish_task_complete(
                self._session_id or "default",
                result=result,
            )
        except Exception as e:
            logger.debug(f"[EventBus] Task complete broadcast error: {e}")

    # ── 缓存访问 ─────────────────────────────────────────────────────────────

    @property
    def recent_safety_events(self) -> list[SafetyEvent]:
        return list(self._safety_cache)

    @property
    def recent_rod_motion_events(self) -> list[RodMotionEvent]:
        return list(self._rod_motion_cache)

    @property
    def recent_sop_detection_events(self) -> list[SOPDetectionEvent]:
        return list(self._sop_detection_cache)

    @property
    def recent_hand_interaction_events(self) -> list[HandInteractionEvent]:
        return list(self._hand_interaction_cache)

    def clear(self) -> None:
        """清空缓存"""
        self._safety_cache.clear()
        self._rod_motion_cache.clear()
        self._sop_detection_cache.clear()
        self._hand_interaction_cache.clear()
