"""
WebSocket Connection Manager
────────────────────────────
管理 WebSocket 连接：按 session_id 分组，支持多客户端。

职责：
  - 接受/拒绝 WebSocket 连接
  - 按 session_id 维护活跃连接池
  - 自动清理断开的连接
  - 提供发送接口（单播/广播）
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Optional

from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)


class WSConnection:
    """单个 WebSocket 连接封装"""

    def __init__(self, ws: WebSocket, session_id: str):
        self.ws = ws
        self.session_id = session_id
        self.connected_at = time.time()
        self._queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=500)
        self._closed = False

    async def send_event(self, event: dict) -> bool:
        """
        非阻塞发送事件到队列

        Returns:
            bool: 是否成功入队
        """
        if self._closed:
            return False
        try:
            self._queue.put_nowait(event)
            return True
        except asyncio.QueueFull:
            # 队列满 → 丢弃最旧事件
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self._queue.put_nowait(event)
                return True
            except asyncio.QueueFull:
                return False

    async def flush_loop(self) -> None:
        """
        后台发送循环：从队列取出事件并通过 WebSocket 发送。
        由 handler 启动。
        """
        try:
            while not self._closed:
                event = await self._queue.get()
                if self._closed:
                    break
                await self.ws.send_json(event)
        except (WebSocketDisconnect, RuntimeError, Exception) as e:
            logger.debug(f"[WS] Send loop ended for {self.session_id}: {e}")
            self._closed = True

    async def close(self) -> None:
        """标记连接关闭"""
        self._closed = True

    def is_closed(self) -> bool:
        return self._closed


class WSConnectionManager:
    """
    WebSocket 连接管理器

    按 session_id 分组管理连接，支持：
      - 同一 session 多客户端（观察者模式）
      - 异步非阻塞广播
      - 自动清理断连
    """

    def __init__(self):
        # session_id → [WSConnection, ...]
        self._connections: dict[str, list[WSConnection]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket, session_id: str) -> WSConnection:
        """
        接受 WebSocket 连接并注册

        Args:
            ws: FastAPI WebSocket 对象
            session_id: 会话 ID

        Returns:
            WSConnection: 封装的连接对象
        """
        await ws.accept()
        conn = WSConnection(ws, session_id)

        async with self._lock:
            if session_id not in self._connections:
                self._connections[session_id] = []
            self._connections[session_id].append(conn)

        logger.info(
            f"[WS] Connected: session={session_id}, "
            f"total={len(self._connections[session_id])}"
        )
        return conn

    async def disconnect(self, session_id: str, conn: WSConnection) -> None:
        """移除并关闭指定连接"""
        async with self._lock:
            conns = self._connections.get(session_id, [])
            if conn in conns:
                conns.remove(conn)
            await conn.close()
            # 清理空列表
            if not conns:
                self._connections.pop(session_id, None)

        logger.info(f"[WS] Disconnected: session={session_id}")

    async def send_to_session(self, session_id: str, event: dict) -> int:
        """
        广播事件到指定 session 的所有连接

        Returns:
            int: 成功发送的连接数
        """
        conns = self._connections.get(session_id, [])
        if not conns:
            return 0

        sent = 0
        dead: list[WSConnection] = []
        for conn in conns:
            if conn.is_closed():
                dead.append(conn)
                continue
            ok = await conn.send_event(event)
            if ok:
                sent += 1
            else:
                dead.append(conn)

        # 清理死连接
        if dead:
            async with self._lock:
                for d in dead:
                    if d in conns:
                        conns.remove(d)
                    await d.close()
                if not conns:
                    self._connections.pop(session_id, None)

        return sent

    async def broadcast(self, event: dict) -> int:
        """
        广播事件到所有活跃 session

        Returns:
            int: 成功发送的总连接数
        """
        total = 0
        for session_id in list(self._connections.keys()):
            n = await self.send_to_session(session_id, event)
            total += n
        return total

    def active_sessions(self) -> dict[str, int]:
        """返回 {session_id: connection_count}"""
        return {
            sid: len(conns)
            for sid, conns in self._connections.items()
            if conns
        }

    def total_connections(self) -> int:
        """返回总连接数"""
        return sum(len(conns) for conns in self._connections.values())
