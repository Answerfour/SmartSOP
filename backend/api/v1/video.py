"""
Video API Routes (Placeholder)
──────────────────────────────
/api/v1/video — WebRTC 视频流 placeholder 接口。
实际实现由 webrtc/ 模块接管。
"""

from fastapi import APIRouter

from ...schemas.common import ApiResponse

router = APIRouter(prefix="/video", tags=["video"])


@router.get("/streams", response_model=ApiResponse)
async def list_streams():
    """列出活跃视频流（placeholder）"""
    return ApiResponse.ok(data={"streams": []}, message="WebRTC not yet implemented")


@router.post("/offer", response_model=ApiResponse)
async def webrtc_offer(body: dict):
    """WebRTC offer 交换入口（placeholder）"""
    return ApiResponse.error(code=501, message="WebRTC signaling not yet implemented")
