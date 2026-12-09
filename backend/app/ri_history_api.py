"""Read-only RI session inventory and recorded activity, scoped to membership."""
from datetime import timezone
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session
from app.api import ensure_user, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import AnalysisRun, AuditEvent, ChatMessage, Project, Requirement, RISession, Workspace
from app.schemas import Principal

router = APIRouter(prefix='/api')
Kind = Literal['projects', 'workspaces']
Cursor = Annotated[str | None, Query(min_length=1, max_length=36)]


def stamp(value):
    if value is None:
        return None
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat()


def scope(db, principal, kind, scope_id, response):
    response.headers['Cache-Control'] = 'no-store, private'
    user = ensure_user(db, principal)
    if not user.is_active:
        raise HTTPException(403, 'An active workspace account is required.')
    project = db.get(Project, scope_id) if kind == 'projects' else None
    workspace = db.get(Workspace, project.workspace_id if project else scope_id) if kind == 'workspaces' or project else None
    if workspace is None:
        raise HTTPException(404, 'RI history scope not found.')
    require_workspace_access(db, user, workspace.id)
    db.commit()
    query = select(RISession).where(RISession.workspace_id == workspace.id,
        RISession.project_id.in_(select(Project.id).where(Project.workspace_id == workspace.id)))
    if project:
        query = query.where(RISession.project_id == project.id)
    return workspace, project, query


def root(workspace, project):
    return {'workspace_id': workspace.id, 'workspace_name': workspace.name, 'project_id': project.id if project else None,
        'scope_name': project.name if project else workspace.name + ' - All Projects', 'read_only': True}


def count(db, query):
    return db.scalar(select(func.count()).select_from(query.subquery()))


def page(db, query, model, time_column, before):
    if before:
        anchor = db.scalar(query.where(model.id == before))
        if anchor is None:
            raise HTTPException(404, 'Activity cursor not found in this scope.')
        instant = getattr(anchor, time_column.key)
        query = query.where(or_(time_column < instant, and_(time_column == instant, model.id < anchor.id)))
    rows = db.scalars(query.order_by(time_column.desc(), model.id.desc()).limit(51)).all()
    return rows[:50], rows[49].id if len(rows) > 50 else None


def session_rows(db, rows):
    ids = [row.id for row in rows]
    projects = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_([row.project_id for row in rows]))).all())
    messages = dict(db.execute(select(ChatMessage.session_id, func.count()).where(ChatMessage.session_id.in_(ids)).group_by(ChatMessage.session_id)).all())
    runs = dict(db.execute(select(AnalysisRun.session_id, func.count()).join(RISession, RISession.id == AnalysisRun.session_id)
        .where(AnalysisRun.session_id.in_(ids), AnalysisRun.requirement_id == RISession.requirement_id).group_by(AnalysisRun.session_id)).all())
    return [{'id': row.id, 'workspace_id': row.workspace_id, 'project_id': row.project_id,
        'project_name': projects[row.project_id], 'title': row.title, 'status': row.status,
        'requirement_id': row.requirement_id, 'created_at': stamp(row.created_at), 'updated_at': stamp(row.updated_at),
        'message_count': messages.get(row.id, 0), 'analysis_run_count': runs.get(row.id, 0)} for row in rows]


@router.get('/{kind}/{scope_id}/ri-session-history')
def inventory(kind: Kind, scope_id: str, response: Response, state: Literal['all', 'active'] = 'all', before: Cursor = None,
              principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    workspace, project, query = scope(db, principal, kind, scope_id, response)
    active = query.where(RISession.status == 'active')
    filtered = active if state == 'active' else query
    rows, cursor = page(db, filtered, RISession, RISession.updated_at, before)
    return {**root(workspace, project), 'state': state, 'total': count(db, query), 'active_total': count(db, active),
        'filtered_total': count(db, filtered), 'sessions': session_rows(db, rows), 'next_cursor': cursor}


def get_session(db, query, session_id):
    session = db.scalar(query.where(RISession.id == session_id))
    if session is None:
        raise HTTPException(404, 'RI session not found in this scope.')
    requirement = db.get(Requirement, session.requirement_id)
    if requirement is None or requirement.project_id != session.project_id or requirement.workspace_id != session.workspace_id:
        raise HTTPException(409, 'The saved session requirement does not match its project. Its content is unavailable.')
    return session, requirement


@router.get('/{kind}/{scope_id}/ri-session-history/{session_id}')
def detail(kind: Kind, scope_id: str, session_id: str, response: Response,
           principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    workspace, project, query = scope(db, principal, kind, scope_id, response)
    session, requirement = get_session(db, query, session_id)
    return {**root(workspace, project), 'session': session_rows(db, [session])[0],
        'requirement': {'id': requirement.id, 'title': requirement.title, 'status': requirement.status}}


@router.get('/{kind}/{scope_id}/ri-session-history/{session_id}/activity')
def activity(kind: Kind, scope_id: str, session_id: str, response: Response, section: Literal['analysis', 'audit'] = 'analysis',
             before: Cursor = None, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    workspace, project, query = scope(db, principal, kind, scope_id, response)
    session, _ = get_session(db, query, session_id)
    runs = select(AnalysisRun).where(AnalysisRun.session_id == session.id, AnalysisRun.requirement_id == session.requirement_id)
    if section == 'analysis':
        records = runs
        rows, cursor = page(db, records, AnalysisRun, AnalysisRun.created_at, before)
        items = [{'id': row.id, 'status': row.status, 'created_at': stamp(row.created_at), 'completed_at': stamp(row.completed_at)} for row in rows]
    else:
        records = select(AuditEvent).where(or_(
            and_(AuditEvent.entity_type == 'ri_session', AuditEvent.entity_id == session.id),
            and_(AuditEvent.entity_type == 'analysis_run', AuditEvent.entity_id.in_(runs.with_only_columns(AnalysisRun.id)))))
        rows, cursor = page(db, records, AuditEvent, AuditEvent.created_at, before)
        items = [{'id': row.id, 'action': row.action, 'actor_name': row.actor_name, 'entity_type': row.entity_type,
            'entity_id': row.entity_id, 'created_at': stamp(row.created_at)} for row in rows]
    return {**root(workspace, project), 'session_id': session.id, 'section': section,
        'total': count(db, records), 'items': items, 'next_cursor': cursor}
