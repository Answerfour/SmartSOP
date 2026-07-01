"""
SmartSOP Backend
────────────────
状态机 + 事件系统 + 规则引擎 + 评分系统 + FastAPI REST API + WebRTC + WebSocket
"""

from .state_machine import SOPState, SOPStateMachine
from .events import SafetyEvent, RodMotionEvent, EventBus, SOPDetectionEvent, HandInteractionEvent
from .rules import RulesEngine
from .config import Settings
from .reports import ReportGenerator
from .api import create_app
from .websocket.broadcaster import EventBroadcaster, get_broadcaster

__all__ = [
    "SOPState",
    "SOPStateMachine",
    "SafetyEvent",
    "RodMotionEvent",
    "SOPDetectionEvent",
    "HandInteractionEvent",
    "EventBus",
    "RulesEngine",
    "Settings",
    "ReportGenerator",
    "create_app",
    "EventBroadcaster",
    "get_broadcaster",
]
