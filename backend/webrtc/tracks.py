"""
Video Track Input (Skeleton)
────────────────────────────
帧队列输入接口，供 ai-engine 管道消费。
"""

from __future__ import annotations

import abc
from typing import Any, Optional


class VideoTrackInput(abc.ABC):
    """视频轨道输入基类"""

    @abc.abstractmethod
    async def push_frame(self, frame: Any) -> None:
        """推送一帧视频数据到队列"""
        ...

    @abc.abstractmethod
    def create_track(self, track_id: str, **kwargs: Any) -> Any:
        """创建并返回一个新的视频 track 对象"""
        ...

    @abc.abstractmethod
    async def get_frame(self, timeout: float = 1.0) -> Optional[Any]:
        """从队列中获取一帧（超时返回 None）"""
        ...

    @abc.abstractmethod
    def is_active(self) -> bool:
        """当前 track 是否处于活跃状态"""
        ...
