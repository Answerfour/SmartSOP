"""
Assessment API Routes
─────────────────────
/api/v1/assessment — 考评会话管理。
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_assessment_service
from ...schemas.common import ApiResponse
from ...schemas.assessment import (
    AssessmentCreate, AssessmentResponse, AssessmentDetailResponse, AssessmentListResponse,
)
from ...services.assessment_service import AssessmentService

router = APIRouter(prefix="/assessment", tags=["assessment"])


@router.post("", response_model=ApiResponse[AssessmentResponse])
async def start_assessment(body: AssessmentCreate, svc: AssessmentService = Depends(get_assessment_service)):
    a = await svc.start_assessment(body.task_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return ApiResponse.ok(data=AssessmentResponse.model_validate(a))


@router.get("", response_model=ApiResponse[AssessmentListResponse])
async def list_assessments(page: int = 1, page_size: int = 20, svc: AssessmentService = Depends(get_assessment_service)):
    offset = (page - 1) * page_size
    items, total = await svc.list_assessments(offset=offset, limit=page_size)
    data = AssessmentListResponse(
        items=[AssessmentResponse.model_validate(a) for a in items],
        total=total,
    )
    return ApiResponse.ok(data=data)


@router.get("/{assessment_id}", response_model=ApiResponse[AssessmentDetailResponse])
async def get_assessment(assessment_id: int, svc: AssessmentService = Depends(get_assessment_service)):
    a = await svc.get_assessment(assessment_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    resp = AssessmentDetailResponse.model_validate(a)
    resp.state_transitions = [{"state": l.state, "action": l.action, "frame_id": l.frame_id} for l in a.state_logs]
    resp.scores = [{"state": s.state, "score": s.score} for s in a.scores]
    return ApiResponse.ok(data=resp)


@router.post("/{assessment_id}/finish", response_model=ApiResponse[AssessmentResponse])
async def finish_assessment(
    assessment_id: int,
    final_state: str = "",
    total_frames: int = 0,
    fps: float = 0.0,
    svc: AssessmentService = Depends(get_assessment_service),
):
    a = await svc.finish_assessment(assessment_id, final_state=final_state, total_frames=total_frames, fps=fps)
    if a is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return ApiResponse.ok(data=AssessmentResponse.model_validate(a))
