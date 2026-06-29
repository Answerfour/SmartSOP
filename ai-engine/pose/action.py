"""
Rod Action Recognition
──────────────────────
高度调节杆行为识别 — 基于 YOLO 杆跟踪 + RTMPose 人体姿态 判定操作状态。

状态机:
    IDLE → LIFTED → INSPECTING → FLIPPED  →  "检查整杆" ✓

触发条件:
    1. LIFTED    : 杆 bbox 中心 Y 从初始位置明显上移
    2. INSPECTING: 人体手腕/手肘抬高至腰部以上，且靠近杆
    3. FLIPPED   : 杆在画面中发生垂直翻转（横杆变竖杆 / 竖杆变横杆）
"""

from __future__ import annotations

from enum import Enum

import numpy as np


class RodAction(str, Enum):
    """杆操作状态"""
    IDLE = "idle"                          # 未操作
    LIFTED = "拿起"                        # 已拿起
    INSPECTING = "检查中"                  # 正在检查
    INSPECTION_COMPLETE = "检查整杆"       # 翻转检查完成


class RodActionAnalyzer:
    """
    高度调节杆动作分析器

    基于杆的运动轨迹 + 人体关键点姿态，判定是否满足"检查整杆"条件。
    """

    def __init__(
        self,
        lift_thresh: float = 20.0,
        flip_ratio_thresh: float = 0.3,
        pose_conf_thresh: float = 0.3,
        proximity_thresh: float = 200.0,
    ):
        """
        Args:
            lift_thresh:         杆 Y 轴上移像素阈值（超过视为拿起，越小越敏感）
            flip_ratio_thresh:   宽高比变化阈值（超过视为垂直翻转）
            pose_conf_thresh:    关键点置信度阈值
            proximity_thresh:    手与杆的最大邻近距离（像素）
        """
        self.lift_thresh = lift_thresh
        self.flip_ratio_thresh = flip_ratio_thresh
        self.pose_conf_thresh = pose_conf_thresh
        self.proximity_thresh = proximity_thresh

        # 杆基准状态
        self._initial_cy: float | None = None
        self._initial_orientation: str | None = None  # "horizontal" | "vertical"

        self._current_action = RodAction.IDLE
        self._is_lifted = False
        self._is_inspecting = False
        self._is_flipped = False
        self._inspection_frame: int | None = None

    # ── 每帧更新 ──────────────────────────────────────────────────────────────

    def update(
        self,
        rod_bbox: np.ndarray,
        person_keypoints: np.ndarray | None,
        frame_id: int,
    ) -> RodAction:
        """
        根据杆位置 + 人体姿态更新动作状态。

        Args:
            rod_bbox:        (x1, y1, x2, y2)
            person_keypoints: (17, 3) 或 None
            frame_id:        当前帧号

        Returns:
            当前动作状态
        """
        cy = (rod_bbox[1] + rod_bbox[3]) / 2
        w = rod_bbox[2] - rod_bbox[0]
        h = rod_bbox[3] - rod_bbox[1]
        orientation = "horizontal" if w > h else "vertical"

        # 首次检测 → 记录基准
        if self._initial_cy is None:
            self._initial_cy = cy
            self._initial_orientation = orientation

        # ── 1. 拿起检测 ───────────────────────────────────────────────────────
        if not self._is_lifted:
            if (self._initial_cy - cy) > self.lift_thresh:
                self._is_lifted = True

        # ── 2. 检查姿态检测 ──────────────────────────────────────────────────
        if self._is_lifted and person_keypoints is not None:
            self._is_inspecting = self._check_inspection_pose(
                person_keypoints, rod_bbox
            )

        # ── 3. 垂直翻转检测 ──────────────────────────────────────────────────────
        if self._is_lifted:
            if self._check_flip(orientation):
                self._is_flipped = True

        # ── 状态机判定 ────────────────────────────────────────────────────────
        if self._is_lifted and self._is_inspecting and self._is_flipped:
            self._current_action = RodAction.INSPECTION_COMPLETE
            self._inspection_frame = frame_id
        elif self._is_lifted and self._is_inspecting:
            self._current_action = RodAction.INSPECTING
        elif self._is_lifted:
            self._current_action = RodAction.LIFTED
        else:
            self._current_action = RodAction.IDLE

        return self._current_action

    def reset(self) -> None:
        """重置状态（新跟踪 ID 时调用）"""
        self._initial_cy = None
        self._initial_orientation = None
        self._current_action = RodAction.IDLE
        self._is_lifted = False
        self._is_inspecting = False
        self._is_flipped = False
        self._inspection_frame = None

    # ── 姿态判定 ──────────────────────────────────────────────────────────────

    def _check_inspection_pose(
        self,
        kpts: np.ndarray,
        rod_bbox: np.ndarray,
    ) -> bool:
        """
        判定人体是否表现出检查姿态:
          - 手腕/手肘在髋部以上
          - 手靠近杆的位置
        """
        # COCO 索引: 7/8=肘, 9/10=腕, 11/12=髋
        hip_y = np.mean([kpts[11, 1], kpts[12, 1]])
        hip_conf = min(kpts[11, 2], kpts[12, 2])
        if hip_conf < self.pose_conf_thresh:
            return False

        rod_cx = (rod_bbox[0] + rod_bbox[2]) / 2
        rod_cy = (rod_bbox[1] + rod_bbox[3]) / 2

        for wrist_idx in (9, 10):
            if kpts[wrist_idx, 2] < self.pose_conf_thresh:
                continue
            hand_y = kpts[wrist_idx, 1]
            hand_x = kpts[wrist_idx, 0]

            # 手在髋部以上
            if hand_y >= hip_y:
                continue

            # 手靠近杆
            dist = np.sqrt((hand_x - rod_cx) ** 2 + (hand_y - rod_cy) ** 2)
            if dist < self.proximity_thresh:
                return True

        return False

    # ── 垂直翻转检测 ──────────────────────────────────────────────────────────────

    def _check_flip(self, current_orientation: str) -> bool:
        """
        检测杆是否发生垂直翻转（横杆变竖杆 / 竖杆变横杆）。
        
        当杆的朝向从 horizontal 变为 vertical，或从 vertical 变为 horizontal 时，
        认为发生了翻转。
        """
        if self._initial_orientation is None:
            return False

        # 朝向发生变化即为翻转
        if current_orientation != self._initial_orientation:
            return True

        return False

    # ── 工具方法 ──────────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        """返回当前状态字典（供 HUD / 终端输出）"""
        return {
            "action": self._current_action.value,
            "is_lifted": self._is_lifted,
            "is_inspecting": self._is_inspecting,
            "is_flipped": self._is_flipped,
        }

    @property
    def current_action(self) -> RodAction:
        return self._current_action
