"""
WebRTC Service
──────────────
WebRTC 服务层：封装 Manager + Signaling，提供 FastAPI 路由。

REST 端点：
  POST /webrtc/offer         — 处理远端 offer，返回 answer
  POST /webrtc/answer        — 处理远端 answer
  POST /webrtc/ice-candidate — 处理 ICE candidate
  GET  /webrtc/stats         — 获取连接统计
  POST /webrtc/close/{sid}   — 关闭指定会话
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .manager import WebRTCManager
from .signaling import SignalingHandler

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webrtc", tags=["WebRTC"])

# ── 全局单例（由 service 初始化时注入）──────────────────────────────────────
_manager: Optional[WebRTCManager] = None
_signaling: Optional[SignalingHandler] = None


# ── Pydantic 请求/响应模型 ────────────────────────────────────────────────
class OfferRequest(BaseModel):
    session_id: str
    sdp: str
    type: str = "offer"


class AnswerRequest(BaseModel):
    session_id: str
    sdp: str


class ICECandidateRequest(BaseModel):
    session_id: str
    candidate: dict


class SDPResponse(BaseModel):
    sdp: str
    type: str


class StatsResponse(BaseModel):
    active_peers: int
    peer_ids: list[str]


# ── 初始化 / 关闭 ────────────────────────────────────────────────────────
def init_webrtc() -> tuple[WebRTCManager, SignalingHandler]:
    """初始化 WebRTC 服务（应用启动时调用）"""
    global _manager, _signaling
    _manager = WebRTCManager()
    _signaling = SignalingHandler(_manager)
    logger.info("[WebRTC] Service initialized")
    return _manager, _signaling


async def shutdown_webrtc() -> None:
    """关闭 WebRTC 服务（应用关闭时调用）"""
    global _manager
    if _manager is not None:
        await _manager.close_all()
        logger.info("[WebRTC] Service shutdown complete")


def get_manager() -> WebRTCManager:
    """获取 WebRTC Manager 实例"""
    if _manager is None:
        raise RuntimeError("WebRTC service not initialized. Call init_webrtc() first.")
    return _manager


# ── REST 端点 ─────────────────────────────────────────────────────────────
@router.post("/offer", response_model=SDPResponse)
async def webrtc_offer(req: OfferRequest):
    """处理远端 offer，返回本地 answer SDP"""
    if _signaling is None:
        raise HTTPException(status_code=503, detail="WebRTC not initialized")
    try:
        result = await _signaling.handle_offer(
            session_id=req.session_id,
            sdp=req.sdp,
            type_=req.type,
        )
        return SDPResponse(sdp=result["sdp"], type=result["type"])
    except Exception as e:
        logger.error(f"[WebRTC] Offer error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/answer")
async def webrtc_answer(req: AnswerRequest):
    """处理远端 answer SDP"""
    if _signaling is None:
        raise HTTPException(status_code=503, detail="WebRTC not initialized")
    try:
        await _signaling.handle_answer(
            session_id=req.session_id,
            sdp=req.sdp,
        )
        return {"status": "ok"}
    except Exception as e:
        logger.error(f"[WebRTC] Answer error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/ice-candidate")
async def webrtc_ice_candidate(req: ICECandidateRequest):
    """处理 ICE candidate"""
    if _signaling is None:
        raise HTTPException(status_code=503, detail="WebRTC not initialized")
    try:
        await _signaling.handle_ice_candidate(
            session_id=req.session_id,
            candidate=req.candidate,
        )
        return {"status": "ok"}
    except Exception as e:
        logger.error(f"[WebRTC] ICE candidate error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats", response_model=StatsResponse)
async def webrtc_stats():
    """获取 WebRTC 连接统计"""
    if _manager is None:
        raise HTTPException(status_code=503, detail="WebRTC not initialized")
    stats = await _manager.get_stats()
    return StatsResponse(**stats)


@router.post("/close/{session_id}")
async def webrtc_close(session_id: str):
    """关闭指定 WebRTC 会话"""
    if _manager is None:
        raise HTTPException(status_code=503, detail="WebRTC not initialized")
    closed = await _manager.close_peer(session_id)
    if not closed:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return {"status": "closed", "session_id": session_id}
