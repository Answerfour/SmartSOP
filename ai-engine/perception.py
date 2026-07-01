"""
Perception Pipeline (Pure Vision Orchestration)
────────────────────────────────────────────────
感知编排层：组合 detectors / pose / tracking 三个子模块，
按顺序调用并输出统一结构化数据。

不含任何业务判断 / 状态机逻辑。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

import config
from detectors import RodDetector, SafetyDetector, SOPDetector
from pose import RTMPose
from tracking import RodTracker


# ═══════════════════════════════════════════════════════════════════════════════
# 数据结构
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class PerceptionResult:
    """单帧感知结果（纯原始数据，不含业务判断）"""
    frame_id: int
    rods: list[dict] = field(default_factory=list)
    # [{track_id, bbox, conf, orientation}]
    person_keypoints: dict = field(default_factory=dict)
    # {track_id: (17,3) ndarray}
    safety_detections: list[dict] = field(default_factory=list)
    # [{class_id, class_name, bbox, conf}]
    sop_detections: list[dict] = field(default_factory=list)
    # [{class_id, class_name, bbox, conf}]


# ═══════════════════════════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════════════════════════

def classify_orientation(bbox: np.ndarray) -> str:
    """根据 bbox 宽高比判断杆方向: w > h = horizontal, h > w = vertical"""
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    return "horizontal" if w > h else "vertical"


def _expand_to_person(
    rod_bbox: np.ndarray,
    frame_w: int,
    frame_h: int,
) -> np.ndarray:
    """将杆 bbox 向外扩展，覆盖持杆人"""
    cx = (rod_bbox[0] + rod_bbox[2]) / 2
    cy = (rod_bbox[1] + rod_bbox[3]) / 2
    w = rod_bbox[2] - rod_bbox[0]
    h = rod_bbox[3] - rod_bbox[1]
    size = max(w, h) * config.PERSON_EXPAND_RATIO

    x1 = max(0, cx - size / 2)
    y1 = max(0, cy - size / 2)
    x2 = min(frame_w, cx + size / 2)
    y2 = min(frame_h, cy + size / 2)

    return np.array([x1, y1, x2, y2], dtype=np.float32)


def _find_detections_by_name(detections: list[dict], name: str) -> list[dict]:
    """从检测列表中筛选指定类别名的检测"""
    return [d for d in detections if d["class_name"] == name]


# ═══════════════════════════════════════════════════════════════════════════════
# 主感知 Pipeline
# ═══════════════════════════════════════════════════════════════════════════════

class PerceptionPipeline:
    """
    纯感知 Pipeline（编排层）

    组合 detectors / pose / tracking 子模块：
      frame → RodDetector(检测杆) → RodTracker(跟踪) → RTMPose(人体姿态)
            → SafetyDetector(劳保检测) → PerceptionResult
    """

    def __init__(
        self,
        det_model: str = config.DEFAULT_ROD_MODEL,
        rtmpose_model: Optional[str] = None,
        safety_model: Optional[str] = None,
        conf_threshold: float = config.DEFAULT_CONF_THRESHOLD,
        device: str = "cpu",
        track_buffer: int = config.DEFAULT_TRACK_BUFFER,
    ):
        self.conf_threshold = conf_threshold
        self.device = device

        # ── 1. YOLO 杆检测器 ──────────────────────────────────────────────────
        print(f"[Perception] 加载 YOLO 杆检测模型: {det_model}")
        self.rod_detector = RodDetector(
            model_path=det_model,
            conf_threshold=conf_threshold,
            device=device,
        )

        # ── 2. RTMPose 人体姿态 ──────────────────────────────────────────────
        print("[Perception] 加载 RTMPose...")
        self.pose_estimator = RTMPose(model_path=rtmpose_model)
        print("[Perception] RTMPose 已加载")

        # ── 3. 劳保检测器（可选）──────────────────────────────────────────────
        self.safety_detector: Optional[SafetyDetector] = None
        if safety_model is not None:
            self.safety_detector = SafetyDetector(
                model_path=safety_model,
                device=device,
            )

        # ── 4. ByteTrack 杆跟踪 ──────────────────────────────────────────────
        print("[Perception] 跟踪器: ByteTrack (单杆专用)")
        self.tracker = RodTracker(
            track_thresh=conf_threshold,
            track_buffer=track_buffer,
        )

        # ── 5. 姿态估计缓存（用于 RTMPose 跳帧）────────────────────────────
        self._pose_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def process_frame(
        self,
        frame: np.ndarray,
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
        run_pose: bool = True,
    ) -> PerceptionResult:
        """
        处理一帧，输出结构化感知数据。

        Args:
            frame:    原始全分辨率帧
            roi:      (x, y, w, h) ROI区域，None则不做区域过滤
            imgsz:    YOLO输入分辨率上限
            run_pose: 是否运行 RTMPose 姿态估计，False时复用缓存

        Returns:
            PerceptionResult: 结构化感知数据
        """
        h_frame, w_frame = frame.shape[:2]
        result = PerceptionResult(frame_id=self.tracker.frame_id + 1)

        # ── Step 1: YOLO 杆检测 ──────────────────────────────────────────────
        rod_boxes, rod_confs = self.rod_detector.detect(frame, roi=roi, imgsz=imgsz)

        if len(rod_boxes) == 0:
            self.tracker.update(np.array([]), np.array([]))
            result.safety_detections = self._run_safety(frame, imgsz)
            return result

        # ── Step 2: ByteTrack 杆跟踪 ─────────────────────────────────────────
        active_tracks = self.tracker.update(rod_boxes, rod_confs)

        # ── Step 3: 姿态估计 + 方向判断 ──────────────────────────────────────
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

            orientation = classify_orientation(rod_boxes[best_idx])

            # RTMPose 姿态估计（可跳帧，复用缓存）
            if run_pose:
                person_bbox = _expand_to_person(track.bbox, w_frame, h_frame)
                person_kpts = self.pose_estimator(frame, *person_bbox)
                self._pose_cache[track.track_id] = (person_kpts.copy(), person_bbox.copy())
            else:
                if track.track_id in self._pose_cache:
                    person_kpts, person_bbox = self._pose_cache[track.track_id]
                else:
                    person_kpts = _empty_kpts
                    person_bbox = _empty_bbox

            result.rods.append({
                "track_id": track.track_id,
                "bbox": track.bbox.copy().tolist(),
                "conf": float(track.confidence),
                "orientation": orientation,
            })
            result.person_keypoints[track.track_id] = person_kpts

        # ── Step 4: 劳保检测 ─────────────────────────────────────────────────
        result.safety_detections = self._run_safety(frame, imgsz)

        return result

    def _run_safety(self, frame: np.ndarray, imgsz: int) -> list[dict]:
        """运行劳保检测，返回原始检测列表"""
        if self.safety_detector is None:
            return []
        return self.safety_detector.detect(frame, imgsz=imgsz)


# ═══════════════════════════════════════════════════════════════════════════════
# SOP 感知 Pipeline (双模型: safety + sop)
# ═══════════════════════════════════════════════════════════════════════════════

class SOPPerceptionPipeline:
    """
    SOP 状态检测感知 Pipeline（编排层）

    使用双模型架构：
      - yolo12s-safety.pt → PPE 劳保检测 (S0)
      - yolo12s-sop.pt    → lever/rod/detergent 检测 (S1-S3)
      - RTMPose           → 人体关键点 (S2 手-清洁剂交互)
      - RodTracker        → 杆跟踪 (S3)

    流程:
      frame → SafetyDetector → SOPDetector → RodTracker → RTMPose → PerceptionResult
    """

    def __init__(
        self,
        safety_model: str = config.DEFAULT_SAFETY_MODEL,
        sop_model: str = config.DEFAULT_SOP_MODEL,
        rtmpose_model: Optional[str] = None,
        conf_threshold: float = config.DEFAULT_CONF_THRESHOLD,
        sop_conf_threshold: float = config.DEFAULT_SOP_CONF_THRESHOLD,
        device: str = "cpu",
        track_buffer: int = config.DEFAULT_TRACK_BUFFER,
    ):
        self.conf_threshold = conf_threshold
        self.device = device

        # ── 1. 劳保检测器 (yolo12s-safety.pt)（可选）───────────────────────────
        self.safety_detector: Optional[SafetyDetector] = None
        if safety_model is not None:
            print(f"[SOPPerception] 加载 Safety 模型: {safety_model}")
            self.safety_detector = SafetyDetector(
                model_path=safety_model,
                device=device,
            )
        else:
            print("[SOPPerception] Safety 模型未启用")

        # ── 2. SOP 检测器 (yolo12s-sop.pt) ────────────────────────────────
        print(f"[SOPPerception] 加载 SOP 模型: {sop_model}")
        self.sop_detector = SOPDetector(
            model_path=sop_model,
            conf_threshold=sop_conf_threshold,
            device=device,
        )

        # ── 3. RTMPose 人体姿态 ────────────────────────────────────────────
        self.pose_estimator: Optional[RTMPose] = None
        print("[SOPPerception] 加载 RTMPose...")
        try:
            self.pose_estimator = RTMPose(model_path=rtmpose_model)
            print("[SOPPerception] RTMPose 已加载")
        except Exception as e:
            print(f"[SOPPerception] RTMPose 加载失败: {e}")

        # ── 4. ByteTrack 杆跟踪 ────────────────────────────────────────────
        print("[SOPPerception] 跟踪器: ByteTrack (单杆专用)")
        self.tracker = RodTracker(
            track_thresh=conf_threshold,
            track_buffer=track_buffer,
        )

        # ── 5. 姿态估计缓存 ───────────────────────────────────────────────
        self._pose_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def process_frame(
        self,
        frame: np.ndarray,
        roi: Optional[tuple[int, int, int, int]] = None,
        imgsz: int = 640,
        run_pose: bool = True,
    ) -> PerceptionResult:
        """处理一帧，输出结构化感知数据。"""
        h_frame, w_frame = frame.shape[:2]
        result = PerceptionResult(frame_id=self.tracker.frame_id + 1)

        # ── Step 1: Safety 劳保检测 (S0) ──────────────────────────────────
        result.safety_detections = (
            self.safety_detector.detect(frame, imgsz=imgsz)
            if self.safety_detector is not None else []
        )

        # ── Step 2: SOP 检测 (S1-S3) ──────────────────────────────────────
        result.sop_detections = self.sop_detector.detect(frame, roi=roi, imgsz=imgsz)

        # ── Step 3: 从 SOP 检测中提取 rod 并跟踪 ──────────────────────────
        rod_dets = _find_detections_by_name(result.sop_detections, "rod")
        detergent_dets = _find_detections_by_name(result.sop_detections, "detergent")

        if len(rod_dets) == 0:
            self.tracker.update(np.array([]), np.array([]))

            # ── S2 支持: 即使 rod 不可见，若检测到 detergent 也运行 RTMPose ──
            if detergent_dets and run_pose and self.pose_estimator is not None:
                det_bbox = detergent_dets[0]["bbox"]
                # 以 detergent 为中心扩展出人体区域
                cx = (det_bbox[0] + det_bbox[2]) / 2
                cy = (det_bbox[1] + det_bbox[3]) / 2
                det_w = det_bbox[2] - det_bbox[0]
                det_h = det_bbox[3] - det_bbox[1]
                size = max(det_w, det_h) * config.PERSON_EXPAND_RATIO * 1.5
                x1 = max(0, cx - size / 2)
                y1 = max(0, cy - size / 2)
                x2 = min(w_frame, cx + size / 2)
                y2 = min(h_frame, cy + size / 2)
                person_bbox = np.array([x1, y1, x2, y2], dtype=np.float32)
                person_kpts = self.pose_estimator(frame, *person_bbox)
                # 用虚拟 track_id=-1 存储，供 S2 距离计算使用
                result.person_keypoints[-1] = person_kpts

            return result

        rod_boxes = np.array([d["bbox"] for d in rod_dets], dtype=np.float32)
        rod_confs = np.array([d["conf"] for d in rod_dets], dtype=np.float32)

        if len(rod_boxes) > 1:
            best_idx = np.argmax(rod_confs)
            rod_boxes = rod_boxes[best_idx:best_idx + 1]
            rod_confs = rod_confs[best_idx:best_idx + 1]

        active_tracks = self.tracker.update(rod_boxes, rod_confs)

        # ── Step 4: 姿态估计 ─────────────────────────────────────────────
        _empty_kpts = np.zeros((17, 3), dtype=np.float32)

        for track in active_tracks:
            orientation = classify_orientation(track.bbox)

            if run_pose and self.pose_estimator is not None:
                person_bbox = _expand_to_person(track.bbox, w_frame, h_frame)
                person_kpts = self.pose_estimator(frame, *person_bbox)
                self._pose_cache[track.track_id] = (person_kpts.copy(), person_bbox.copy())
            else:
                if track.track_id in self._pose_cache:
                    person_kpts, _ = self._pose_cache[track.track_id]
                else:
                    person_kpts = _empty_kpts

            result.rods.append({
                "track_id": track.track_id,
                "bbox": track.bbox.copy().tolist(),
                "conf": float(track.confidence),
                "orientation": orientation,
            })
            result.person_keypoints[track.track_id] = person_kpts

        return result
