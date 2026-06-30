"""
Backend Events Package
───────────────────────
事件类型定义 + 事件总线。
"""

from .event_types import SafetyEvent, RodMotionEvent
from .event_bus import EventBus

__all__ = ["SafetyEvent", "RodMotionEvent", "EventBus"]
