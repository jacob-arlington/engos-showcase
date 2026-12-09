"""Authenticated report generation, history, export and schedule management."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user, record_audit
from app.auth import current_principal
from app.authorization_policy import EVIDENCE_REPORT_MANAGERS
from app.database import get_db
from app.evidence_reports import capture_report, schedule_owner_authorized, utc
from app.models import EvidenceReport, EvidenceReportSchedule, Project, Workspace, WorkspaceMembership
from app.schemas import Principal

router = APIRouter(prefix='/api')
Kind = Literal['projects', 'workspaces']


class ReportInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1, max_length=180)
    note: str = Field(default='', max_length=2000)

    @field_validator('title', 'note')
    @classmethod
    def clean(cls, value):
        if any(ord(char) < 32 and char not in '\n\t' or ord(char) == 127 for char in value):
            raise ValueError('Control characters are not accepted.')
        return value.strip()

    @field_validator('title')
    @classmethod
    def nonblank(cls, value):
        if not value or '\n' in value or '\t' in value:
            raise ValueError('Use a nonempty, single-line title.')
        return value


class CreateReport(ReportInput):
    request_id: UUID


class ScheduleInput(ReportInput):
    cadence: Literal['daily', 'weekly']
    next_run_at: datetime

    @field_validator('next_run_at')
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError('Include a timezone for the first run.')
        return value.astimezone(timezone.utc)


class CreateSchedule(ScheduleInput):
    request_id: UUID


class EditSchedule(ScheduleInput):
    version: int = Field(ge=1, le=2147483646, strict=True)


class ScheduleStatus(BaseModel):
    model_config = ConfigDict(extra='forbid')
    version: int = Field(ge=1, le=2147483646, strict=True)
    status: Literal['active', 'paused']


def access(db, principal, kind, scope_id, manage=False):
    user = ensure_user(db, principal)
    project = db.get(Project, scope_id) if kind == 'projects' else None
    workspace = db.get(Workspace, project.workspace_id if project else scope_id) if kind == 'workspaces' or project else None
    membership = db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace.id,
        WorkspaceMembership.user_id == user.id)) if workspace else None
    if workspace is None or membership is None:
        raise HTTPException(404, 'Report scope not found.')
    if not user.is_active:
        raise HTTPException(403, 'An active workspace account is required.')
    can_manage = str(membership.role).strip().casefold() in EVIDENCE_REPORT_MANAGERS
    if manage and not can_manage:
        raise HTTPException(403, 'Your workspace role cannot generate or schedule reports.')
    return user, workspace, project, can_manage


def scoped(model, workspace, project):
    query = select(model).where(model.workspace_id == workspace.id)
    if project:
        return query.where(model.project_id == project.id)
    return query.where(or_(model.project_id.is_(None), model.project_id.in_(
        select(Project.id).where(Project.workspace_id == workspace.id))))


def report_view(row, detail=False):
    result = {'id': row.id, 'workspace_id': row.workspace_id, 'project_id': row.project_id, 'title': row.title,
        'created_at': utc(row.created_at).isoformat(), 'fingerprint': row.fingerprint,
        'scope_name': row.snapshot['scope_name'], 'measured_sections': row.snapshot['measured_sections'],
        'total_sections': row.snapshot['total_sections'], 'schedule_id': row.schedule_id,
        'scheduled_for': utc(row.scheduled_for).isoformat() if row.scheduled_for else None}
    if detail:
        result['snapshot'] = row.snapshot
    return result


def schedule_view(row, scope_name=''):
    return {'id': row.id, 'workspace_id': row.workspace_id, 'project_id': row.project_id,
        'title': row.title, 'note': row.note, 'scope_name': scope_name, 'cadence': row.cadence, 'status': row.status, 'version': row.version,
        'next_run_at': utc(row.next_run_at).isoformat(), 'last_run_at': utc(row.last_run_at).isoformat() if row.last_run_at else None,
        'retry_after': utc(row.retry_after).isoformat() if row.retry_after else None, 'last_error': row.last_error}


def save(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'This request already exists or its scope changed. Refresh before retrying.') from None


@router.get('/{kind}/{scope_id}/executive-reports')
def list_reports(kind: Kind, scope_id: str, before: UUID | None = None, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, workspace, project, can_manage = access(db, principal, kind, scope_id)
    query = scoped(EvidenceReport, workspace, project)
    if before:
        anchor = db.scalar(query.where(EvidenceReport.id == str(before)))
        if anchor is None:
            raise HTTPException(404, 'Report cursor not found.')
        query = query.where(or_(EvidenceReport.created_at < anchor.created_at,
            and_(EvidenceReport.created_at == anchor.created_at, EvidenceReport.id < anchor.id)))
    rows = db.scalars(query.order_by(EvidenceReport.created_at.desc(), EvidenceReport.id.desc()).limit(51)).all()
    total = db.scalar(select(func.count()).select_from(scoped(EvidenceReport, workspace, project).subquery()))
    return {'workspace_id': workspace.id, 'project_id': project.id if project else None, 'can_manage': can_manage,
        'reports': [report_view(row) for row in rows[:50]], 'total': total,
        'next_cursor': rows[49].id if len(rows) > 50 else None}


@router.post('/{kind}/{scope_id}/executive-reports', status_code=201)
def create_report(kind: Kind, scope_id: str, payload: CreateReport, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, workspace, project, _ = access(db, principal, kind, scope_id, True)
    if db.scalar(select(EvidenceReport.id).where(EvidenceReport.workspace_id == workspace.id, EvidenceReport.request_id == str(payload.request_id))):
        raise HTTPException(409, 'This report request already exists.')
    try:
        row = capture_report(db, user, workspace, project, payload.title, payload.note, request_id=str(payload.request_id))
        save(db)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'This report request already exists or scope changed.') from None
    except ValueError:
        db.rollback(); raise HTTPException(503, 'Current report evidence could not be verified. Refresh source data and try again.') from None
    return report_view(row, True)


def get_report(db, workspace, project, report_id):
    row = db.scalar(scoped(EvidenceReport, workspace, project).where(EvidenceReport.id == str(report_id)))
    if row is None:
        raise HTTPException(404, 'Saved report not found.')
    return row


@router.get('/{kind}/{scope_id}/executive-reports/{report_id}')
def read_report(kind: Kind, scope_id: str, report_id: UUID, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, workspace, project, _ = access(db, principal, kind, scope_id)
    return report_view(get_report(db, workspace, project, report_id), True)


@router.get('/{kind}/{scope_id}/executive-reports/{report_id}/pdf')
def export_pdf(kind: Kind, scope_id: str, report_id: UUID, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, workspace, project, _ = access(db, principal, kind, scope_id)
    row = get_report(db, workspace, project, report_id)
    from app.report_pdf import render_report_pdf
    try:
        content = render_report_pdf(row)
    except ValueError as exc:
        if str(exc) == 'report_pdf_page_limit':
            raise HTTPException(413, 'This saved snapshot is too large to export as PDF. Use its saved preview.') from None
        raise HTTPException(503, 'The saved PDF could not be rendered. The report preview remains available.') from None
    record_audit(db, user, 'evidence_report.pdf_exported', 'evidence_report', row.id, {'fingerprint': row.fingerprint})
    db.commit()
    return Response(content, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="engos-report-{row.id}.pdf"', 'Cache-Control': 'no-store, private'})


@router.get('/{kind}/{scope_id}/report-schedules')
def list_schedules(kind: Kind, scope_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, workspace, project, can_manage = access(db, principal, kind, scope_id)
    rows = db.scalars(scoped(EvidenceReportSchedule, workspace, project).order_by(EvidenceReportSchedule.created_at.desc()).limit(101)).all()
    names = dict(db.execute(select(Project.id, Project.name).where(Project.id.in_([row.project_id for row in rows if row.project_id]))).all())
    return {'workspace_id': workspace.id, 'project_id': project.id if project else None, 'can_manage': can_manage,
        'schedules': [schedule_view(row, names.get(row.project_id, workspace.name + ' - All Projects')) for row in rows[:100]], 'truncated': len(rows) > 100}


def future(value):
    now = datetime.now(timezone.utc)
    if value < now + timedelta(seconds=5) or value > now + timedelta(days=366):
        raise HTTPException(422, 'Choose a first run at least five seconds ahead and within one year.')


@router.post('/{kind}/{scope_id}/report-schedules', status_code=201)
def create_schedule(kind: Kind, scope_id: str, payload: CreateSchedule, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, workspace, project, _ = access(db, principal, kind, scope_id, True)
    future(payload.next_run_at)
    db.scalar(select(Workspace).where(Workspace.id == workspace.id).with_for_update())
    count = db.scalar(select(func.count()).select_from(EvidenceReportSchedule).where(EvidenceReportSchedule.workspace_id == workspace.id))
    if count >= 100:
        raise HTTPException(409, 'This workspace has 100 schedules. Reuse an existing schedule.')
    row = EvidenceReportSchedule(workspace_id=workspace.id, project_id=project.id if project else None,
        created_by=user.id, **payload.model_dump(exclude={'request_id'}), request_id=str(payload.request_id))
    try:
        db.add(row); db.flush()
        record_audit(db, user, 'evidence_report.schedule_created', 'report_schedule', row.id, {'workspace_id': workspace.id, 'project_id': row.project_id})
        save(db)
    except IntegrityError:
        db.rollback(); raise HTTPException(409, 'This schedule request already exists or scope changed.') from None
    return schedule_view(row)


@router.put('/{kind}/{scope_id}/report-schedules/{schedule_id}')
def edit_schedule(kind: Kind, scope_id: str, schedule_id: UUID, payload: EditSchedule, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, workspace, project, _ = access(db, principal, kind, scope_id, True)
    future(payload.next_run_at)
    row = db.scalar(scoped(EvidenceReportSchedule, workspace, project).where(EvidenceReportSchedule.id == str(schedule_id)).with_for_update())
    if row is None:
        raise HTTPException(404, 'Report schedule not found.')
    if row.version != payload.version:
        raise HTTPException(409, 'Schedule changed. Refresh before editing.')
    for key, value in payload.model_dump(exclude={'version'}).items():
        setattr(row, key, value)
    row.version += 1; row.retry_after = None; row.last_error = None
    record_audit(db, user, 'evidence_report.schedule_updated', 'report_schedule', row.id, {'version': row.version})
    db.commit(); return schedule_view(row)


@router.put('/{kind}/{scope_id}/report-schedules/{schedule_id}/status')
def change_schedule_status(kind: Kind, scope_id: str, schedule_id: UUID, payload: ScheduleStatus, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, workspace, project, _ = access(db, principal, kind, scope_id, True)
    row = db.scalar(scoped(EvidenceReportSchedule, workspace, project).where(EvidenceReportSchedule.id == str(schedule_id)).with_for_update())
    if row is None:
        raise HTTPException(404, 'Report schedule not found.')
    if row.version != payload.version:
        raise HTTPException(409, 'Schedule changed. Refresh before updating.')
    if payload.status == 'active' and not schedule_owner_authorized(db, row):
        raise HTTPException(409, 'The original schedule owner no longer has report permissions. Create a new schedule under an authorized owner.')
    row.status = payload.status; row.version += 1; row.retry_after = None; row.last_error = None
    if row.status == 'active' and utc(row.next_run_at) < datetime.now(timezone.utc):
        row.next_run_at = datetime.now(timezone.utc) + timedelta(minutes=1)
    record_audit(db, user, 'evidence_report.schedule_status', 'report_schedule', row.id, {'version': row.version, 'status': row.status})
    db.commit(); return schedule_view(row)
