"""
Score API Routes
────────────────
/api/v1/score — 评分触发与查询。
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_score_service
from ...schemas.common import ApiResponse
from ...schemas.score import ScoreResponse
from ...services.score_service import ScoreService

router = APIRouter(prefix="/score", tags=["score"])


@router.post("/{assessment_id}/evaluate", response_model=ApiResponse[ScoreResponse])
async def evaluate_assessment(assessment_id: int, svc: ScoreService = Depends(get_score_service)):
    result = await svc.evaluate_assessment(assessment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return ApiResponse.ok(data=result)


@router.get("/{assessment_id}", response_model=ApiResponse[ScoreResponse])
async def get_scores(assessment_id: int, svc: ScoreService = Depends(get_score_service)):
    result = await svc.get_scores(assessment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return ApiResponse.ok(data=result)
