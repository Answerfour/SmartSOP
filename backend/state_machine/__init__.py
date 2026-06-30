"""
SOP State Machine Package
──────────────────────────
SOP 状态枚举 + 状态机。
"""

from .states import SOPState, STATE_ORDER
from .machine import SOPStateMachine

__all__ = ["SOPState", "STATE_ORDER", "SOPStateMachine"]
