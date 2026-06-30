"""
Task Service
────────────
任务 CRUD 业务逻辑。
"""

from __future__ import annotations

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.task import Task


class TaskService:
    """任务管理服务"""

    def __init__(self, db: AsyncSession):
        self._db = db

    async def create_task(self, name: str, video_path: str, workstation: str = "") -> Task:
        task = Task(name=name, video_path=video_path, workstation=workstation)
        self._db.add(task)
        await self._db.commit()
        await self._db.refresh(task)
        return task

    async def get_task(self, task_id: int) -> Task | None:
        return await self._db.get(Task, task_id)

    async def list_tasks(self, offset: int = 0, limit: int = 20) -> tuple[list[Task], int]:
        count_q = await self._db.execute(select(func.count(Task.id)))
        total = count_q.scalar_one()
        q = await self._db.execute(
            select(Task).order_by(Task.created_at.desc()).offset(offset).limit(limit)
        )
        return list(q.scalars().all()), total

    async def update_task(self, task_id: int, **kwargs) -> Task | None:
        task = await self._db.get(Task, task_id)
        if task is None:
            return None
        for k, v in kwargs.items():
            if v is not None and hasattr(task, k):
                setattr(task, k, v)
        await self._db.commit()
        await self._db.refresh(task)
        return task

    async def delete_task(self, task_id: int) -> bool:
        task = await self._db.get(Task, task_id)
        if task is None:
            return False
        await self._db.delete(task)
        await self._db.commit()
        return True
