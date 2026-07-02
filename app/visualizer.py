"""
Visualizer
──────────
绘制感知结果 + SOP 状态 + HUD 到视频帧上。

从原 pipeline.py + pose_estimation.py 提取的可视化代码。
"""

from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

# ── COCO 人体骨骼连接对 ──────────────────────────────────────────────────────
SKELETON_PAIRS = [
    (0, 1), (0, 2), (1, 3), (2, 4),
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10),
    (5, 11), (6, 12), (11, 12),
    (11, 13), (13, 15), (12, 14), (14, 16),
]

# ── 调色板 ───────────────────────────────────────────────────────────────────
TRACK_COLORS = [
    (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0),
    (255, 0, 255), (0, 255, 255), (128, 0, 0), (0, 128, 0),
    (0, 0, 128), (128, 128, 0), (128, 0, 128), (0, 128, 128),
    (255, 128, 0), (255, 0, 128), (128, 255, 0), (0, 255, 128),
    (128, 0, 255), (0, 128, 255), (255, 128, 128), (128, 255, 128),
]

# ── PPE 检测颜色 (BGR) ──────────────────────────────────────────────────────
PPE_COLORS = {
    0: (0, 255, 255),   # 安全帽 - 黄色
    1: (0, 255, 0),     # 工作服 - 绿色
    2: (255, 0, 0),     # 安全鞋 - 蓝色
    3: (255, 128, 0),   # 手套 - 青色
}

# ── PPE 中文名 ────────────────────────────────────────────────────────────────
PPE_NAMES = {
    0: "安全帽",
    1: "工作服",
    2: "安全鞋",
    3: "手套",
}

# ── HUD 常量 ──────────────────────────────────────────────────────────────────
COLOR_BG = (0, 0, 0)
COLOR_TEXT = (255, 255, 255)


# ═══════════════════════════════════════════════════════════════════════════════
# 杆 + 骨架绘制
# ═══════════════════════════════════════════════════════════════════════════════

def draw_detections(
    frame: np.ndarray,
    rods: list[dict],
    person_keypoints: dict,
    sop_state: Optional[str] = None,
) -> None:
    """
    绘制杆检测框 + 人体骨架 + 关键点。

    Args:
        frame:            视频帧
        rods:             PerceptionResult.rods 列表
        person_keypoints: PerceptionResult.person_keypoints 字典
        sop_state:        当前 SOP 状态名（用于颜色高亮）
    """
    for rod in rods:
        track_id = rod["track_id"]
        color = TRACK_COLORS[track_id % len(TRACK_COLORS)]
        bbox = rod["bbox"]
        orientation = rod.get("orientation", "unknown")
        kpts = person_keypoints.get(track_id)

        rx1, ry1, rx2, ry2 = map(int, bbox)

        # 如果 S3 已通过，使用绿色高亮
        rod_color = color
        if sop_state and "S3" not in sop_state and sop_state.startswith("S"):
            # S3 之后的状态，检查整杆已完成
            state_idx = int(sop_state[1])
            if state_idx > 3:
                rod_color = (0, 255, 0)

        # 杆检测框（粗线）
        cv2.rectangle(frame, (rx1, ry1), (rx2, ry2), rod_color, 3)

        # 标签
        orient_short = "V" if orientation == "vertical" else "H"
        label = f"Rod#{track_id}[{orient_short}]"
        font_scale = 0.6
        thickness = 2
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        label_y = max(0, ry1 - 8)
        cv2.rectangle(frame, (rx1, label_y - th - 6), (rx1 + tw + 6, label_y + 2), rod_color, -1)
        cv2.putText(frame, label, (rx1 + 3, label_y - 3),
                    cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255), thickness, cv2.LINE_AA)

        # 人体骨架
        if kpts is not None:
            for i, j in SKELETON_PAIRS:
                if kpts[i, 2] > 0.3 and kpts[j, 2] > 0.3:
                    pt1 = (int(kpts[i, 0]), int(kpts[i, 1]))
                    pt2 = (int(kpts[j, 0]), int(kpts[j, 1]))
                    cv2.line(frame, pt1, pt2, color, 2, cv2.LINE_AA)

            for kp in kpts:
                if kp[2] > 0.3:
                    px, py = int(kp[0]), int(kp[1])
                    cv2.circle(frame, (px, py), 4, (255, 255, 255), -1, cv2.LINE_AA)
                    cv2.circle(frame, (px, py), 3, color, -1, cv2.LINE_AA)


# ═══════════════════════════════════════════════════════════════════════════════
# SOP 目标检测绘制 (lever, detergent, ball_joint 等)
# ═══════════════════════════════════════════════════════════════════════════════

# SOP 目标颜色 (BGR)
_SOP_COLORS = {
    "lever":     (255, 128, 0),   # 橙色
    "detergent": (0, 165, 255),   # 橘红
    "ball_joint":(200, 100, 50),  # 棕色
    "rod":       (0, 255, 0),     # 绿色（仅备用，杆由 draw_detections 画）
}
_SOP_DEFAULT_COLOR = (200, 200, 200)


def _draw_dashed_rect(
    frame: np.ndarray,
    pt1: tuple[int, int],
    pt2: tuple[int, int],
    color: tuple[int, int, int],
    thickness: int = 2,
    dash_len: int = 10,
) -> None:
    """绘制虚线矩形（用于卡尔曼预测框）"""
    x1, y1 = pt1
    x2, y2 = pt2
    for start, end in [
        ((x1, y1), (x2, y1)),
        ((x2, y1), (x2, y2)),
        ((x2, y2), (x1, y2)),
        ((x1, y2), (x1, y1)),
    ]:
        dist = np.sqrt((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2)
        if dist < 1:
            continue
        n = int(dist / dash_len)
        for i in range(0, n, 2):
            s = (
                int(start[0] + (end[0] - start[0]) * i / n),
                int(start[1] + (end[1] - start[1]) * i / n),
            )
            e = (
                int(start[0] + (end[0] - start[0]) * (i + 1) / n),
                int(start[1] + (end[1] - start[1]) * (i + 1) / n),
            )
            cv2.line(frame, s, e, color, thickness)


def draw_sop_detections(
    frame: np.ndarray,
    sop_detections: list[dict],
) -> None:
    """
    绘制 SOP 目标检测框（lever, detergent, ball_joint 等）。
    不绘制 rod（由 draw_detections 负责）。
    is_predicted=True 时使用虚线框（卡尔曼预测位置）。

    Args:
        frame:           视频帧
        sop_detections:  PerceptionResult.sop_detections 列表
    """
    for det in sop_detections:
        name = det.get("class_name", "")
        if name == "rod":
            continue  # rod 由 draw_detections 画

        bbox = det["bbox"]
        conf = det.get("conf", 0.0)
        track_id = det.get("track_id", -1)
        is_predicted = det.get("is_predicted", False)
        color = _SOP_COLORS.get(name, _SOP_DEFAULT_COLOR)

        x1, y1, x2, y2 = map(int, bbox)

        if is_predicted:
            # 卡尔曼预测位置：虚线框 + [PRED] 标签
            _draw_dashed_rect(frame, (x1, y1), (x2, y2), color, thickness=2, dash_len=10)
            label = f"{name}#{track_id} [PRED] {conf:.2f}"
        else:
            # 实际检测：实线框
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            tid_str = f"#{track_id}" if track_id >= 0 else ""
            label = f"{name}{tid_str} {conf:.2f}"

        font_scale = 0.55
        thickness = 1
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        label_y = max(0, y1 - 6)
        cv2.rectangle(frame, (x1, label_y - th - 4), (x1 + tw + 4, label_y + 2), color, -1)
        cv2.putText(frame, label, (x1 + 2, label_y - 2),
                    cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 0, 0), thickness, cv2.LINE_AA)


# ═══════════════════════════════════════════════════════════════════════════════
# 劳保检测叠加层
# ═══════════════════════════════════════════════════════════════════════════════

def draw_safety_overlay(
    frame: np.ndarray,
    safety_detections: list[dict],
    safety_status: Optional[dict] = None,
) -> None:
    """
    绘制 PPE 检测框 + 底部状态栏。

    Args:
        frame:              视频帧
        safety_detections:  原始检测列表
        safety_status:      SOPStateMachine.get_safety_status() 返回值
    """
    h, w = frame.shape[:2]

    # 绘制每个检测框
    for det in safety_detections:
        color = PPE_COLORS.get(det["class_id"], (255, 255, 255))
        x1, y1, x2, y2 = map(int, det["bbox"])
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)

        label = f"{det['class_name']} {det['conf']:.0%}"
        font_scale = 0.5
        thickness = 1
        (tw, th_text), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)
        cv2.rectangle(frame, (x1, y1 - th_text - 6), (x1 + tw + 4, y1), color, -1)
        cv2.putText(frame, label, (x1 + 2, y1 - 3),
                    cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 255), thickness, cv2.LINE_AA)

    # 底部状态栏
    if safety_status is not None:
        bar_y = h - 40
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, bar_y), (w, h), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

        if safety_status["passed"]:
            status_text = "SAFETY CHECK PASSED"
            status_color = (0, 255, 0)
        else:
            consec = safety_status.get("consecutive_frames", 0)
            min_ppe = safety_status.get("min_ppe_count", 2)
            status_text = f"SAFETY: checking... (frames={consec}, need {min_ppe} PPE)"
            status_color = (0, 165, 255)

        cv2.putText(frame, status_text, (10, bar_y + 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, status_color, 2, cv2.LINE_AA)


# ═══════════════════════════════════════════════════════════════════════════════
# SOP 状态叠加层
# ═══════════════════════════════════════════════════════════════════════════════

def draw_state_overlay(
    frame: np.ndarray,
    sop_state: str,
) -> None:
    """
    在画面右侧绘制当前 SOP 状态。

    Args:
        frame:     视频帧
        sop_state: SOPState.value 字符串
    """
    h, w = frame.shape[:2]

    # 状态文本
    state_text = f"STATE: {sop_state}"
    font_scale = 0.7
    thickness = 2
    (tw, th), _ = cv2.getTextSize(state_text, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness)

    # 右上角背景
    pad = 10
    x = w - tw - pad * 2
    y = 50
    cv2.rectangle(frame, (x - pad, y - th - pad), (x + tw + pad, y + pad), (0, 0, 0), -1)

    # 颜色：S7=绿色，其他=青色
    color = (0, 255, 0) if "S7" in sop_state else (0, 255, 255)
    cv2.putText(frame, state_text, (x, y),
                cv2.FONT_HERSHEY_SIMPLEX, font_scale, color, thickness, cv2.LINE_AA)


# ═══════════════════════════════════════════════════════════════════════════════
# HUD 顶部信息栏
# ═══════════════════════════════════════════════════════════════════════════════

def draw_hud(
    frame: np.ndarray,
    frame_no: int,
    total_frames: int,
    fps: float,
    rod_count: int,
    paused: bool,
    device_name: str = "",
    zoom: float = 1.0,
) -> None:
    """绘制顶部信息栏"""
    h, w = frame.shape[:2]
    bar_h = 40
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, bar_h), COLOR_BG, -1)
    cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)

    status = "PAUSED" if paused else "PLAYING"
    zoom_str = f"{zoom:.1f}x" if zoom != 1.0 else "1.0x"
    info = (
        f"Frame: {frame_no}/{total_frames} | "
        f"FPS: {fps:.1f} | "
        f"Rods: {rod_count} | "
        f"Zoom: {zoom_str} | "
        f"Device: {device_name} | "
        f"[{status}] | "
        f"p=Pause +/-=Zoom q=Quit"
    )
    cv2.putText(frame, info, (10, bar_h - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, COLOR_TEXT, 1, cv2.LINE_AA)


# ═══════════════════════════════════════════════════════════════════════════════
# ROI 区域绘制
# ═══════════════════════════════════════════════════════════════════════════════

def draw_roi_overlay(
    frame: np.ndarray,
    roi: tuple[int, int, int, int],
) -> None:
    """绘制 ROI 区域遮罩 + 边框"""
    rx, ry, rw, rh = roi
    h, w = frame.shape[:2]
    mask = np.full((h, w), 180, dtype=np.uint8)
    mask[ry:ry + rh, rx:rx + rw] = 0
    overlay = frame.copy()
    overlay[mask > 0] = (overlay[mask > 0] * 0.4).astype(np.uint8)
    cv2.addWeighted(overlay, 0.5, frame, 0.5, 0, frame)
    cv2.rectangle(frame, (rx, ry), (rx + rw, ry + rh), (0, 255, 255), 2)
    cv2.putText(frame, f"ROI ({rx},{ry})-({rx + rw},{ry + rh})",
                (rx, max(0, ry - 8)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
