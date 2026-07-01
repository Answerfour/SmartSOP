"""
WebRTC Peer Connection Manager
────────────────────────────────
管理 RTCPeerConnection 生命周期：创建、查询、关闭。

每个 session_id 对应一个 RTCPeerConnection。
支持多用户连接，自动释放失效连接。
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

try:
    from aiortc import RTCPeerConnection, RTCSessionDescription
except ImportError:
    RTCPeerConnection = None  # type: ignore[misc, assignment]
    RTCSessionDescription = None  # type: ignore[misc, assignment]

from .tracks import VideoTrackInput, SmartSOPVideoTrack

logger = logging.getLogger(__name__)


class PeerSession:
    """单个 WebRTC 会话封装"""

    def __init__(self, session_id: str):
        if RTCPeerConnection is None:
            raise ImportError("aiortc is required for WebRTC")
        self.session_id = session_id
        self.pc = RTCPeerConnection()
        self.track_input = VideoTrackInput()
        self.video_track: Optional[SmartSOPVideoTrack] = None
        self.created_at: float = asyncio.get_event_loop().time()

        # 注册连接状态回调
        @self.pc.on("connectionstatechange")
        async def on_connectionstatechange():
            state = self.pc.connectionState
            logger.info(
                f"[WebRTC] session={session_id} connectionState={state}"
            )
            if state in ("failed", "closed"):
                # 自动清理失效连接（由 manager 处理）
                pass

    async def add_video_track(self) -> SmartSOPVideoTrack:
        """创建并添加视频 track"""
        self.video_track = SmartSOPVideoTrack(self.track_input)
        self.pc.addTrack(self.video_track)
        return self.video_track

    async def close(self) -> None:
        """关闭 PeerConnection 并释放资源"""
        self.track_input.stop()
        await self.pc.close()
        logger.info(f"[WebRTC] session={session_id} closed")


class WebRTCManager:
    """
    WebRTC Peer 连接管理器

    职责：
      - 按 session_id 创建/查询/关闭 RTCPeerConnection
      - 维护活跃会话映射
      - 支持外部 push_frame() 推送视频帧
    """

    def __init__(self):
        self._peers: dict[str, PeerSession] = {}
        self._lock = asyncio.Lock()

    async def create_peer(self, session_id: str, **kwargs: Any) -> PeerSession:
        """
        创建并注册一个新的 PeerConnection

        Args:
            session_id: 会话唯一标识

        Returns:
            PeerSession: 包含 RTCPeerConnection 的会话对象
        """
        async with self._lock:
            # 如果已存在，先关闭旧的
            if session_id in self._peers:
                old = self._peers[session_id]
                await old.close()
                del self._peers[session_id]

            peer = PeerSession(session_id)
            await peer.add_video_track()
            self._peers[session_id] = peer
            logger.info(f"[WebRTC] Created peer for session={session_id}")
            return peer

    def get_peer(self, session_id: str) -> Optional[PeerSession]:
        """获取指定 peer 对象"""
        return self._peers.get(session_id)

    async def close_peer(self, session_id: str) -> bool:
        """移除并关闭指定 PeerConnection"""
        async with self._lock:
            peer = self._peers.pop(session_id, None)
            if peer is not None:
                await peer.close()
                return True
            return False

    def list_peers(self) -> list[str]:
        """列出所有活跃 peer ID"""
        return list(self._peers.keys())

    async def push_frame(self, session_id: str, frame: Any) -> bool:
        """
        外部（runner）推送视频帧到指定 session

        Args:
            session_id: 目标会话 ID
            frame: numpy ndarray (BGR) 视频帧

        Returns:
            bool: 是否成功推送
        """
        peer = self._peers.get(session_id)
        if peer is None or not peer.track_input.is_active():
            return False
        await peer.track_input.push_frame(frame)
        return True

    async def push_frame_all(self, frame: Any) -> int:
        """
        广播视频帧到所有活跃 session

        Returns:
            int: 成功推送的 session 数量
        """
        count = 0
        for session_id, peer in list(self._peers.items()):
            if peer.track_input.is_active():
                await peer.track_input.push_frame(frame)
                count += 1
        return count

    async def close_all(self) -> None:
        """关闭所有 PeerConnection"""
        async with self._lock:
            for session_id, peer in self._peers.items():
                try:
                    await peer.close()
                except Exception as e:
                    logger.warning(f"[WebRTC] Error closing {session_id}: {e}")
            self._peers.clear()

    async def get_stats(self) -> dict:
        """获取服务运行统计"""
        return {
            "active_peers": len(self._peers),
            "peer_ids": self.list_peers(),
        }

    async def cleanup_stale(self, max_age: float = 3600.0) -> int:
        """清理超时的失效连接"""
        now = asyncio.get_event_loop().time()
        stale = []
        for sid, peer in self._peers.items():
            if peer.pc.connectionState in ("failed", "closed"):
                stale.append(sid)
            elif (now - peer.created_at) > max_age:
                stale.append(sid)
        for sid in stale:
            await self.close_peer(sid)
        return len(stale)
