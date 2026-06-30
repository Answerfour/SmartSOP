"""
AI Engine Utilities (Pure Math)
────────────────────────────────
纯数学工具函数，不做任何业务判断。
"""

from __future__ import annotations

import numpy as np


def compute_rod_motion(
    prev_bbox: np.ndarray | list | tuple,
    curr_bbox: np.ndarray | list | tuple,
) -> dict:
    """
    计算杆从 prev_bbox 到 curr_bbox 的运动特征（纯数学，不做判断）。

    Args:
        prev_bbox: (x1, y1, x2, y2) 上一帧杆 bbox
        curr_bbox: (x1, y1, x2, y2) 当前帧杆 bbox

    Returns:
        {
            "delta_cx": float,          # X 中心位移
            "delta_cy": float,          # Y 中心位移（负值=上移）
            "orientation": str,         # "horizontal" | "vertical"
            "orientation_changed": bool # 方向是否发生变化
        }
    """
    prev = np.asarray(prev_bbox, dtype=np.float64)
    curr = np.asarray(curr_bbox, dtype=np.float64)

    prev_cx = (prev[0] + prev[2]) / 2
    prev_cy = (prev[1] + prev[3]) / 2
    curr_cx = (curr[0] + curr[2]) / 2
    curr_cy = (curr[1] + curr[3]) / 2

    prev_w = prev[2] - prev[0]
    prev_h = prev[3] - prev[1]
    curr_w = curr[2] - curr[0]
    curr_h = curr[3] - curr[1]

    prev_orientation = "horizontal" if prev_w > prev_h else "vertical"
    curr_orientation = "horizontal" if curr_w > curr_h else "vertical"

    return {
        "delta_cx": float(curr_cx - prev_cx),
        "delta_cy": float(curr_cy - prev_cy),
        "orientation": curr_orientation,
        "orientation_changed": curr_orientation != prev_orientation,
    }
