"""
Rod Tracking Pipeline
─────────────────────
YOLO 杆检测 → 扩展人区域 → RTMPose 人体姿态估计 → ByteTrack 杆跟踪 → 行为识别

流程:
  1. YOLO (yolo12s-rod.pt) 检测高度调节杆
  2. 对每个杆 bbox 向外扩展，裁剪人体区域 → RTMPose 估计 17 关键点
  3. ByteTrack (IoU) 跟踪杆
  4. RodActionAnalyzer 结合杆运动 + 人体姿态，判定"检查整杆"
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from ultralytics import YOLO

from .rtmpose import RTMPose
from .action import RodAction, RodActionAnalyzer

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

# ── 动作状态颜色 ─────────────────────────────────────────────────────────────
ACTION_COLORS = {
    RodAction.IDLE:                (180, 180, 180),
    RodAction.LIFTED:              (0, 200, 255),
    RodAction.INSPECTING:          (0, 165, 255),
    RodAction.INSPECTION_COMPLETE: (0, 255, 0),
}

# ── 人体区域扩展系数 ─────────────────────────────────────────────────────────
_PERSON_EXPAND_RATIO = 3.0


# ═══════════════════════════════════════════════════════════════════════════════
# 数据结构
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class TrackedRod:
    """一根被跟踪的杆 + 关联的人体姿态 + 动作状态 + 方向"""
    track_id: int
    rod_bbox: np.ndarray          # (x1, y1, x2, y2) 杆检测框
    confidence: float
    person_keypoints: np.ndarray  # (17, 3) 关联人的关键点
    person_bbox: np.ndarray       # 扩展后的人体区域
    action: RodAction             # 当前动作状态
    orientation: str = "unknown"  # "horizontal" | "vertical"


def classify_orientation(bbox: np.ndarray) -> str:
    """根据 bbox 宽高比判断杆方向: w > h = 水平, h > w = 竖直"""
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    return "horizontal" if w > h else "vertical"


# ═══════════════════════════════════════════════════════════════════════════════
# IoU
# ═══════════════════════════════════════════════════════════════════════════════

def compute_iou_matrix(
    boxes_a: np.ndarray,
    boxes_b: np.ndarray,
) -> np.ndarray:
    if len(boxes_a) == 0 or len(boxes_b) == 0:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=np.float32)
    x1 = np.maximum(boxes_a[:, 0:1], boxes_b[:, 0:1].T)
    y1 = np.maximum(boxes_a[:, 1:2], boxes_b[:, 1:2].T)
    x2 = np.minimum(boxes_a[:, 2:3], boxes_b[:, 2:3].T)
    y2 = np.minimum(boxes_a[:, 3:4], boxes_b[:, 3:4].T)
    inter = np.maximum(0, x2 - x1) * np.maximum(0, y2 - y1)
    area_a = (boxes_a[:, 2] - boxes_a[:, 0]) * (boxes_a[:, 3] - boxes_a[:, 1])
    area_b = (boxes_b[:, 2] - boxes_b[:, 0]) * (boxes_b[:, 3] - boxes_b[:, 1])
    return inter / (area_a[:, None] + area_b[None, :] - inter + 1e-6)


# ═══════════════════════════════════════════════════════════════════════════════
# ByteTrack (center-distance based for rod, robust to fast motion)
# ═══════════════════════════════════════════════════════════════════════════════

def compute_center_dist_matrix(
    boxes_a: np.ndarray,
    boxes_b: np.ndarray,
) -> np.ndarray:
    """Compute pairwise center-to-center Euclidean distance matrix."""
    if len(boxes_a) == 0 or len(boxes_b) == 0:
        return np.full((len(boxes_a), len(boxes_b)), 1e6, dtype=np.float32)
    ca_x = (boxes_a[:, 0] + boxes_a[:, 2]) / 2
    ca_y = (boxes_a[:, 1] + boxes_a[:, 3]) / 2
    cb_x = (boxes_b[:, 0] + boxes_b[:, 2]) / 2
    cb_y = (boxes_b[:, 1] + boxes_b[:, 3]) / 2
    dx = ca_x[:, None] - cb_x[None, :]
    dy = ca_y[:, None] - cb_y[None, :]
    return np.sqrt(dx ** 2 + dy ** 2)

class _RodTrack:
    """单根杆的跟踪轨迹"""
    _next_id: int = 1

    def __init__(self, bbox: np.ndarray, conf: float, frame_id: int):
        self.track_id = _RodTrack._next_id
        _RodTrack._next_id += 1
        self.bbox = bbox.copy()
        self.confidence = conf
        self.frame_id = frame_id
        self.time_since_update = 0
        self.hit_streak = 0
        self.state = "new"
        self.velocity = np.zeros(4, dtype=np.float32)
        self.action_analyzer = RodActionAnalyzer()

    @property
    def area(self) -> float:
        return max(0, self.bbox[2] - self.bbox[0]) * max(0, self.bbox[3] - self.bbox[1])

    def predict(self) -> None:
        self.bbox[0] += self.velocity[0]
        self.bbox[1] += self.velocity[1]
        w = self.bbox[2] - self.bbox[0] + self.velocity[2]
        h = self.bbox[3] - self.bbox[1] + self.velocity[3]
        self.bbox[2] = self.bbox[0] + max(1, w)
        self.bbox[3] = self.bbox[1] + max(1, h)

    def update(self, bbox: np.ndarray, conf: float, frame_id: int) -> None:
        self.velocity[0] = bbox[0] - self.bbox[0]
        self.velocity[1] = bbox[1] - self.bbox[1]
        self.velocity[2] = (bbox[2] - bbox[0]) - (self.bbox[2] - self.bbox[0])
        self.velocity[3] = (bbox[3] - bbox[1]) - (self.bbox[3] - self.bbox[1])
        self.bbox = bbox.copy()
        self.confidence = conf
        self.frame_id = frame_id
        self.time_since_update = 0
        self.hit_streak += 1
        self.state = "tracked"

    def reactivate(self, bbox: np.ndarray, conf: float, frame_id: int) -> None:
        self.bbox = bbox.copy()
        self.confidence = conf
        self.frame_id = frame_id
        self.time_since_update = 0
        self.hit_streak = 1
        self.state = "tracked"

    def mark_lost(self, max_age: int) -> None:
        self.time_since_update += 1
        self.hit_streak = 0
        if self.time_since_update > max_age:
            self.state = "removed"
        else:
            self.state = "lost"


class RodTracker:
    """杆专用 ByteTrack (center-distance 匹配，对快速运动更鲁棒)"""

    def __init__(
        self,
        track_thresh: float = 0.3,
        match_dist_thresh: float = 400.0,
        track_buffer: int = 30,
    ):
        self.track_thresh = track_thresh
        self.match_dist_thresh = match_dist_thresh
        self.track_buffer = track_buffer
        self.tracks: list[_RodTrack] = []
        self.frame_id = 0

    def update(
        self,
        rod_bboxes: np.ndarray,
        rod_confs: np.ndarray,
    ) -> list[_RodTrack]:
        self.frame_id += 1

        # 预测
        for t in self.tracks:
            t.predict()

        # center-distance 匹配
        if len(rod_bboxes) > 0 and self.tracks:
            t_boxes = np.stack([t.bbox for t in self.tracks])
            dist = compute_center_dist_matrix(t_boxes, rod_bboxes)
            row_ind, col_ind = linear_sum_assignment(dist)

            matched_t: set[int] = set()
            matched_d: set[int] = set()
            for r, c in zip(row_ind, col_ind):
                if dist[r, c] <= self.match_dist_thresh:
                    self.tracks[r].update(rod_bboxes[c], rod_confs[c], self.frame_id)
                    matched_t.add(r)
                    matched_d.add(c)
        else:
            matched_t = set()
            matched_d = set()

        # 未匹配轨迹
        for i, t in enumerate(self.tracks):
            if i not in matched_t:
                t.mark_lost(self.track_buffer)

        # 新检测 → 新轨迹
        for j in range(len(rod_bboxes)):
            if j not in matched_d:
                if rod_confs[j] >= self.track_thresh:
                    new_track = _RodTrack(
                        rod_bboxes[j], rod_confs[j], self.frame_id
                    )
                    new_track.state = "tracked"
                    new_track.hit_streak = 1
                    self.tracks.append(new_track)

        # 清理
        self.tracks = [t for t in self.tracks if t.state != "removed"]

        return [t for t in self.tracks if t.state == "tracked"]


# ═══════════════════════════════════════════════════════════════════════════════
# 主 Pipeline
# ═══════════════════════════════════════════════════════════════════════════════

class PosePipeline:
    """
    杆检测 + 人体姿态 + 行为识别 Pipeline

    流程:
      frame → YOLO(全帧检测杆) → ROI后过滤 → ByteTrack(跟踪)
            → RTMPose(人体姿态,可跳帧) → RodActionAnalyzer(行为识别)
    """

    def __init__(
        self,
        det_model: str = "yolo12s-rod.pt",
        rtmpose_model: Optional[str] = None,
        conf_threshold: float = 0.3,
        device: str = "cpu",
        track_buffer: int = 30,
    ):
        self.conf_threshold = conf_threshold
        self.device = device
        # YOLO .to() 需要 "cuda:0" 而非 "0"
        self._yolo_device = f"cuda:{device}" if device.isdigit() else device

        # ── 1. YOLO 杆检测器 ──────────────────────────────────────────────────
        print(f"[Pipeline] 加载 YOLO 杆检测模型: {det_model}")
        self.detector = YOLO(det_model)
        self.detector.to(self._yolo_device)

        # 读取模型类别名
        self.class_names = self.detector.names
        print(f"[Pipeline] YOLO 类别: {self.class_names}")
        print(f"[Pipeline] YOLO 已加载到设备: {device}")

        # ── 2. RTMPose 人体姿态 ──────────────────────────────────────────────
        print("[Pipeline] 加载 RTMPose...")
        self.pose_estimator = RTMPose(model_path=rtmpose_model)
        print("[Pipeline] RTMPose 已加载")

        # ── 3. ByteTrack 杆跟踪 ──────────────────────────────────────────────
        print("[Pipeline] 跟踪器: ByteTrack (IoU-based, 杆专用)")
        self.tracker = RodTracker(
            track_thresh=conf_threshold,
            track_buffer=track_buffer,
        )

        # ── 4. 姿态估计缓存（用于 RTMPose 跳帧）────────────────────────────
        self._pose_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        # key: track_id, value: (person_keypoints, person_bbox)

    def process_frame(
        self,
        frame: np.ndarray,
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
        run_pose: bool = True,
    ) -> list[TrackedRod]:
        """
        处理一帧: YOLO全帧检测 → ROI后过滤 → 跟踪 → 人体姿态(可选) → 行为识别

        Args:
            frame: 原始全分辨率帧
            roi: (x, y, w, h) ROI区域，None则不做区域过滤
            imgsz: YOLO输入分辨率上限(默认640)
            run_pose: 是否运行RTMPose姿态估计，False时复用缓存

        Returns:
            当前帧所有被跟踪的杆（含动作状态）
        """
        h_frame, w_frame = frame.shape[:2]

        # ── Step 1: YOLO 杆检测（全帧检测，保证竖直杆不丢失）─────────────
        det_results = self.detector.predict(
            frame,
            conf=self.conf_threshold,
            verbose=False,
            device=self._yolo_device,
            imgsz=imgsz,
        )

        result = det_results[0]
        if result.boxes is None or len(result.boxes) == 0:
            self.tracker.update(np.array([]), np.array([]))
            return []

        rod_boxes = result.boxes.xyxy.cpu().numpy()
        rod_confs = result.boxes.conf.cpu().numpy()

        # ── ROI 后过滤：丢弃中心点在 ROI 之外的检测 ──────────────────────
        if roi:
            rx, ry, rw, rh = roi
            cx = (rod_boxes[:, 0] + rod_boxes[:, 2]) / 2
            cy = (rod_boxes[:, 1] + rod_boxes[:, 3]) / 2
            mask = (cx >= rx) & (cx <= rx + rw) & (cy >= ry) & (cy <= ry + rh)
            rod_boxes = rod_boxes[mask]
            rod_confs = rod_confs[mask]

        if len(rod_boxes) == 0:
            self.tracker.update(np.array([]), np.array([]))
            return []

        # ── Step 2: ByteTrack 杆跟踪（先跟踪获取 track_id）─────────────────
        active_tracks = self.tracker.update(rod_boxes, rod_confs)

        # ── Step 3: 匹配跟踪轨迹与当前检测 → 姿态估计 + 方向判断 ────────────
        tracked_rods: list[TrackedRod] = []
        _empty_kpts = np.zeros((17, 3), dtype=np.float32)
        _empty_bbox = np.array([0, 0, 0, 0], dtype=np.float32)

        for track in active_tracks:
            # 找到与当前轨迹 bbox 最近的检测
            best_idx = 0
            best_dist = float("inf")
            for i, rb in enumerate(rod_boxes):
                d = np.sqrt(
                    ((rb[0] + rb[2]) / 2 - (track.bbox[0] + track.bbox[2]) / 2) ** 2
                    + ((rb[1] + rb[3]) / 2 - (track.bbox[1] + track.bbox[3]) / 2) ** 2
                )
                if d < best_dist:
                    best_dist = d
                    best_idx = i

            # ── 方向判断（基于 YOLO 原始检测框，非 ByteTrack 平滑框）────────
            orientation = classify_orientation(rod_boxes[best_idx])

            # ── RTMPose 姿态估计（可跳帧，复用缓存）────────────────────────
            if run_pose:
                person_bbox = self._expand_to_person(track.bbox, w_frame, h_frame)
                person_kpts = self.pose_estimator(frame, *person_bbox)
                # 缓存本次结果
                self._pose_cache[track.track_id] = (person_kpts.copy(), person_bbox.copy())
            else:
                # 复用缓存
                if track.track_id in self._pose_cache:
                    person_kpts, person_bbox = self._pose_cache[track.track_id]
                else:
                    person_kpts = _empty_kpts
                    person_bbox = _empty_bbox

            # 行为识别
            action = track.action_analyzer.update(
                track.bbox, person_kpts, self.tracker.frame_id
            )

            tracked_rods.append(TrackedRod(
                track_id=track.track_id,
                rod_bbox=track.bbox.copy(),
                confidence=track.confidence,
                person_keypoints=person_kpts,
                person_bbox=person_bbox,
                action=action,
                orientation=orientation,
            ))

        return tracked_rods

    # ── 工具方法 ──────────────────────────────────────────────────────────────

    @staticmethod
    def _expand_to_person(
        rod_bbox: np.ndarray,
        frame_w: int,
        frame_h: int,
    ) -> np.ndarray:
        """将杆 bbox 向外扩展 _PERSON_EXPAND_RATIO 倍，覆盖持杆人"""
        cx = (rod_bbox[0] + rod_bbox[2]) / 2
        cy = (rod_bbox[1] + rod_bbox[3]) / 2
        w = rod_bbox[2] - rod_bbox[0]
        h = rod_bbox[3] - rod_bbox[1]
        size = max(w, h) * _PERSON_EXPAND_RATIO

        x1 = max(0, cx - size / 2)
        y1 = max(0, cy - size / 2)
        x2 = min(frame_w, cx + size / 2)
        y2 = min(frame_h, cy + size / 2)

        return np.array([x1, y1, x2, y2], dtype=np.float32)

    # ── 可视化 ────────────────────────────────────────────────────────────────

    @staticmethod
    def draw_results(
        frame: np.ndarray,
        rods: list[TrackedRod],
        roi: Optional[tuple[int, int, int, int]] = None,
    ) -> None:
        for rod in rods:
            color = TRACK_COLORS[rod.track_id % len(TRACK_COLORS)]
            PosePipeline._draw_rod(frame, rod, color)

        if roi:
            PosePipeline._draw_roi_overlay(frame, roi)

    @staticmethod
    def _draw_rod(
        frame: np.ndarray,
        rod: TrackedRod,
        color: tuple[int, int, int],
    ) -> None:
        """绘制杆框 + 人体骨架 + 动作状态"""
        kpts = rod.person_keypoints
        action_color = ACTION_COLORS.get(rod.action, color)

        # ── 杆检测框（粗线） ─────────────────────────────────────────────────
        rx1, ry1, rx2, ry2 = map(int, rod.rod_bbox)
        cv2.rectangle(frame, (rx1, ry1), (rx2, ry2), action_color, 3)

        # ── 人体区域（细虚线） ────────────────────────────────────────────────
        px1, py1, px2, py2 = map(int, rod.person_bbox)
        cv2.rectangle(frame, (px1, py1), (px2, py2), color, 1)

        # ── 标签: ID + 方向 + 动作状态 ────────────────────────────────────
        orient_short = "V" if rod.orientation == "vertical" else "H"
        label = f"Rod#{rod.track_id}[{orient_short}] {rod.action.value}"
        font_scale = 0.6
        thickness = 2
        (tw, th), _ = cv2.getTextSize(
            label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, thickness
        )
        label_y = max(0, ry1 - 8)
        cv2.rectangle(
            frame,
            (rx1, label_y - th - 6),
            (rx1 + tw + 6, label_y + 2),
            action_color, -1,
        )
        cv2.putText(
            frame, label,
            (rx1 + 3, label_y - 3),
            cv2.FONT_HERSHEY_SIMPLEX, font_scale,
            (255, 255, 255), thickness, cv2.LINE_AA,
        )

        # ── 人体骨架 ─────────────────────────────────────────────────────────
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

        # ── 检查整杆 高亮 ────────────────────────────────────────────────────
        if rod.action == RodAction.INSPECTION_COMPLETE:
            # 绿色脉冲边框
            cv2.rectangle(
                frame,
                (rx1 - 4, ry1 - 4), (rx2 + 4, ry2 + 4),
                (0, 255, 0), 4,
            )
            cv2.putText(
                frame, "CHECK COMPLETE!",
                (rx1, ry2 + 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                (0, 255, 0), 2, cv2.LINE_AA,
            )

    @staticmethod
    def _draw_roi_overlay(
        frame: np.ndarray,
        roi: tuple[int, int, int, int],
    ) -> None:
        rx, ry, rw, rh = roi
        h, w = frame.shape[:2]
        mask = np.full((h, w), 180, dtype=np.uint8)
        mask[ry:ry + rh, rx:rx + rw] = 0
        overlay = frame.copy()
        overlay[mask > 0] = (overlay[mask > 0] * 0.4).astype(np.uint8)
        cv2.addWeighted(overlay, 0.5, frame, 0.5, 0, frame)
        cv2.rectangle(frame, (rx, ry), (rx + rw, ry + rh), (0, 255, 255), 2)
        cv2.putText(
            frame, f"ROI ({rx},{ry})-({rx + rw},{ry + rh})",
            (rx, max(0, ry - 8)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2,
        )

    @staticmethod
    def _in_roi(cx: float, cy: float, roi: tuple[int, int, int, int]) -> bool:
        rx, ry, rw, rh = roi
        return rx <= cx <= rx + rw and ry <= cy <= ry + rh
