"""
Session API Routes
──────────────────
/api/v1/session — 当前会话信息查询。

提供：
  GET /api/v1/session — 获取当前会话状态（状态机 + 连接统计）
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter

from ...schemas.common import ApiResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/session", tags=["session"])

# ── 全局会话状态（由 main.py 注入）───────────────────────────────────────
_session_state: dict = {
    "session_id": "default",
    "state_machine_state": "S0: 劳保检查",
    "host": "0.0.0.0",
    "port": 8000,
}


def update_session_state(**kwargs) -> None:
    """更新会话状态（由 app/main.py 调用）"""
    _session_state.update(kwargs)


@router.get("", response_model=ApiResponse)
async def get_session():
    """获取当前会话信息"""
    # 动态获取 WebRTC/WebSocket 统计
    webrtc_stats = {"active_peers": 0, "peer_ids": []}
    ws_stats = {"active_sessions": {}, "total_connections": 0}

    try:
        from ...webrtc.service import get_manager
        mgr = get_manager()
        import asyncio
        # 在异步上下文中安全调用
        webrtc_stats = await mgr.get_stats()
    except (ImportError, RuntimeError):
        pass

    try:
        from ...websocket.handler import get_ws_manager
        ws_mgr = get_ws_manager()
        ws_stats = {
            "active_sessions": ws_mgr.active_sessions(),
            "total_connections": ws_mgr.total_connections(),
        }
    except Exception:
        pass

    data = {
        **_session_state,
        "webrtc": webrtc_stats,
        "websocket": ws_stats,
        "endpoints": {
            "webrtc_offer": f"http://{_session_state['host']}:{_session_state['port']}/webrtc/offer",
            "websocket": f"ws://{_session_state['host']}:{_session_state['port']}/ws/{_session_state['session_id']}",
            "health": f"http://{_session_state['host']}:{_session_state['port']}/health",
            "docs": f"http://{_session_state['host']}:{_session_state['port']}/docs",
        },
    }
    return ApiResponse.ok(data=data)
