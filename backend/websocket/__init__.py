"""
WebSocket Real-Time Push Module
──────────────────────────────
实时数据通道：AI 结果 + 状态机 + 评分推送。

模块：
  - manager: WebSocket 连接管理（按 session_id 分组）
  - broadcaster: 异步事件广播器（EventBus 集成）
  - handler: FastAPI WebSocket 端点

WebSocket 端点：
  /ws/{session_id}  — 订阅指定会话的实时事件流

事件类型（JSON）：
  state_change  — 状态机状态变更
  ai_result     — AI 检测结果
  score_update  — 评分更新
  task_complete — 任务完成
"""

from .manager import WSConnectionManager
from .broadcaster import EventBroadcaster
from .handler import router

__all__ = [
    "WSConnectionManager",
    "EventBroadcaster",
    "router",
]
