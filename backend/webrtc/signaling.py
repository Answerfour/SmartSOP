"""
WebRTC Signaling Handler
────────────────────────
SDP/ICE 信令交换：处理 offer/answer/ice-candidate。
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

try:
    from aiortc import RTCSessionDescription, RTCIceCandidate
except ImportError:
    RTCSessionDescription = None  # type: ignore[misc, assignment]
    RTCIceCandidate = None  # type: ignore[misc, assignment]

from .manager import WebRTCManager

logger = logging.getLogger(__name__)


class SignalingHandler:
    """
    WebRTC 信令处理器

    封装 SDP offer/answer 交换和 ICE candidate 处理。
    所有信令通过 REST API 传输（非 WebSocket 信令）。
    """

    def __init__(self, manager: WebRTCManager):
        self._manager = manager

    async def handle_offer(self, session_id: str, sdp: str, type_: str = "offer") -> dict:
        """
        处理远端 offer，返回本地 answer SDP

        Args:
            session_id: 会话 ID
            sdp: 远端 SDP offer 字符串
            type_: SDP 类型 (offer)

        Returns:
            dict: {"sdp": str, "type": "answer"}
        """
        if RTCSessionDescription is None:
            raise ImportError("aiortc is required for WebRTC signaling")

        # 创建或获取 peer；若已有 peer 但连接已关闭，则重建
        peer = self._manager.get_peer(session_id)
        if peer is None or peer.pc.connectionState in ("closed", "failed"):
            peer = await self._manager.create_peer(session_id)

        # 设置远端描述
        offer = RTCSessionDescription(sdp=sdp, type=type_)
        await peer.pc.setRemoteDescription(offer)

        # 创建本地 answer
        answer = await peer.pc.createAnswer()
        await peer.pc.setLocalDescription(answer)

        logger.info(f"[Signaling] Offer handled for session={session_id}")
        return {
            "sdp": peer.pc.localDescription.sdp,
            "type": peer.pc.localDescription.type,
        }

    async def handle_answer(self, session_id: str, sdp: str) -> None:
        """
        处理远端 answer SDP

        Args:
            session_id: 会话 ID
            sdp: 远端 SDP answer 字符串
        """
        if RTCSessionDescription is None:
            raise ImportError("aiortc is required for WebRTC signaling")

        peer = self._manager.get_peer(session_id)
        if peer is None:
            logger.warning(f"[Signaling] No peer for session={session_id}")
            return

        answer = RTCSessionDescription(sdp=sdp, type="answer")
        await peer.pc.setRemoteDescription(answer)
        logger.info(f"[Signaling] Answer handled for session={session_id}")

    async def handle_ice_candidate(
        self, session_id: str, candidate: dict
    ) -> None:
        """
        处理 ICE candidate

        Args:
            session_id: 会话 ID
            candidate: ICE candidate 字典
                {"candidate": str, "sdpMid": str, "sdpMLineIndex": int}
        """
        if RTCIceCandidate is None:
            raise ImportError("aiortc is required for WebRTC signaling")

        peer = self._manager.get_peer(session_id)
        if peer is None:
            logger.warning(f"[Signaling] No peer for session={session_id}")
            return

        # 解析 SDP candidate 字符串为 RTCIceCandidate 对象
        from aiortc.sdp import candidate_from_sdp
        candidate_str = candidate.get("candidate", "")
        if not candidate_str:
            logger.warning("[Signaling] Empty ICE candidate, ignoring")
            return

        ice_candidate = candidate_from_sdp(candidate_str)
        ice_candidate.sdpMid = candidate.get("sdpMid", "")
        ice_candidate.sdpMLineIndex = candidate.get("sdpMLineIndex", 0)
        await peer.pc.addRemoteCandidate(ice_candidate)
        logger.debug(f"[Signaling] ICE candidate added for session={session_id}")

    async def create_offer(self, session_id: str) -> dict:
        """
        创建本地 offer SDP（服务端发起连接时使用）

        Args:
            session_id: 会话 ID

        Returns:
            dict: {"sdp": str, "type": "offer"}
        """
        if RTCSessionDescription is None:
            raise ImportError("aiortc is required for WebRTC signaling")

        peer = self._manager.get_peer(session_id)
        if peer is None:
            peer = await self._manager.create_peer(session_id)

        offer = await peer.pc.createOffer()
        await peer.pc.setLocalDescription(offer)

        return {
            "sdp": peer.pc.localDescription.sdp,
            "type": peer.pc.localDescription.type,
        }
