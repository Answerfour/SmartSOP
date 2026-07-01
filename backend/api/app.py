"""
FastAPI Application Factory
────────────────────────────
创建并配置 FastAPI 应用实例。

注册模块：
  - REST API v1 路由 (task, assessment, state, score, report, ai_event, video)
  - WebRTC 信令路由 (/webrtc/offer, /webrtc/answer, /webrtc/ice-candidate)
  - WebSocket 推送路由 (/ws/{session_id})
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..models.database import init_db, close_db
from .v1 import task, assessment, state, score, report, ai_event, session, engine

# WebRTC & WebSocket
from ..webrtc.service import init_webrtc, shutdown_webrtc, router as webrtc_router
from ..websocket.handler import router as ws_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时初始化，关闭时释放"""
    # ── 启动 ──
    await init_db()

    # 初始化 WebRTC 服务
    try:
        init_webrtc()
        logger.info("[App] WebRTC service started")
    except ImportError:
        logger.warning("[App] aiortc not installed, WebRTC disabled")

    yield

    # ── 关闭 ──
    await shutdown_webrtc()
    await close_db()
    logger.info("[App] Shutdown complete")


def create_app() -> FastAPI:
    """FastAPI 应用工厂"""
    app = FastAPI(
        title="SmartSOP Backend",
        version="0.2.0",
        description="SOP 合规检测后端服务 — REST + WebRTC + WebSocket",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── 注册 v1 REST 路由 ──
    app.include_router(task.router, prefix="/api/v1")
    app.include_router(assessment.router, prefix="/api/v1")
    app.include_router(state.router, prefix="/api/v1")
    app.include_router(score.router, prefix="/api/v1")
    app.include_router(report.router, prefix="/api/v1")
    app.include_router(ai_event.router, prefix="/api/v1")
    app.include_router(session.router, prefix="/api/v1")
    app.include_router(engine.router, prefix="/api/v1")

    # ── 注册 WebRTC 信令路由 ──
    app.include_router(webrtc_router)

    # ── 注册 WebSocket 推送路由 ──
    app.include_router(ws_router)

    # ── 健康检查 ──
    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "services": {
                "rest_api": True,
                "webrtc": _check_webrtc(),
                "websocket": True,
            },
        }

    return app


def _check_webrtc() -> bool:
    """检查 WebRTC 服务是否可用"""
    try:
        from ..webrtc.service import get_manager
        get_manager()
        return True
    except (ImportError, RuntimeError):
        return False
