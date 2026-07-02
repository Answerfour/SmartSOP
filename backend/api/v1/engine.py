"""
Engine API Routes
─────────────────
/api/v1/engine — AI 引擎控制端点。

提供：
  POST /api/v1/engine/start — 启动 AI 引擎
  POST /api/v1/engine/stop  — 停止 AI 引擎
  GET  /api/v1/engine/status — 获取引擎状态
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from ...schemas.common import ApiResponse
from ...engine.runner import get_engine_controller

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/engine", tags=["engine"])


class EngineStartRequest(BaseModel):
    video_path: Optional[str] = None
    sop_model: Optional[str] = None
    safety_model: Optional[str] = None
    loop: bool = True
    realtime: bool = True  # True=按原始帧率播放, False=加速（不限速）


@router.post("/start", response_model=ApiResponse)
async def engine_start(req: EngineStartRequest):
    """启动 AI 引擎（视频分析 + SOP 状态机）"""
    controller = get_engine_controller()

    # 默认模型路径
    sop_model = req.sop_model
    safety_model = req.safety_model

    if not sop_model:
        from pathlib import Path
        project_root = Path(__file__).resolve().parent.parent.parent.parent
        default_sop = project_root / "models" / "detection" / "yolo12s-sop.pt"
        default_safety = project_root / "models" / "detection" / "yolo12s-safety.pt"
        if default_sop.exists():
            sop_model = str(default_sop)
        if default_safety.exists():
            safety_model = str(default_safety)

    result = controller.start(
        video_path=req.video_path,
        sop_model=sop_model,
        safety_model=safety_model,
        loop=req.loop,
        realtime=req.realtime,
    )

    logger.info(f"[Engine API] Start: {result}")
    return ApiResponse.ok(data=result)


@router.post("/stop", response_model=ApiResponse)
async def engine_stop():
    """停止 AI 引擎"""
    controller = get_engine_controller()
    result = controller.stop()
    logger.info(f"[Engine API] Stop: {result}")
    return ApiResponse.ok(data=result)


@router.get("/status", response_model=ApiResponse)
async def engine_status():
    """获取 AI 引擎当前状态"""
    controller = get_engine_controller()
    status = controller.get_status()
    return ApiResponse.ok(data=status)
