"""
Rod Action Recognition
──────────────────────
高度调节杆行为识别 — 基于 YOLO 杆跟踪 判定操作状态。

状态机:
    IDLE → "检查整杆" ✓

触发条件（任一满足即可）:
    1. 杆 bbox 中心 Y 从初始位置明显上移（超过 lift_thresh 像素）
    2. 杆方向变化（水平→竖直 或 竖直→水平 = 杆被人操作过）
"""

from __future__ import annotations

from enum import Enum

import numpy as np


class RodAction(str, Enum):
    """杆操作状态"""
    IDLE = "idle"                          # 未操作
    INSPECTION_COMPLETE = "检查整杆"       # 检查整杆


class RodActionAnalyzer:
    """
    高度调节杆动作分析器

    基于杆的运动轨迹判定是否执行了"检查整杆"操作。
    触发条件: Y轴上移超过阈值 或 方向发生变化。
    """

    def __init__(
        self,
        lift_thresh: float = 10.0,
    ):
        """
        Args:
            lift_thresh:  杆 Y 轴上移像素阈值（超过视为移动，越小越敏感）
        """
        self.lift_thresh = lift_thresh

        # 杆基准状态
        self._initial_cy: float | None = None
        self._initial_orientation: str | None = None  # "horizontal" | "vertical"

        self._current_action = RodAction.IDLE

    # ── 每帧更新 ──────────────────────────────────────────────────────────────

    def update(
        self,
        rod_bbox: np.ndarray,
        person_keypoints: np.ndarray | None,
        frame_id: int,
    ) -> RodAction:
        """
        根据杆位置更新动作状态。

        Args:
            rod_bbox:         (x1, y1, x2, y2)
            person_keypoints: (17, 3) 或 None（保留参数兼容，未使用）
            frame_id:         当前帧号

        Returns:
            当前动作状态
        """
        if self._current_action == RodAction.INSPECTION_COMPLETE:
            return self._current_action

        cy = (rod_bbox[1] + rod_bbox[3]) / 2
        w = rod_bbox[2] - rod_bbox[0]
        h = rod_bbox[3] - rod_bbox[1]
        orientation = "horizontal" if w > h else "vertical"

        # 首次检测 → 记录基准
        if self._initial_cy is None:
            self._initial_cy = cy
            self._initial_orientation = orientation

        # 拿起检测（两种方式，任一满足即可）
        # 方式A: Y轴上移超过阈值
        y_lifted = (self._initial_cy - cy) > self.lift_thresh
        # 方式B: 方向变化（水平→竖直 或 竖直→水平 = 杆被人操作过）
        orientation_changed = (
            self._initial_orientation is not None
            and orientation != self._initial_orientation
        )
        if y_lifted or orientation_changed:
            self._current_action = RodAction.INSPECTION_COMPLETE

        return self._current_action

    def reset(self) -> None:
        """重置状态（新跟踪 ID 时调用）"""
        self._initial_cy = None
        self._initial_orientation = None
        self._current_action = RodAction.IDLE

    # ── 工具方法 ──────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        """返回当前状态字典（供 HUD / 终端输出）"""
        return {
            "action": self._current_action.value,
        }

    @property
    def current_action(self) -> RodAction:
        return self._current_action
