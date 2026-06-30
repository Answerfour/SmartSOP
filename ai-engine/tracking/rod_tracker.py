"""
Rod Tracker (ByteTrack, Single-Rod)
────────────────────────────────────
单杆专用 ByteTrack 跟踪器 — 纯跟踪，不含任何业务/检测/姿态逻辑。

针对「视频中永远只有一个杆」的场景优化：
- 所有检测都用同一个 track_id = 1
"""

from __future__ import annotations

import numpy as np

import config


class RodTrack:
    """单根杆的跟踪轨迹（纯运动跟踪）"""

    def __init__(self, bbox: np.ndarray, conf: float, frame_id: int):
        self.track_id: int = 1  # 由 RodTracker 统一赋值
        self.bbox = bbox.copy()
        self.confidence = conf
        self.frame_id = frame_id
        self.time_since_update = 0
        self.hit_streak = 0
        self.state = "new"
        self.velocity = np.zeros(4, dtype=np.float32)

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

    def mark_lost(self, max_age: int) -> None:
        self.time_since_update += 1
        self.hit_streak = 0
        if self.time_since_update > max_age:
            self.state = "removed"
        else:
            self.state = "lost"


class RodTracker:
    """
    单杆专用跟踪器（纯跟踪，不含状态机）

    针对「视频中永远只有一个杆」的场景优化：
    - 所有检测都用同一个 track_id = 1
    """

    FIXED_TRACK_ID = 1

    def __init__(
        self,
        track_thresh: float = config.DEFAULT_TRACK_THRESH,
        track_buffer: int = config.DEFAULT_TRACK_BUFFER,
    ):
        self.track_thresh = track_thresh
        self.track_buffer = track_buffer
        self.frame_id = 0
        self._track: RodTrack | None = None

    def update(
        self,
        rod_bboxes: np.ndarray,
        rod_confs: np.ndarray,
    ) -> list[RodTrack]:
        self.frame_id += 1

        # 无检测
        if len(rod_bboxes) == 0:
            if self._track is not None:
                self._track.mark_lost(self.track_buffer)
                if self._track.state == "removed":
                    self._track = None
            return []

        # 有检测
        bbox = rod_bboxes[0]
        conf = rod_confs[0]

        if self._track is None:
            self._track = RodTrack(bbox, conf, self.frame_id)
            self._track.track_id = self.FIXED_TRACK_ID
        else:
            self._track.update(bbox, conf, self.frame_id)

        if self._track.state == "tracked":
            return [self._track]
        return []
