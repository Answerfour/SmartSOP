"""
State API Routes
────────────────
/api/v1/state — 状态查询与转换历史。
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_state_service
from ...schemas.common import ApiResponse
from ...schemas.state import StateResponse, StateTransitionResponse
from ...services.state_service import StateService

router = APIRouter(prefix="/state", tags=["state"])


@router.get("/{assessment_id}", response_model=ApiResponse[StateResponse])
async def get_current_state(assessment_id: int, svc: StateService = Depends(get_state_service)):
    result = await svc.get_current_state(assessment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return ApiResponse.ok(data=result)


@router.get("/{assessment_id}/transitions", response_model=ApiResponse[list[StateTransitionResponse]])
async def get_transitions(assessment_id: int, svc: StateService = Depends(get_state_service)):
    transitions = await svc.get_transitions(assessment_id)
    return ApiResponse.ok(data=transitions)
