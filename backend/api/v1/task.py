"""
Task API Routes
───────────────
/api/v1/task — 任务 CRUD。
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_task_service
from ...schemas.common import ApiResponse
from ...schemas.task import TaskCreate, TaskUpdate, TaskResponse, TaskListResponse
from ...services.task_service import TaskService

router = APIRouter(prefix="/task", tags=["task"])


@router.post("", response_model=ApiResponse[TaskResponse])
async def create_task(body: TaskCreate, svc: TaskService = Depends(get_task_service)):
    task = await svc.create_task(name=body.name, video_path=body.video_path, workstation=body.workstation)
    return ApiResponse.ok(data=TaskResponse.model_validate(task))


@router.get("", response_model=ApiResponse[TaskListResponse])
async def list_tasks(page: int = 1, page_size: int = 20, svc: TaskService = Depends(get_task_service)):
    offset = (page - 1) * page_size
    items, total = await svc.list_tasks(offset=offset, limit=page_size)
    data = TaskListResponse(
        items=[TaskResponse.model_validate(t) for t in items],
        total=total,
    )
    return ApiResponse.ok(data=data)


@router.get("/{task_id}", response_model=ApiResponse[TaskResponse])
async def get_task(task_id: int, svc: TaskService = Depends(get_task_service)):
    task = await svc.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return ApiResponse.ok(data=TaskResponse.model_validate(task))


@router.patch("/{task_id}", response_model=ApiResponse[TaskResponse])
async def update_task(task_id: int, body: TaskUpdate, svc: TaskService = Depends(get_task_service)):
    task = await svc.update_task(task_id, **body.model_dump(exclude_unset=True))
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return ApiResponse.ok(data=TaskResponse.model_validate(task))


@router.delete("/{task_id}", response_model=ApiResponse)
async def delete_task(task_id: int, svc: TaskService = Depends(get_task_service)):
    ok = await svc.delete_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Task not found")
    return ApiResponse.ok(message="deleted")
