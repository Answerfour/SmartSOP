"""
Signaling Handler (Skeleton)
─────────────────────────────
SDP/ICE 信令交换接口定义。
"""

from __future__ import annotations

import abc
from typing import Any


class SignalingHandler(abc.ABC):
    """WebRTC 信令处理基类"""

    @abc.abstractmethod
    async def handle_offer(self, peer_id: str, sdp: str) -> dict:
        """处理远端 offer，返回本地 answer SDP"""
        ...

    @abc.abstractmethod
    async def handle_answer(self, peer_id: str, sdp: str) -> None:
        """处理远端 answer SDP"""
        ...

    @abc.abstractmethod
    async def handle_ice_candidate(self, peer_id: str, candidate: dict) -> None:
        """处理 ICE candidate"""
        ...

    @abc.abstractmethod
    async def create_offer(self, peer_id: str) -> dict:
        """创建本地 offer SDP"""
        ...
