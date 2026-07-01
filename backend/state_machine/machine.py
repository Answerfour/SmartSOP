"""
SOP State Machine
──────────────────
标准作业流程状态机 INIT → S0 → S7，严格顺序执行，不允许跳跃。

已实现的状态转换：
  INIT: 初始等待 — 收到第一个检测结果后自动进入 S0
  S0: 劳保检查 — 检测到 >= min_ppe_count 种 PPE，连续 N 帧确认 → 通过
  S1: 拆卸杠杆 — lever 与 rod 中心距离超过阈值，连续 N 帧确认 → 通过
  S2: 清洁球头 — 手部关键点与 detergent bbox 距离低于阈值，连续 N 帧确认 → 通过
  S3: 检查整杆 — 检测到 rod 方向变化或位置提升，连续 N 帧确认 → 通过

参数从 backend/config/rules.yaml 读取（通过 Settings）。
"""

from __future__ import annotations

import math

from .states import SOPState, STATE_ORDER
from ..events.event_types import (
    SafetyEvent, RodMotionEvent, SOPDetectionEvent, HandInteractionEvent,
)
from ..config.settings import Settings


def _bbox_center(bbox) -> tuple[float, float]:
    """计算 bbox 中心点"""
    return ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)


def _euclidean_dist(p1, p2) -> float:
    """欧氏距离"""
    return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)


class SOPStateMachine:
    """
    SOP 严格顺序状态机

    事件驱动：
      - handle_safety_event(event)       → INIT→S0 / S0 劳保检查
      - handle_sop_detection(event)       → S1 拆卸杠杆 / S3 检查整杆
      - handle_hand_interaction(event)    → S2 清洁球头
      - handle_rod_motion(event)          → S3 检查整杆（兼容旧接口）
    """

    def __init__(self, settings: Settings | None = None):
        if settings is None:
            settings = Settings.from_yaml()

        sop = settings.sop
        self._current_idx: int = 0  # STATE_ORDER[0] = INIT_IDLE

        # ── S0 参数 ──
        self._min_ppe_count = sop.min_ppe_count
        self._safety_confirm_frames = sop.safety_confirm_frames
        self._safety_consecutive = 0
        self._safety_passed = False

        # ── S1 参数 ──
        self._lever_sep_thresh = sop.lever_rod_separation_thresh
        self._lever_confirm_frames = sop.lever_confirm_frames
        self._lever_consecutive = 0
        self._lever_passed = False

        # ── S2 参数 ──
        self._hand_dist_thresh = sop.hand_detergent_dist_thresh
        self._clean_confirm_frames = sop.clean_confirm_frames
        self._clean_consecutive = 0
        self._clean_passed = False

        # ── S3 参数 ──
        self._rod_lift_thresh = sop.rod_lift_threshold
        self._rod_confirm_frames = sop.rod_confirm_frames
        self._rod_initial_cy: float | None = None
        self._rod_initial_orientation: str | None = None
        self._rod_inspection_done = False
        self._rod_consecutive = 0  # S3 连续帧确认计数器

        # ── 通用 ──
        self.events_log: list[dict] = []
        self._state_start_times: dict[str, float | None] = {}

    @property
    def current_state(self) -> SOPState:
        return STATE_ORDER[self._current_idx]

    @property
    def is_finished(self) -> bool:
        return self.current_state == SOPState.S7_FINISHED

    # ── S0: 劳保检查 ──────────────────────────────────────────────────────────

    def handle_safety_event(self, event: SafetyEvent) -> SOPState:
        # INIT → S0: 收到第一个安全检测事件时自动启动
        if self.current_state == SOPState.INIT_IDLE:
            self._advance_state()
            self.events_log.append({
                "state": "INIT_IDLE",
                "action": "started",
                "frame_id": event.frame_id,
            })
            # 继续处理 S0 逻辑（fall through）

        if self.current_state != SOPState.S0_SAFETY_CHECK:
            return self.current_state
        if self._safety_passed:
            return self.current_state

        if "S0" not in self._state_start_times:
            self._state_start_times["S0"] = getattr(event, "timestamp", None)

        unique_classes: set[int] = set()
        for det in event.detections:
            unique_classes.add(det["class_id"])

        ppe_count = len(unique_classes)

        if ppe_count >= self._min_ppe_count:
            self._safety_consecutive += 1
        else:
            self._safety_consecutive = 0

        if self._safety_consecutive >= self._safety_confirm_frames:
            self._safety_passed = True
            self._advance_state()
            self.events_log.append({
                "state": "S0_SAFETY_CHECK",
                "action": "passed",
                "frame_id": event.frame_id,
                "ppe_count": ppe_count,
                "items": sorted(unique_classes),
            })

        return self.current_state

    # ── S1: 拆卸杠杆 ──────────────────────────────────────────────────────────

    def handle_sop_detection(self, event: SOPDetectionEvent) -> SOPState:
        # ── S1: 拆卸杠杆 ──
        if self.current_state == SOPState.S1_DISASSEMBLE_LEVER and not self._lever_passed:
            if "S1" not in self._state_start_times:
                self._state_start_times["S1"] = event.timestamp

            levers = [d for d in event.detections if d["class_name"] == "lever"]
            rods = [d for d in event.detections if d["class_name"] == "rod"]

            if levers and rods:
                lever_center = _bbox_center(levers[0]["bbox"])
                rod_center = _bbox_center(rods[0]["bbox"])
                distance = _euclidean_dist(lever_center, rod_center)

                if distance > self._lever_sep_thresh:
                    self._lever_consecutive += 1
                else:
                    self._lever_consecutive = 0
            else:
                if rods and not levers:
                    self._lever_consecutive += 1
                else:
                    self._lever_consecutive = 0

            if self._lever_consecutive >= self._lever_confirm_frames:
                self._lever_passed = True
                self._advance_state()
                self.events_log.append({
                    "state": "S1_DISASSEMBLE_LEVER",
                    "action": "passed",
                    "frame_id": event.frame_id,
                    "timestamp": event.timestamp,
                })

        # ── S3: 检查整杆 ──
        if self.current_state == SOPState.S3_INSPECT_ROD and not self._rod_inspection_done:
            if "S3" not in self._state_start_times:
                self._state_start_times["S3"] = event.timestamp

            rods = [d for d in event.detections if d["class_name"] == "rod"]
            if rods:
                rod_bbox = rods[0]["bbox"]
                cy = (rod_bbox[1] + rod_bbox[3]) / 2
                if self._rod_initial_cy is None:
                    self._rod_initial_cy = cy
                    w = rod_bbox[2] - rod_bbox[0]
                    h = rod_bbox[3] - rod_bbox[1]
                    self._rod_initial_orientation = "horizontal" if w > h else "vertical"

                y_lifted = (self._rod_initial_cy - cy) > self._rod_lift_thresh
                w = rod_bbox[2] - rod_bbox[0]
                h = rod_bbox[3] - rod_bbox[1]
                curr_orient = "horizontal" if w > h else "vertical"
                orient_changed = curr_orient != self._rod_initial_orientation

                if y_lifted or orient_changed:
                    self._rod_consecutive += 1
                else:
                    self._rod_consecutive = 0

                if self._rod_consecutive >= self._rod_confirm_frames:
                    self._rod_inspection_done = True
                    self._advance_state()
                    self.events_log.append({
                        "state": "S3_INSPECT_ROD",
                        "action": "passed",
                        "frame_id": event.frame_id,
                        "timestamp": event.timestamp,
                        "trigger": "y_lifted" if y_lifted else "orientation_changed",
                    })

        return self.current_state

    # ── S2: 清洁球头 ──────────────────────────────────────────────────────────

    def handle_hand_interaction(self, event: HandInteractionEvent) -> SOPState:
        if self.current_state != SOPState.S2_CLEAN_BALL_JOINT:
            return self.current_state
        if self._clean_passed:
            return self.current_state

        if "S2" not in self._state_start_times:
            self._state_start_times["S2"] = event.timestamp

        if event.distance < self._hand_dist_thresh:
            self._clean_consecutive += 1
        else:
            self._clean_consecutive = 0

        if self._clean_consecutive >= self._clean_confirm_frames:
            self._clean_passed = True
            self._advance_state()
            self.events_log.append({
                "state": "S2_CLEAN_BALL_JOINT",
                "action": "passed",
                "frame_id": event.frame_id,
                "timestamp": event.timestamp,
                "min_distance": event.distance,
            })

        return self.current_state

    # ── S3: 检查整杆（兼容旧 RodMotionEvent 接口）─────────────────────────────

    def handle_rod_motion(self, event: RodMotionEvent) -> SOPState:
        if self.current_state != SOPState.S3_INSPECT_ROD:
            return self.current_state
        if self._rod_inspection_done:
            return self.current_state

        if "S3" not in self._state_start_times:
            self._state_start_times["S3"] = None

        if self._rod_initial_cy is None:
            cy = (event.bbox[1] + event.bbox[3]) / 2
            self._rod_initial_cy = cy
            self._rod_initial_orientation = event.orientation

        cy = (event.bbox[1] + event.bbox[3]) / 2
        y_lifted = (self._rod_initial_cy - cy) > self._rod_lift_thresh
        orientation_changed = event.orientation_changed

        if y_lifted or orientation_changed:
            self._rod_consecutive += 1
        else:
            self._rod_consecutive = 0

        if self._rod_consecutive >= self._rod_confirm_frames:
            self._rod_inspection_done = True
            self._advance_state()
            self.events_log.append({
                "state": "S3_INSPECT_ROD",
                "action": "passed",
                "frame_id": event.frame_id,
                "trigger": "y_lifted" if y_lifted else "orientation_changed",
            })

        return self.current_state

    # ── 预留接口 (S4-S6) ─────────────────────────────────────────────────────

    def handle_disassemble_event(self, event) -> SOPState:
        return self.current_state

    def handle_clean_event(self, event) -> SOPState:
        return self.current_state

    def handle_assemble_ball_event(self, event) -> SOPState:
        return self.current_state

    def handle_assemble_sleeve_event(self, event) -> SOPState:
        return self.current_state

    def handle_assemble_lever_event(self, event) -> SOPState:
        return self.current_state

    # ── S7: 完成 ──────────────────────────────────────────────────────────────

    def mark_finished(self) -> SOPState:
        self._current_idx = len(STATE_ORDER) - 1
        return self.current_state

    # ── 内部工具 ──────────────────────────────────────────────────────────────

    def _advance_state(self) -> None:
        if self._current_idx < len(STATE_ORDER) - 1:
            self._current_idx += 1

    def get_safety_status(self) -> dict:
        return {
            "passed": self._safety_passed,
            "consecutive_frames": self._safety_consecutive,
            "min_ppe_count": self._min_ppe_count,
        }

    def get_lever_status(self) -> dict:
        return {"passed": self._lever_passed, "consecutive_frames": self._lever_consecutive}

    def get_clean_status(self) -> dict:
        return {"passed": self._clean_passed, "consecutive_frames": self._clean_consecutive}

    def get_rod_status(self) -> dict:
        return {
            "inspection_done": self._rod_inspection_done,
            "initial_cy": self._rod_initial_cy,
            "initial_orientation": self._rod_initial_orientation,
        }

    def get_state_start_time(self, state_name: str) -> float | None:
        return self._state_start_times.get(state_name)
