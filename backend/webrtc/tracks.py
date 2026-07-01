"""
Video Track Input
─────────────────
基于 aiortc 的 VideoStreamTrack 实现。
提供帧队列输入接口 push_frame()，供外部（runner/AI pipeline）推送视频帧。

视频帧来源可插拔：支持 queue / callback 两种模式。
WebRTC 模块内不包含任何 AI 推理逻辑。
"""

from __future__ import annotations

import asyncio
import fractions
import time
from typing import Any, Optional

import numpy as np

try:
    import av
    from aiortc import VideoStreamTrack
except ImportError:
    av = None
    VideoStreamTrack = object  # type: ignore[misc, assignment]


class VideoTrackInput:
    """
    视频帧队列管理器

    外部通过 push_frame() 推送 OpenCV BGR ndarray 帧，
    VideoTrack 通过 get_frame() 消费帧并转为 av.VideoFrame。
    """

    def __init__(self, max_queue_size: int = 5):
        self._queue: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=max_queue_size)
        self._active = True
        self._last_frame: Optional[np.ndarray] = None

    async def push_frame(self, frame: Any) -> None:
        """
        推送一帧视频数据到队列（线程安全）

        Args:
            frame: numpy ndarray (BGR) 或其他可转换格式
        """
        if not self._active:
            return
        if isinstance(frame, np.ndarray):
            bgr_frame = frame
        else:
            bgr_frame = np.asarray(frame)

        self._last_frame = bgr_frame
        # 非阻塞：队列满时丢弃旧帧
        try:
            self._queue.put_nowait(bgr_frame)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()  # 丢弃最旧帧
            except asyncio.QueueEmpty:
                pass
            try:
                self._queue.put_nowait(bgr_frame)
            except asyncio.QueueFull:
                pass

    async def get_frame(self, timeout: float = 1.0) -> Optional[np.ndarray]:
        """从队列中获取一帧（超时返回 None 或最后一帧）"""
        try:
            return await asyncio.wait_for(self._queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return self._last_frame

    def is_active(self) -> bool:
        """当前 track 是否处于活跃状态"""
        return self._active

    def stop(self) -> None:
        """停止帧输入"""
        self._active = False


class SmartSOPVideoTrack(VideoStreamTrack):
    """
    自定义 VideoStreamTrack

    从 VideoTrackInput 队列消费帧，转为 av.VideoFrame 供 WebRTC 传输。
    不含任何 AI 处理逻辑 — 帧来源完全由外部 push_frame() 控制。
    """

    kind = "video"

    def __init__(self, track_input: VideoTrackInput):
        if av is None:
            raise ImportError("av and aiortc are required for VideoTrack")
        super().__init__()
        self._input = track_input
        self._timestamp = 0
        self._start_time: Optional[float] = None
        # 使用 1/30 的时间基（30fps 默认）
        self._time_base = fractions.Fraction(1, 90000)
        self._fps = 30

    async def recv(self) -> av.VideoFrame:
        """
        aiortc 回调：获取下一帧视频

        Returns:
            av.VideoFrame: YUV420P 格式的视频帧
        """
        pts = self._timestamp
        # 递增时间戳（90kHz 时钟）
        self._timestamp += int(90000 / self._fps)

        # 从队列获取帧（最多等待 100ms）
        frame_data = await self._input.get_frame(timeout=0.1)
        if frame_data is None:
            # 无帧时生成黑色帧
            frame = av.VideoFrame(width=640, height=480, format="rgb24")
            for p in frame.planes:
                p.update(bytes(p.buffer_size))
        else:
            # BGR → RGB 转换
            if len(frame_data.shape) == 3 and frame_data.shape[2] == 3:
                rgb = frame_data[:, :, ::-1].copy()  # BGR → RGB
                frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            else:
                frame = av.VideoFrame.from_ndarray(frame_data, format="rgb24")

        frame.pts = pts
        frame.time_base = self._time_base
        return frame


def create_track(track_id: str, track_input: VideoTrackInput) -> SmartSOPVideoTrack:
    """工厂函数：创建视频 track"""
    return SmartSOPVideoTrack(track_input)
