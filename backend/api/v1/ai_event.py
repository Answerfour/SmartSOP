"""
AI Event API Routes
───────────────────
/api/v1/ai_event — 接收 ai-engine 结构化事件流。
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_ai_event_service
from ...schemas.common import ApiResponse
from ...schemas.ai_event import AIEventPayload
from ...services.ai_event_service import AIEventService

router = APIRouter(prefix="/ai_event", tags=["ai_event"])


@router.post("/{assessment_id}", response_model=ApiResponse)
async def receive_event(
    assessment_id: int,
    body: AIEventPayload,
    svc: AIEventService = Depends(get_ai_event_service),
):
    """接收并处理来自 ai-engine 的事件"""
    try:
        await svc.process_event(assessment_id, body.model_dump())
        return ApiResponse.ok(message="event processed")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Event processing failed: {e}")
