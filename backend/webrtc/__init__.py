"""
WebRTC Layer
────────────
基于 aiortc 的 WebRTC 视频流服务。

模块：
  - manager: PeerConnection 生命周期管理
  - signaling: SDP/ICE 信令交换
  - tracks: VideoStreamTrack 实现 + push_frame 接口
  - service: FastAPI 路由 + 服务集成

使用方式：
    from backend.webrtc import init_webrtc, get_manager, push_frame

    # 应用启动时
    init_webrtc()

    # 外部推送帧
    await push_frame(session_id, frame)
"""

from .manager import WebRTCManager, PeerSession
from .signaling import SignalingHandler
from .tracks import VideoTrackInput, SmartSOPVideoTrack, create_track
from .service import (
    router,
    init_webrtc,
    shutdown_webrtc,
    get_manager,
)

__all__ = [
    "WebRTCManager",
    "PeerSession",
    "SignalingHandler",
    "VideoTrackInput",
    "SmartSOPVideoTrack",
    "create_track",
    "router",
    "init_webrtc",
    "shutdown_webrtc",
    "get_manager",
]
