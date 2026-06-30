"""
WebRTC Server (Skeleton)
────────────────────────
WebRTC 引擎接口，管理多个 PeerConnection。
"""

from __future__ import annotations

import abc
from typing import Any


class WebRTCServer(abc.ABC):
    """WebRTC 服务引擎基类"""

    @abc.abstractmethod
    async def start(self, **kwargs: Any) -> None:
        """启动 WebRTC 服务"""
        ...

    @abc.abstractmethod
    async def stop(self) -> None:
        """停止 WebRTC 服务并释放资源"""
        ...

    @abc.abstractmethod
    async def get_stats(self) -> dict:
        """获取服务运行统计"""
        ...

    @abc.abstractmethod
    def list_peers(self) -> list[str]:
        """列出当前活跃的 peer ID"""
        ...
