"""
Peer Connection Manager (Skeleton)
──────────────────────────────────
PeerConnection 生命周期管理接口。
"""

from __future__ import annotations

import abc
from typing import Any, Optional


class PeerManager(abc.ABC):
    """Peer 连接管理器基类"""

    @abc.abstractmethod
    async def create_peer(self, peer_id: str, **kwargs: Any) -> Any:
        """创建并注册一个新的 PeerConnection"""
        ...

    @abc.abstractmethod
    async def remove_peer(self, peer_id: str) -> bool:
        """移除并关闭指定 PeerConnection"""
        ...

    @abc.abstractmethod
    def list_peers(self) -> list[str]:
        """列出所有活跃 peer ID"""
        ...

    @abc.abstractmethod
    def get_peer(self, peer_id: str) -> Optional[Any]:
        """获取指定 peer 对象"""
        ...
