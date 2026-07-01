"""
SOP States
──────────
标准作业流程状态枚举 INIT → S0 → S7。
"""

from __future__ import annotations

from enum import Enum


class SOPState(str, Enum):
    INIT_IDLE = "等待检测"
    S0_SAFETY_CHECK = "S0: 劳保检查"
    S1_DISASSEMBLE_LEVER = "S1: 拆卸杠杆"
    S2_CLEAN_BALL_JOINT = "S2: 清洁球头"
    S3_INSPECT_ROD = "S3: 检查整杆"
    S4_ASSEMBLE_BALL_JOINT = "S4: 装配球头"
    S5_ASSEMBLE_SLEEVE = "S5: 装配套筒"
    S6_ASSEMBLE_LEVER = "S6: 组装杠杆"
    S7_FINISHED = "S7: 完成"


# ── 状态顺序表（用于严格顺序校验）───────────────────────────────────────────
STATE_ORDER = [
    SOPState.INIT_IDLE,
    SOPState.S0_SAFETY_CHECK,
    SOPState.S1_DISASSEMBLE_LEVER,
    SOPState.S2_CLEAN_BALL_JOINT,
    SOPState.S3_INSPECT_ROD,
    SOPState.S4_ASSEMBLE_BALL_JOINT,
    SOPState.S5_ASSEMBLE_SLEEVE,
    SOPState.S6_ASSEMBLE_LEVER,
    SOPState.S7_FINISHED,
]
