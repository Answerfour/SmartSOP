"""
Event Bus
─────────
事件总线：接收感知层事件 → 过滤 → 缓存 → 分发给状态机。
"""

from __future__ import annotations

from collections import deque
from typing import Optional

from .event_types import SafetyEvent, RodMotionEvent


class EventBus:
    """
    事件总线

    职责:
      1. 接收来自 app 编排层的事件
      2. 过滤无效事件
      3. 缓存最近 N 条事件
      4. 分发给已注册的状态机

    用法:
        bus = EventBus()
        bus.register_state_machine(sop_state_machine)
        bus.publish_safety(safety_event)
        bus.publish_rod_motion(rod_motion_event)
    """

    def __init__(self, max_cache: int = 100):
        self._state_machines: list = []
        self._safety_cache: deque[SafetyEvent] = deque(maxlen=max_cache)
        self._rod_motion_cache: deque[RodMotionEvent] = deque(maxlen=max_cache)

    def register_state_machine(self, sm) -> None:
        """注册状态机（接收事件分发）"""
        self._state_machines.append(sm)

    def publish_safety(self, event: SafetyEvent) -> None:
        """发布劳保检测事件"""
        if not event.detections:
            return  # 过滤空事件
        self._safety_cache.append(event)
        for sm in self._state_machines:
            sm.handle_safety_event(event)

    def publish_rod_motion(self, event: RodMotionEvent) -> None:
        """发布杆运动事件"""
        self._rod_motion_cache.append(event)
        for sm in self._state_machines:
            sm.handle_rod_motion(event)

    @property
    def recent_safety_events(self) -> list[SafetyEvent]:
        """获取缓存的劳保事件"""
        return list(self._safety_cache)

    @property
    def recent_rod_motion_events(self) -> list[RodMotionEvent]:
        """获取缓存的杆运动事件"""
        return list(self._rod_motion_cache)

    def clear(self) -> None:
        """清空缓存"""
        self._safety_cache.clear()
        self._rod_motion_cache.clear()
