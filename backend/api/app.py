"""
FastAPI Application Factory
────────────────────────────
创建并配置 FastAPI 应用实例。
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ..models.database import init_db, close_db
from .v1 import task, assessment, state, score, report, ai_event, video


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时初始化数据库，关闭时释放连接"""
    await init_db()
    yield
    await close_db()


def create_app() -> FastAPI:
    """FastAPI 应用工厂"""
    app = FastAPI(
        title="SmartSOP Backend",
        version="0.1.0",
        description="SOP 合规检测后端服务",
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

    # 注册 v1 路由
    app.include_router(task.router, prefix="/api/v1")
    app.include_router(assessment.router, prefix="/api/v1")
    app.include_router(state.router, prefix="/api/v1")
    app.include_router(score.router, prefix="/api/v1")
    app.include_router(report.router, prefix="/api/v1")
    app.include_router(ai_event.router, prefix="/api/v1")
    app.include_router(video.router, prefix="/api/v1")

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app
