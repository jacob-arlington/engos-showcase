"""Lifecycle tracking for the EngOS AI tasks shown in agent activity surfaces."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentTaskRun


def queue_agent_task(
    db: Session,
    *,
    workspace_id: str,
    project_id: str,
    requested_by_user_id: str | None,
    task_type: str,
    source_id: str,
) -> AgentTaskRun:
    task = AgentTaskRun(
        workspace_id=workspace_id,
        project_id=project_id,
        requested_by_user_id=requested_by_user_id,
        task_type=task_type,
        source_id=source_id,
    )
    db.add(task)
    db.flush()
    return task


def claim_queued_agent_task(db: Session, *, task_type: str, source_id: str) -> str | None:
    task = db.scalar(
        select(AgentTaskRun)
        .where(
            AgentTaskRun.task_type == task_type,
            AgentTaskRun.source_id == source_id,
            AgentTaskRun.status == "queued",
        )
        .order_by(AgentTaskRun.queued_at, AgentTaskRun.id)
        .limit(1)
        .with_for_update()
    )
    if task is None:
        return None
    task.status = "running"
    task.started_at = datetime.now(timezone.utc)
    db.flush()
    return str(task.id)


def transition_agent_task(db: Session, task_id: str | None, status: str) -> None:
    if task_id is None:
        return
    task = db.get(AgentTaskRun, task_id)
    if task is None or status not in {"running", "completed", "failed"}:
        return
    if task.status in {"completed", "failed"}:
        return
    now = datetime.now(timezone.utc)
    if status == "running":
        if task.status == "queued":
            task.status = "running"
            task.started_at = task.started_at or now
        return
    task.status = status
    task.completed_at = task.completed_at or now
    if task.started_at is not None:
        started_at = task.started_at
        completed_at = task.completed_at
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if completed_at.tzinfo is None:
            completed_at = completed_at.replace(tzinfo=timezone.utc)
        elapsed_ms = int((completed_at - started_at).total_seconds() * 1000)
        task.duration_ms = max(0, elapsed_ms)


def fail_queued_agent_task(db: Session, task_id: str | None) -> None:
    transition_agent_task(db, task_id, "failed")
