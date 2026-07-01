"""
Event Broadcaster
─────────────────
异步事件广播器：将事件标准化为 JSON 并推送到 WebSocket。

职责：
  - 标准化事件格式（统一 JSON schema）
  - 异步非阻塞广播（不阻塞主线程）
  - 与 EventBus 集成（订阅状态机事件）

事件类型：
  - state_change:  状态机状态变更
  - ai_result:     AI 检测结果
  - score_update:  评分更新
  - task_complete: 任务完成
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Optional

from .manager import WSConnectionManager

logger = logging.getLogger(__name__)

# ── 全局单例 ──────────────────────────────────────────────────────────────
_broadcaster: Optional["EventBroadcaster"] = None


def get_broadcaster() -> EventBroadcaster:
    """获取全局广播器实例"""
    global _broadcaster
    if _broadcaster is None:
        _broadcaster = EventBroadcaster()
    return _broadcaster


class EventBroadcaster:
    """
    异步事件广播器

    提供 publish_* 系列方法，将事件标准化后异步推送到 WebSocket。
    所有方法均为非阻塞：创建 asyncio.Task 执行广播。
    """

    def __init__(self, ws_manager: Optional[WSConnectionManager] = None):
        self._ws_manager = ws_manager or WSConnectionManager()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    @property
    def ws_manager(self) -> WSConnectionManager:
        return self._ws_manager

    def set_event_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """
        注入外部事件循环（uvicorn 线程）

        用于跨线程安全调度：main.py render 线程 → uvicorn asyncio 线程
        """
        self._loop = loop
        logger.info(f"[Broadcast] Event loop injected: {loop}")

    def _get_loop(self) -> Optional[asyncio.AbstractEventLoop]:
        """获取已注入的事件循环"""
        return self._loop

    def _schedule(self, coro) -> None:
        """跨线程安全调度协程到 uvicorn 事件循环"""
        loop = self._get_loop()
        if loop is None or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(coro, loop)
        except Exception as e:
            logger.error(f"[Broadcast] Schedule error: {e}")

    # ── 标准事件构造 ──────────────────────────────────────────────────────

    @staticmethod
    def _make_event(
        event_type: str,
        data: dict,
        session_id: Optional[str] = None,
    ) -> dict:
        """构造标准事件 JSON"""
        event = {
            "type": event_type,
            "timestamp": time.time(),
            **data,
        }
        if session_id:
            event["session_id"] = session_id
        return event

    # ── 广播方法 ──────────────────────────────────────────────────────────

    def publish_state_change(
        self,
        session_id: str,
        old_state: str,
        new_state: str,
        **extra: Any,
    ) -> None:
        """
        发布状态机变更事件

        JSON: {"type": "state_change", "state": "...", "prev_state": "...", "timestamp": ...}
        """
        event = self._make_event("state_change", {
            "state": new_state,
            "prev_state": old_state,
            **extra,
        }, session_id)
        self._schedule(self._ws_manager.send_to_session(session_id, event))

    def publish_ai_result(
        self,
        session_id: str,
        data: dict,
    ) -> None:
        """
        发布 AI 检测结果

        JSON: {"type": "ai_result", "data": {...}, "timestamp": ...}
        """
        event = self._make_event("ai_result", {"data": data}, session_id)
        self._schedule(self._ws_manager.send_to_session(session_id, event))

    def publish_score_update(
        self,
        session_id: str,
        score: int | float,
        reason: str = "",
        **extra: Any,
    ) -> None:
        """
        发布评分更新

        JSON: {"type": "score_update", "score": 95, "reason": "...", "timestamp": ...}
        """
        event = self._make_event("score_update", {
            "score": score,
            "reason": reason,
            **extra,
        }, session_id)
        self._schedule(self._ws_manager.send_to_session(session_id, event))

    def publish_task_complete(
        self,
        session_id: str,
        result: str = "PASS",
        **extra: Any,
    ) -> None:
        """
        发布任务完成

        JSON: {"type": "task_complete", "result": "PASS", "timestamp": ...}
        """
        event = self._make_event("task_complete", {
            "result": result,
            **extra,
        }, session_id)
        self._schedule(self._ws_manager.send_to_session(session_id, event))

    def publish_custom(
        self,
        session_id: str,
        event_type: str,
        data: dict,
    ) -> None:
        """发布自定义事件"""
        event = self._make_event(event_type, data, session_id)
        self._schedule(self._ws_manager.send_to_session(session_id, event))

    def publish_global(self, event_type: str, data: dict) -> None:
        """广播到所有 session"""
        event = self._make_event(event_type, data)
        self._schedule(self._ws_manager.broadcast(event))
