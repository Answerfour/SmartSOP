"""
SOP State Machine
──────────────────
标准作业流程状态机 S0 → S1 → S2 → S3，严格顺序执行，S3 为终态。

状态转换流程：
  S0_SAFETY_CHECK:     PPE ≥ min_ppe_count 种连续 N 帧确认 → S1
  S1_DISASSEMBLE_LEVER: detergent 出现并静止 N 帧 → S2
  S2_CLEAN_BALL_JOINT: rod 变为垂直方向连续 N 帧确认 → S3
  S3_INSPECT_ROD:      终态，保持不再流转

每个状态转换时自动保存截图（由 render 层实现）。
每次运行创建独立截图子目录（由 runner 层设置 run_snapshot_dir）。
参数从 backend/config/rules.yaml 读取（通过 Settings）。
"""

from __future__ import annotations

import math
from pathlib import Path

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


def _is_rod_vertical(bbox) -> bool:
    """判断 rod bbox 是否为垂直方向（高 > 宽）"""
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    return h > w


class SOPStateMachine:
    """
    SOP 严格顺序状态机

    事件驱动：
      - handle_safety_event(event)       → S0 劳保检查
      - handle_sop_detection(event)       → S1 detergent静止 / S2 rod垂直

    状态感知检测过滤：
      - active_detection_classes          → 当前状态应接收的检测类别
      - pop_pending_snapshot()            → 获取待保存的快照请求

    运行截图目录：
      - set_run_snapshot_dir(path)        → 设置本次运行的截图子目录
    """

    def __init__(self, settings: Settings | None = None):
        if settings is None:
            settings = Settings.from_yaml()

        sop = settings.sop
        self._current_idx: int = 0  # STATE_ORDER[0] = S0_SAFETY_CHECK

        # ── S0 参数 ──
        self._min_ppe_count = sop.min_ppe_count
        self._safety_confirm_frames = sop.safety_confirm_frames
        self._safety_consecutive = 0
        self._safety_passed = False

        # ── S1 参数: detergent 出现并静止 N 帧 → S2 ──
        self._detergent_still_thresh = sop.detergent_still_thresh
        self._detergent_still_frames = sop.detergent_still_frames
        self._detergent_last_center: tuple[float, float] | None = None
        self._detergent_still_count = 0

        # ── S2 参数: rod 垂直连续确认 N 帧 → S3 ──
        self._rod_vertical_confirm_frames = sop.rod_vertical_confirm_frames
        self._rod_vertical_consecutive = 0

        # ── 通用 ──
        self.events_log: list[dict] = []
        self._state_start_times: dict[str, float | None] = {}
        self._pending_snapshot_request: dict | None = None
        self._run_snapshot_dir: Path | None = None

    @property
    def current_state(self) -> SOPState:
        return STATE_ORDER[self._current_idx]

    @property
    def is_finished(self) -> bool:
        return self.current_state == SOPState.S7_FINISHED

    @property
    def run_snapshot_dir(self) -> Path | None:
        return self._run_snapshot_dir

    def set_run_snapshot_dir(self, path: Path) -> None:
        """设置本次运行的截图子目录"""
        self._run_snapshot_dir = path

    # ── S0: 劳保检查 ──────────────────────────────────────────────────────────

    def handle_safety_event(self, event: SafetyEvent) -> SOPState:
        """
        S0_SAFETY_CHECK: 检测 PPE ≥ min_ppe_count 种，连续 N 帧确认后 → S1。
        """
        if self.current_state == SOPState.S0_SAFETY_CHECK:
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
                self._request_snapshot("S0_劳保检查完成")
                self._advance_state()  # S0 → S1
                self.events_log.append({
                    "state": "S0_SAFETY_CHECK",
                    "action": "safety_passed",
                    "frame_id": event.frame_id,
                    "ppe_count": ppe_count,
                    "items": sorted(unique_classes),
                })

        return self.current_state

    # ── S1/S2: SOP 检测事件 ────────────────────────────────────────────

    def handle_sop_detection(self, event: SOPDetectionEvent) -> SOPState:
        # ── S1: detergent 出现并静止 N 帧 → S2 ────────────────────────
        if self.current_state == SOPState.S1_DISASSEMBLE_LEVER:
            if "S1" not in self._state_start_times:
                self._state_start_times["S1"] = event.timestamp

            detergents = [d for d in event.detections if d["class_name"] == "detergent"]
            if detergents:
                det_center = _bbox_center(detergents[0]["bbox"])
                if self._detergent_last_center is not None:
                    movement = _euclidean_dist(det_center, self._detergent_last_center)
                    if movement < self._detergent_still_thresh:
                        self._detergent_still_count += 1
                    else:
                        self._detergent_still_count = 0
                else:
                    # 首次出现 detergent，计为第 1 帧静止
                    self._detergent_still_count = 1
                self._detergent_last_center = det_center

                if self._detergent_still_count >= self._detergent_still_frames:
                    self._request_snapshot("S1_detergent静止触发")
                    self._advance_state()  # S1 → S2
                    # 重置 detergent 静止计数（S2 可能需要）
                    self._detergent_still_count = 0
                    self._detergent_last_center = None
                    self.events_log.append({
                        "state": "S1_DISASSEMBLE_LEVER",
                        "action": "detergent_still_trigger",
                        "frame_id": event.frame_id,
                        "timestamp": event.timestamp,
                        "still_frames": self._detergent_still_frames,
                    })

        # ── S2: rod 垂直连续 N 帧 → S3 ─────────────────────────────────
        elif self.current_state == SOPState.S2_CLEAN_BALL_JOINT:
            if "S2" not in self._state_start_times:
                self._state_start_times["S2"] = event.timestamp

            rods = [d for d in event.detections if d["class_name"] == "rod"]
            if rods:
                rod_bbox = rods[0]["bbox"]
                if _is_rod_vertical(rod_bbox):
                    self._rod_vertical_consecutive += 1
                else:
                    self._rod_vertical_consecutive = 0

                if self._rod_vertical_consecutive >= self._rod_vertical_confirm_frames:
                    self._request_snapshot("S2_rod垂直触发")
                    self._advance_state()  # S2 → S3
                    self.events_log.append({
                        "state": "S2_CLEAN_BALL_JOINT",
                        "action": "rod_vertical_trigger",
                        "frame_id": event.frame_id,
                        "timestamp": event.timestamp,
                        "vertical_frames": self._rod_vertical_confirm_frames,
                    })

        # S3: 终态，不做任何状态流转
        # 仅记录日志供检查回溯
        elif self.current_state == SOPState.S3_INSPECT_ROD:
            if "S3" not in self._state_start_times:
                self._state_start_times["S3"] = event.timestamp

        return self.current_state

    # ── 兼容旧接口（不再触发状态转换）──────────────────────────────────────────

    def handle_hand_interaction(self, event: HandInteractionEvent) -> SOPState:
        """手部交互事件（保留接口，不触发状态转换）"""
        return self.current_state

    def handle_rod_motion(self, event: RodMotionEvent) -> SOPState:
        """杆运动事件（保留接口，不触发状态转换）"""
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

    # ── 状态感知检测过滤 ──────────────────────────────────────────────────

    @property
    def active_detection_classes(self) -> set[str]:
        """
        当前状态应接收的 SOP 检测类别。
        感知层应据此过滤输出，确保每个状态只处理相关目标。
        """
        state = self.current_state
        if state == SOPState.S0_SAFETY_CHECK:
            return {"rod", "lever"}
        elif state == SOPState.S1_DISASSEMBLE_LEVER:
            return {"rod", "lever", "detergent"}
        elif state == SOPState.S2_CLEAN_BALL_JOINT:
            return {"rod", "detergent"}
        elif state == SOPState.S3_INSPECT_ROD:
            return {"rod"}
        else:
            return {"rod"}

    def pop_pending_snapshot(self) -> dict | None:
        """获取并清除待保存的快照请求（含自定义标签）"""
        req = self._pending_snapshot_request
        self._pending_snapshot_request = None
        return req

    def _request_snapshot(self, label: str) -> None:
        """设置快照请求（由 render 层消费）"""
        self._pending_snapshot_request = {"label": label}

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
        return {
            "detergent_still_count": self._detergent_still_count,
            "detergent_still_frames": self._detergent_still_frames,
        }

    def get_clean_status(self) -> dict:
        return {
            "rod_vertical_consecutive": self._rod_vertical_consecutive,
            "rod_vertical_confirm_frames": self._rod_vertical_confirm_frames,
        }

    def get_rod_status(self) -> dict:
        return {
            "state": self.current_state.value,
            "is_terminal": self.current_state == SOPState.S3_INSPECT_ROD,
        }

    def get_state_start_time(self, state_name: str) -> float | None:
        return self._state_start_times.get(state_name)
