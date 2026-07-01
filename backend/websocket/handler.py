"""
WebSocket Handler
─────────────────
FastAPI WebSocket 端点：/ws/{session_id}

连接后自动进入发送循环，持续接收来自 EventBroadcaster 的事件推送。
客户端断开时自动清理连接。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from .manager import WSConnectionManager, WSConnection
from .broadcaster import get_broadcaster

logger = logging.getLogger(__name__)

router = APIRouter(tags=["WebSocket"])

# ── 全局 WS 管理器 ────────────────────────────────────────────────────────
_ws_manager: WSConnectionManager | None = None


def get_ws_manager() -> WSConnectionManager:
    """获取或创建全局 WS 管理器"""
    global _ws_manager
    if _ws_manager is None:
        _ws_manager = WSConnectionManager()
        # 注入到全局 broadcaster
        bc = get_broadcaster()
        bc._ws_manager = _ws_manager
    return _ws_manager


# ── WebSocket 端点 ────────────────────────────────────────────────────────
@router.websocket("/ws/{session_id}")
async def websocket_endpoint(ws: WebSocket, session_id: str):
    """
    WebSocket 实时事件推送端点

    连接后：
      1. 发送 welcome 事件
      2. 进入发送循环（从队列取事件发送）
      3. 断开时自动清理
    """
    manager = get_ws_manager()
    conn = await manager.connect(ws, session_id)

    # 发送欢迎消息
    await ws.send_json({
        "type": "connected",
        "session_id": session_id,
        "message": "WebSocket connection established",
    })

    logger.info(f"[WS] Client connected: session={session_id}")

    try:
        # 启动发送循环（阻塞直到连接断开）
        await conn.flush_loop()
    except WebSocketDisconnect:
        logger.info(f"[WS] Client disconnected: session={session_id}")
    except Exception as e:
        logger.error(f"[WS] Error in session {session_id}: {e}")
    finally:
        await manager.disconnect(session_id, conn)
        logger.info(f"[WS] Cleanup done: session={session_id}")


# ── 统计端点（REST）───────────────────────────────────────────────────────
@router.get("/ws/stats")
async def ws_stats():
    """获取 WebSocket 连接统计"""
    manager = get_ws_manager()
    return {
        "active_sessions": manager.active_sessions(),
        "total_connections": manager.total_connections(),
    }
