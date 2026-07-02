"""
Class Fixed Tracker
────────────────────
按类别固定 ID 的多目标跟踪器。

设计前提：每个类别在场景中始终只有一个实例（单杆、单扳手、单清洁剂）。

跟踪策略：
  1. 每个 class_name 绑定固定的 track_id（首次出现时分配，永不改变）
  2. 匹配逻辑：纯按类别名一对一匹配
  3. 位置保持：目标消失时维持最后已知位置（静止预测），显示虚线框
  4. max_lost_frames = -1：永不删除轨迹（适用于固定数量目标场景）
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


# ═══════════════════════════════════════════════════════════════════════════════
# 类别固定ID跟踪器
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ClassTrack:
    """单个类别的跟踪状态"""
    class_name: str
    track_id: int
    bbox: np.ndarray                          # 当前 bbox (x1,y1,x2,y2)
    raw_bbox: np.ndarray                      # YOLO 原始检测 bbox
    conf: float                               # 最近一次有效置信度
    last_frame: int = 0                       # 最后更新的帧号
    hit_streak: int = 0                       # 连续命中帧数
    total_hits: int = 0                       # 累计命中帧数
    center_history: list[tuple[int, int]] = field(default_factory=list)

    @property
    def is_predicted(self) -> bool:
        """当前帧 bbox 是否来自预测（非实际检测）"""
        return self.hit_streak == 0

    @property
    def velocity(self) -> tuple[float, float]:
        """当前运动速度 (vx, vy) 像素/帧（无滤波器，返回 0）"""
        return (0.0, 0.0)

    def update_with_detection(
        self, raw_bbox: np.ndarray, conf: float, frame_id: int
    ) -> None:
        """用新检测更新轨迹"""
        self.raw_bbox = raw_bbox.copy()
        self.bbox = raw_bbox.copy()
        self.conf = conf
        self.last_frame = frame_id
        self.hit_streak += 1
        self.total_hits += 1
        self._frames_lost = 0

        cx = int((self.bbox[0] + self.bbox[2]) / 2)
        cy = int((self.bbox[1] + self.bbox[3]) / 2)
        self.center_history.append((cx, cy))
        if len(self.center_history) > 120:
            self.center_history = self.center_history[-120:]

    def predict_position(self) -> np.ndarray:
        """目标消失时保持最后已知位置（静止预测）"""
        return self.bbox

    def mark_lost(self) -> None:
        """当前帧未匹配到检测"""
        self.hit_streak = 0
        self._frames_lost = 0  # 由 tracker 统一管理


class ClassFixedTracker:
    """
    按类别固定 ID 的多目标跟踪器。

    设计前提：每个类别在场景中始终只有一个实例（单杆、单扳手、单清洁剂）。

    跟踪策略：
      1. 每个 class_name 绑定固定的 track_id（首次出现时分配，永不改变）
      2. 匹配逻辑：纯按类别名一对一匹配
      3. 位置保持：目标消失时维持最后已知位置（静止预测）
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
                # 已存在的轨迹 → 更新位置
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

        # ── 2. 未匹配轨迹：保持最后位置 + 丢失状态更新 ──────────────────────
        to_remove: list[str] = []
        for cname, track in self._tracks.items():
            if cname not in matched_classes:
                # 保持最后已知位置（静止预测）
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
