"""
Event Bus
─────────
事件总线：接收感知层事件 → 过滤 → 缓存 → 分发给状态机。
"""

from __future__ import annotations

from collections import deque

from .event_types import SafetyEvent, RodMotionEvent, SOPDetectionEvent, HandInteractionEvent


class EventBus:
    """
    事件总线

    职责:
      1. 接收来自 app 编排层的事件
      2. 过滤无效事件
      3. 缓存最近 N 条事件
      4. 分发给已注册的状态机
    """

    def __init__(self, max_cache: int = 100):
        self._state_machines: list = []
        self._safety_cache: deque[SafetyEvent] = deque(maxlen=max_cache)
        self._rod_motion_cache: deque[RodMotionEvent] = deque(maxlen=max_cache)
        self._sop_detection_cache: deque[SOPDetectionEvent] = deque(maxlen=max_cache)
        self._hand_interaction_cache: deque[HandInteractionEvent] = deque(maxlen=max_cache)

    def register_state_machine(self, sm) -> None:
        """注册状态机（接收事件分发）"""
        self._state_machines.append(sm)

    # ── S0: 劳保事件 ─────────────────────────────────────────────────────────

    def publish_safety(self, event: SafetyEvent) -> None:
        """发布劳保检测事件"""
        if not event.detections:
            return
        self._safety_cache.append(event)
        for sm in self._state_machines:
            sm.handle_safety_event(event)

    # ── S1/S3: SOP 检测事件 ──────────────────────────────────────────────────

    def publish_sop_detection(self, event: SOPDetectionEvent) -> None:
        """发布 SOP 目标检测事件"""
        if not event.detections:
            return
        self._sop_detection_cache.append(event)
        for sm in self._state_machines:
            sm.handle_sop_detection(event)

    # ── S2: 手部交互事件 ─────────────────────────────────────────────────────

    def publish_hand_interaction(self, event: HandInteractionEvent) -> None:
        """发布手部-物体交互事件"""
        self._hand_interaction_cache.append(event)
        for sm in self._state_machines:
            sm.handle_hand_interaction(event)

    # ── S3: 杆运动事件（兼容旧接口）──────────────────────────────────────────

    def publish_rod_motion(self, event: RodMotionEvent) -> None:
        """发布杆运动事件"""
        self._rod_motion_cache.append(event)
        for sm in self._state_machines:
            sm.handle_rod_motion(event)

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
