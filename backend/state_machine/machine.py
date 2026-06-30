"""
SOP State Machine
──────────────────
标准作业流程状态机 S0 → S7，严格顺序执行，不允许跳跃。

已实现的状态转换：
  S0: 劳保检查 — 所有必需 PPE 在连续 N 帧中被检测到 → 通过
  S3: 检查整杆 — 杆 orientation 变化或 Y 轴上移超过阈值 → 通过

参数从 backend/config/rules.yaml 读取（通过 Settings）。
"""

from __future__ import annotations

from .states import SOPState, STATE_ORDER
from ..events.event_types import SafetyEvent, RodMotionEvent
from ..config.settings import Settings


class SOPStateMachine:
    """
    SOP 严格顺序状态机

    事件驱动：
      - handle_safety_event(event) → 处理劳保检测事件（S0）
      - handle_rod_motion(event)   → 处理杆运动事件（S3）
      - handle_disassemble(event)  → S1 拆卸杠杆（预留）
      - handle_clean(event)        → S2 清洁球头（预留）
      - handle_assemble_ball(event) → S4 装配球头（预留）
      - handle_assemble_sleeve(event) → S5 装配套筒（预留）
      - handle_assemble_lever(event) → S6 组装杠杆（预留）
    """

    def __init__(
        self,
        settings: Settings | None = None,
        required_items: set[int] | None = None,
        confirm_frames: int | None = None,
        lift_thresh: float | None = None,
    ):
        """
        Args:
            settings:       全局配置（优先使用），None 时从 rules.yaml 加载
            required_items: 必需检测的 PPE 类别 ID 集合（覆盖 settings）
            confirm_frames: 连续检测帧数阈值（覆盖 settings）
            lift_thresh:    杆 Y 轴上移像素阈值（覆盖 settings）
        """
        if settings is None:
            settings = Settings.from_yaml()

        self._current_idx: int = 0
        self._required_items = (
            required_items
            if required_items is not None
            else set(settings.sop.required_ppe_items)
        )
        self._confirm_frames = (
            confirm_frames
            if confirm_frames is not None
            else settings.sop.safety_confirm_frames
        )
        self._lift_thresh = (
            lift_thresh
            if lift_thresh is not None
            else settings.sop.rod_lift_threshold
        )

        # S0 劳保检查状态
        self._safety_frame_counts: dict[int, int] = {cid: 0 for cid in self._required_items}
        self._safety_confirmed_items: set[int] = set()
        self._safety_passed = False

        # S3 检查整杆状态
        self._rod_initial_cy: float | None = None
        self._rod_initial_orientation: str | None = None
        self._rod_inspection_done = False

        # 事件日志
        self.events_log: list[dict] = []

    @property
    def current_state(self) -> SOPState:
        return STATE_ORDER[self._current_idx]

    @property
    def is_finished(self) -> bool:
        return self.current_state == SOPState.S7_FINISHED

    # ── S0: 劳保检查 ──────────────────────────────────────────────────────────

    def handle_safety_event(self, event: SafetyEvent) -> SOPState:
        """
        处理劳保检测事件。
        所有必需 PPE 在连续 N 帧中被检测到 → 通过 S0 → 进入 S1。
        """
        if self.current_state != SOPState.S0_SAFETY_CHECK:
            return self.current_state
        if self._safety_passed:
            return self.current_state

        # 统计本帧检测到的各类别
        detected_classes: set[int] = set()
        for det in event.detections:
            detected_classes.add(det["class_id"])

        # 更新连续帧计数
        for cid in self._required_items:
            if cid in detected_classes:
                self._safety_frame_counts[cid] += 1
            else:
                self._safety_frame_counts[cid] = 0

            if self._safety_frame_counts[cid] >= self._confirm_frames:
                self._safety_confirmed_items.add(cid)

        # 全部确认 → 通过
        missing = self._required_items - self._safety_confirmed_items
        if len(missing) == 0:
            self._safety_passed = True
            self._advance_state()
            self.events_log.append({
                "state": "S0_SAFETY_CHECK",
                "action": "passed",
                "frame_id": event.frame_id,
            })

        return self.current_state

    # ── S1: 拆卸杠杆（预留）──────────────────────────────────────────────────

    def handle_disassemble_event(self, event) -> SOPState:
        """S1 拆卸杠杆 — 预留接口，当前不实现"""
        # TODO: 检测扳手 + 手部操作 + 杠杆分离
        return self.current_state

    # ── S2: 清洁球头（预留）──────────────────────────────────────────────────

    def handle_clean_event(self, event) -> SOPState:
        """S2 清洁球头 — 预留接口，当前不实现"""
        # TODO: 检测球头 + 清洁动作（手接触+停留）
        return self.current_state

    # ── S3: 检查整杆 ──────────────────────────────────────────────────────────

    def handle_rod_motion(self, event: RodMotionEvent) -> SOPState:
        """
        处理杆运动事件。
        杆 orientation 变化或 Y 轴上移超过阈值 → 通过 S3 → 进入 S4。
        """
        if self.current_state != SOPState.S3_INSPECT_ROD:
            return self.current_state
        if self._rod_inspection_done:
            return self.current_state

        # 首次收到 → 记录基准
        if self._rod_initial_cy is None:
            cy = (event.bbox[1] + event.bbox[3]) / 2
            self._rod_initial_cy = cy
            self._rod_initial_orientation = event.orientation

        # 检测触发条件
        cy = (event.bbox[1] + event.bbox[3]) / 2
        y_lifted = (self._rod_initial_cy - cy) > self._lift_thresh
        orientation_changed = event.orientation_changed

        if y_lifted or orientation_changed:
            self._rod_inspection_done = True
            self._advance_state()
            self.events_log.append({
                "state": "S3_INSPECT_ROD",
                "action": "passed",
                "frame_id": event.frame_id,
                "trigger": "y_lifted" if y_lifted else "orientation_changed",
            })

        return self.current_state

    # ── S4: 装配球头（预留）──────────────────────────────────────────────────

    def handle_assemble_ball_event(self, event) -> SOPState:
        """S4 装配球头 — 预留接口，当前不实现"""
        # TODO: 球头 + 手部操作 + 装配动作
        return self.current_state

    # ── S5: 装配套筒（预留）──────────────────────────────────────────────────

    def handle_assemble_sleeve_event(self, event) -> SOPState:
        """S5 装配套筒 — 预留接口，当前不实现"""
        # TODO: 套筒 + 工具 + 装配行为
        return self.current_state

    # ── S6: 组装杠杆（预留）──────────────────────────────────────────────────

    def handle_assemble_lever_event(self, event) -> SOPState:
        """S6 组装杠杆 — 预留接口，当前不实现"""
        # TODO: 杠杆整体装配完成 + 固定动作
        return self.current_state

    # ── S7: 完成 ──────────────────────────────────────────────────────────────

    def mark_finished(self) -> SOPState:
        """手动标记完成（用于调试或外部触发）"""
        self._current_idx = len(STATE_ORDER) - 1
        return self.current_state

    # ── 内部工具 ──────────────────────────────────────────────────────────────

    def _advance_state(self) -> None:
        """前进到下一个状态（不允许跳跃）"""
        if self._current_idx < len(STATE_ORDER) - 1:
            self._current_idx += 1

    def get_safety_status(self) -> dict:
        """返回 S0 劳保检查当前状态详情"""
        missing = self._required_items - self._safety_confirmed_items
        return {
            "passed": self._safety_passed,
            "confirmed_items": sorted(self._safety_confirmed_items),
            "missing_items": sorted(missing),
        }

    def get_rod_status(self) -> dict:
        """返回 S3 检查整杆当前状态详情"""
        return {
            "inspection_done": self._rod_inspection_done,
            "initial_cy": self._rod_initial_cy,
            "initial_orientation": self._rod_initial_orientation,
        }
