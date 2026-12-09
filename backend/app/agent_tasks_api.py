from __future__ import annotations

from datetime import datetime
from statistics import median

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api import ensure_user, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import AgentTaskRun, Project
from app.schemas import Principal


router = APIRouter(prefix="/api")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


@router.get("/agent-tasks")
def list_agent_tasks(
    project_id: str | None = None,
    workspace_id: str | None = None,
    principal: Principal = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(status_code=403, detail="An active workspace account is required.")
    if project_id:
        project = db.get(Project, project_id)
        if project is None or (workspace_id and project.workspace_id != workspace_id):
            raise HTTPException(status_code=404, detail="Project not found")
        workspace_id = project.workspace_id
    elif not workspace_id:
        raise HTTPException(status_code=422, detail="Select an authorized project or workspace to view EngOS AI task activity.")

    require_workspace_access(db, user, workspace_id)
    conditions = [AgentTaskRun.workspace_id == workspace_id]
    if project_id:
        conditions.append(AgentTaskRun.project_id == project_id)

    counts = {
        str(status): int(count)
        for status, count in db.execute(
            select(AgentTaskRun.status, func.count(AgentTaskRun.id))
            .where(*conditions)
            .group_by(AgentTaskRun.status)
        ).all()
    }
    durations = [
        int(value)
        for value in db.scalars(
            select(AgentTaskRun.duration_ms)
            .where(*conditions, AgentTaskRun.duration_ms.is_not(None))
        ).all()
        if value is not None
    ]
    rows = db.execute(
        select(AgentTaskRun, Project.name)
        .join(Project, Project.id == AgentTaskRun.project_id)
        .where(*conditions)
        .order_by(AgentTaskRun.queued_at.desc(), AgentTaskRun.id.desc())
        .limit(200)
    ).all()
    tasks = [
        {
            "id": task.id,
            "task_type": task.task_type,
            "project_id": task.project_id,
            "project_name": project_name,
            "status": task.status,
            "queued_at": _iso(task.queued_at),
            "started_at": _iso(task.started_at),
            "completed_at": _iso(task.completed_at),
            "duration_ms": task.duration_ms,
        }
        for task, project_name in rows
    ]
    return {
        "source": "persisted_engos_ai_task_runs",
        "scope": {"workspace_id": workspace_id, "project_id": project_id},
        "summary": {
            "queued": counts.get("queued", 0),
            "running": counts.get("running", 0),
            "completed": counts.get("completed", 0),
            "failed": counts.get("failed", 0),
            "tracked": sum(counts.values()),
            "median_duration_ms": int(median(durations)) if durations else None,
            "duration_sample_count": len(durations),
        },
        "tasks": tasks,
        "capabilities": {
            "policy_inventory_available": False,
            "task_controls_available": False,
        },
    }
