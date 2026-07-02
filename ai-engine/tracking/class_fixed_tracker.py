"""
Class Fixed Tracker
────────────────────
按类别固定 ID 的多目标跟踪器（含卡尔曼滤波）。

设计前提：每个类别在场景中始终只有一个实例（单杆、单扳手、单清洁剂）。

跟踪策略：
  1. 每个 class_name 绑定固定的 track_id（首次出现时分配，永不改变）
  2. 匹配逻辑：纯按类别名一对一匹配
  3. 卡尔曼平滑：检测框经过 Kalman 滤波，消除 YOLO 逐帧抖动
  4. 遮挡预测：目标消失时用卡尔曼恒速模型外推位置
  5. max_lost_frames = -1：永不删除轨迹（适用于固定数量目标场景）
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np


# ═══════════════════════════════════════════════════════════════════════════════
# 卡尔曼滤波器 (BBox 平滑 + 遮挡预测)
# ═══════════════════════════════════════════════════════════════════════════════

class KalmanBBoxFilter:
    """
    8 维状态卡尔曼滤波器，用于 bbox 平滑和遮挡期间位置预测。

    状态向量:  [cx, cy, w, h, vx, vy, vw, vh]   (8D)
    测量向量:  [cx, cy, w, h]                    (4D)
    运动模型:  恒速模型 (constant velocity)

    解决的问题:
      1. 轨迹抖动 → 卡尔曼平滑，输出滤波后的 bbox
      2. 遮挡预测 → predict() 在无检测时外推位置
      3. 运动信息 → 速度分量 (vx, vy) 可用于轨迹预测
    """

    def __init__(self, initial_bbox: np.ndarray, dt: float = 1.0):
        """
        Args:
            initial_bbox: [x1, y1, x2, y2] 初始检测框
            dt:           帧间时间步长 (默认 1 帧)
        """
        self.dt = dt
        self.kf = cv2.KalmanFilter(8, 4)  # 8D state, 4D measurement

        # ── 状态转移矩阵 F (恒速模型) ─────────────────────────────────────────
        self.kf.transitionMatrix = np.array([
            [1, 0, 0, 0, dt,  0,   0,   0 ],
            [0, 1, 0, 0,  0, dt,   0,   0 ],
            [0, 0, 1, 0,  0,  0,  dt,   0 ],
            [0, 0, 0, 1,  0,  0,   0,  dt ],
            [0, 0, 0, 0,  1,  0,   0,   0 ],
            [0, 0, 0, 0,  0,  1,   0,   0 ],
            [0, 0, 0, 0,  0,  0,   1,   0 ],
            [0, 0, 0, 0,  0,  0,   0,   1 ],
        ], dtype=np.float32)

        # ── 测量矩阵 H (只观测 cx, cy, w, h) ──────────────────────────────────
        self.kf.measurementMatrix = np.array([
            [1, 0, 0, 0, 0, 0, 0, 0],
            [0, 1, 0, 0, 0, 0, 0, 0],
            [0, 0, 1, 0, 0, 0, 0, 0],
            [0, 0, 0, 1, 0, 0, 0, 0],
        ], dtype=np.float32)

        # ── 噪声参数 ──────────────────────────────────────────────────────────
        process_noise = 1e-2
        cv2.setIdentity(self.kf.processNoiseCov, process_noise)
        measurement_noise = 1e-1
        cv2.setIdentity(self.kf.measurementNoiseCov, measurement_noise)
        cv2.setIdentity(self.kf.errorCovPost, 1.0)

        # ── 初始化状态 ─────────────────────────────────────────────────────────
        x1, y1, x2, y2 = initial_bbox
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        w = x2 - x1
        h = y2 - y1
        self.kf.statePost = np.array(
            [cx, cy, w, h, 0, 0, 0, 0], dtype=np.float32
        ).reshape(8, 1)

        self._initialized = True

    def predict(self) -> np.ndarray:
        """预测当前帧的 bbox（无检测时调用）"""
        state = self.kf.predict().flatten()
        return self._state_to_bbox(state)

    def update(self, bbox: np.ndarray) -> np.ndarray:
        """用新检测结果更新滤波器，返回平滑后的 bbox"""
        x1, y1, x2, y2 = bbox
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        w = x2 - x1
        h = y2 - y1
        measurement = np.array([cx, cy, w, h], dtype=np.float32).reshape(4, 1)
        state = self.kf.correct(measurement).flatten()
        return self._state_to_bbox(state)

    def get_velocity(self) -> tuple[float, float]:
        """获取当前速度 (vx, vy) 像素/帧"""
        state = self.kf.statePost.flatten()
        return float(state[4]), float(state[5])

    @staticmethod
    def _state_to_bbox(state: np.ndarray) -> np.ndarray:
        """从状态向量还原 bbox [x1, y1, x2, y2]"""
        cx, cy, w, h = state[0], state[1], state[2], state[3]
        w = max(w, 1.0)
        h = max(h, 1.0)
        return np.array([
            cx - w / 2, cy - h / 2,
            cx + w / 2, cy + h / 2,
        ], dtype=np.float32)


# ═══════════════════════════════════════════════════════════════════════════════
# 类别固定ID跟踪器
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ClassTrack:
    """单个类别的跟踪状态（含卡尔曼滤波）"""
    class_name: str
    track_id: int
    bbox: np.ndarray                          # 平滑后的 bbox (x1,y1,x2,y2)
    raw_bbox: np.ndarray                      # YOLO 原始检测 bbox
    conf: float                               # 最近一次有效置信度
    last_frame: int = 0                       # 最后更新的帧号
    hit_streak: int = 0                       # 连续命中帧数
    total_hits: int = 0                       # 累计命中帧数
    center_history: list[tuple[int, int]] = field(default_factory=list)
    kalman: KalmanBBoxFilter | None = field(default=None, repr=False)

    @property
    def is_predicted(self) -> bool:
        """当前帧 bbox 是否来自卡尔曼预测（非实际检测）"""
        return self.hit_streak == 0

    @property
    def velocity(self) -> tuple[float, float]:
        """当前运动速度 (vx, vy) 像素/帧"""
        if self.kalman is not None:
            return self.kalman.get_velocity()
        return (0.0, 0.0)

    def update_with_detection(
        self, raw_bbox: np.ndarray, conf: float, frame_id: int
    ) -> None:
        """用新检测更新轨迹（卡尔曼平滑）"""
        self.raw_bbox = raw_bbox.copy()
        self.conf = conf
        self.last_frame = frame_id
        self.hit_streak += 1
        self.total_hits += 1
        self._frames_lost = 0

        if self.kalman is None:
            self.kalman = KalmanBBoxFilter(raw_bbox)
            self.bbox = raw_bbox.copy()
        else:
            # 先 predict 再 correct，得到平滑 bbox
            self.kalman.predict()
            self.bbox = self.kalman.update(raw_bbox)

        cx = int((self.bbox[0] + self.bbox[2]) / 2)
        cy = int((self.bbox[1] + self.bbox[3]) / 2)
        self.center_history.append((cx, cy))
        if len(self.center_history) > 120:
            self.center_history = self.center_history[-120:]

    def predict_position(self) -> np.ndarray:
        """预测当前位置（遮挡时调用）"""
        if self.kalman is not None:
            self.bbox = self.kalman.predict()
        return self.bbox

    def mark_lost(self) -> None:
        """当前帧未匹配到检测"""
        self.hit_streak = 0
        self._frames_lost = 0  # 由 tracker 统一管理


class ClassFixedTracker:
    """
    按类别固定 ID 的多目标跟踪器（含卡尔曼滤波）。

    设计前提：每个类别在场景中始终只有一个实例（单杆、单扳手、单清洁剂）。

    跟踪策略：
      1. 每个 class_name 绑定固定的 track_id（首次出现时分配，永不改变）
      2. 匹配逻辑：纯按类别名一对一匹配
      3. 卡尔曼平滑：检测框经过 Kalman 滤波，消除 YOLO 逐帧抖动
      4. 遮挡预测：目标消失时用卡尔曼恒速模型外推位置
    """

    def __init__(
        self,
        max_lost_frames: int = -1,
    ):
        """
        Args:
            max_lost_frames:  目标消失后保持 alive 的最大帧数。
                              -1 = 永不删除（适用于固定数量目标场景）
        """
        self.max_lost_frames = max_lost_frames

        self._tracks: dict[str, ClassTrack] = {}
        self._next_id = 1
        self.frame_id = 0

    @property
    def active_tracks(self) -> list[ClassTrack]:
        """返回当前所有存活的轨迹"""
        return list(self._tracks.values())

    def update(
        self,
        detections: list[dict],
    ) -> list[ClassTrack]:
        """
        处理一帧的检测结果，更新所有轨迹。

        Args:
            detections: [{class_name: str, bbox: list[float], conf: float}, ...]

        Returns:
            list[ClassTrack]: 当前帧所有活跃轨迹
        """
        self.frame_id += 1
        matched_classes: set[str] = set()

        # ── 1. 按类别匹配检测 ─────────────────────────────────────────────────
        for det in detections:
            cname = det["class_name"]
            if cname in matched_classes:
                continue  # 每个类别只取第一个（最高置信度）

            bbox = np.array(det["bbox"], dtype=np.float32)
            conf = det["conf"]

            if cname in self._tracks:
                # 已存在的轨迹 → 卡尔曼更新
                track = self._tracks[cname]
                track.update_with_detection(bbox, conf, self.frame_id)
            else:
                # 新类别 → 分配固定 ID
                track = ClassTrack(
                    class_name=cname,
                    track_id=self._next_id,
                    bbox=bbox,
                    raw_bbox=bbox,
                    conf=conf,
                    last_frame=self.frame_id,
                )
                track._frames_lost = 0
                track.update_with_detection(bbox, conf, self.frame_id)
                self._tracks[cname] = track
                self._next_id += 1

            matched_classes.add(cname)

        # ── 2. 未匹配轨迹：卡尔曼预测 + 丢失状态更新 ──────────────────────
        to_remove: list[str] = []
        for cname, track in self._tracks.items():
            if cname not in matched_classes:
                # 卡尔曼预测当前位置（恒速外推）
                track.predict_position()
                track._frames_lost = self.frame_id - track.last_frame
                track.hit_streak = 0
                if 0 <= self.max_lost_frames < track._frames_lost:
                    to_remove.append(cname)

        for cname in to_remove:
            del self._tracks[cname]

        return list(self._tracks.values())

    def get_track_by_class(self, class_name: str) -> ClassTrack | None:
        """按类别名获取轨迹"""
        return self._tracks.get(class_name)

    def reset(self) -> None:
        """重置跟踪器（新一轮视频时调用）"""
        self._tracks.clear()
        self._next_id = 1
        self.frame_id = 0
