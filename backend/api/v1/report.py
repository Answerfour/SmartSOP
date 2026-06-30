"""
Report API Routes
─────────────────
/api/v1/report — 报告生成与查询。
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_report_service
from ...schemas.common import ApiResponse
from ...schemas.report import ReportResponse, ReportListResponse
from ...services.report_service import ReportService

router = APIRouter(prefix="/report", tags=["report"])


@router.post("/{assessment_id}", response_model=ApiResponse[ReportResponse])
async def generate_report(assessment_id: int, svc: ReportService = Depends(get_report_service)):
    result = await svc.generate_report(assessment_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Assessment not found")
    return ApiResponse.ok(data=ReportResponse.model_validate(result))


@router.get("", response_model=ApiResponse[ReportListResponse])
async def list_reports(page: int = 1, page_size: int = 20, svc: ReportService = Depends(get_report_service)):
    offset = (page - 1) * page_size
    items, total = await svc.list_reports(offset=offset, limit=page_size)
    data = ReportListResponse(
        items=[ReportResponse.model_validate(r) for r in items],
        total=total,
    )
    return ApiResponse.ok(data=data)


@router.get("/{report_id}", response_model=ApiResponse[ReportResponse])
async def get_report(report_id: int, svc: ReportService = Depends(get_report_service)):
    result = await svc.get_report(report_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return ApiResponse.ok(data=ReportResponse.model_validate(result))
