from fastapi import APIRouter, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import ensure_user, require_ri_project
from app.auth import current_principal
from app.database import get_db
from app.models import AuditEvent, MeetingTranscript, MeetingSignalLink, Requirement, now_utc
from app.schemas import Principal
from app.agent_task_tracking import queue_agent_task, transition_agent_task
from app.meeting_transcripts import clean_transcript, expire_attempt, model_route

class MeetingRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def safe_validation(request):
            try:
                return await handler(request)
            except RequestValidationError:
                # Default validation errors echo source text and fail to encode lone surrogates.
                return JSONResponse(status_code=422, content={"detail": "Invalid transcript request. Check file type, text length and required fields."})
        return safe_validation


router = APIRouter(prefix="/api/projects/{project_id}/meeting-transcripts", route_class=MeetingRoute)


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=20, max_length=24002)


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: bool = Field(strict=True)
    route_fingerprint: str = Field(min_length=64, max_length=64)


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_id: str = Field(min_length=1, max_length=36)


def access(db, principal, project_id):
    user = ensure_user(db, principal)
    project = require_ri_project(db, user, project_id)
    return user, project


def get_transcript(db, project_id, transcript_id):
    row = db.get(MeetingTranscript, transcript_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(404, "Transcript not found")
    return row


def view(row, detail=False):
    result = {"id": row.id, "project_id": row.project_id, "workspace_id": row.workspace_id, "filename": row.filename,
        "status": row.status, "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat(),
        "characters": len(row.transcript), "signal_count": len(row.signals), "error": row.error}
    if detail:
        result["signals"] = row.signals
    return result


def audit(db, user, row, action):
    db.add(AuditEvent(actor_user_id=user.id, actor_name=user.display_name, action=action,
        entity_type="meeting_transcript", entity_id=row.id, details={"project_id": row.project_id}))


@router.get("")
def listing(project_id: str, before: str | None = None, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    _, project = access(db, principal, project_id)
    query = select(MeetingTranscript).where(MeetingTranscript.project_id == project_id)
    # Immutable upload time plus UUID gives stable newest-first keyset pages.
    if before:
        anchor = get_transcript(db, project_id, before)
        query = query.where(or_(MeetingTranscript.created_at < anchor.created_at,
            and_(MeetingTranscript.created_at == anchor.created_at, MeetingTranscript.id < anchor.id)))
    rows = db.scalars(query.order_by(MeetingTranscript.created_at.desc(), MeetingTranscript.id.desc()).limit(21)).all()
    for row in rows[:20]:
        expire_attempt(db, row)
    db.commit()
    route, _ = model_route()
    return {"project_id": project_id, "workspace_id": project.workspace_id, "transcripts": [view(row) for row in rows[:20]],
        "next_cursor": rows[19].id if len(rows) > 20 else None, "model_route": route}


@router.post("", status_code=201)
def upload(project_id: str, body: Upload, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, project = access(db, principal, project_id)
    try:
        filename, content, digest = clean_transcript(body.filename, body.content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    row = db.scalar(select(MeetingTranscript).where(MeetingTranscript.project_id == project_id, MeetingTranscript.sha256 == digest))
    if row:
        return view(row)
    row = MeetingTranscript(workspace_id=project.workspace_id, project_id=project_id, uploaded_by=user.id,
        filename=filename, transcript=content, sha256=digest)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        row = db.scalar(select(MeetingTranscript).where(MeetingTranscript.project_id == project_id, MeetingTranscript.sha256 == digest))
        if not row:
            raise HTTPException(409, "Upload conflict. Refresh and retry.") from None
        return view(row)
    audit(db, user, row, "meeting.uploaded")
    db.commit()
    return view(row)


@router.get("/{transcript_id}")
def detail(project_id: str, transcript_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    access(db, principal, project_id)
    row = get_transcript(db, project_id, transcript_id)
    expire_attempt(db, row)
    db.commit()
    result = view(row, True)
    result["links"] = [{"id": link.id, "signal_id": link.signal_id, "requirement_id": link.requirement_id, "title": title}
        for link, title in db.execute(select(MeetingSignalLink, Requirement.title).join(Requirement, Requirement.id == MeetingSignalLink.requirement_id)
            .where(MeetingSignalLink.transcript_id == row.id, Requirement.project_id == project_id)).all()]
    return result


@router.post("/{transcript_id}/process", status_code=202)
def process(project_id: str, transcript_id: str, body: Consent, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, _ = access(db, principal, project_id)
    row = get_transcript(db, project_id, transcript_id)
    expire_attempt(db, row)
    route, _ = model_route()
    if not body.consent or body.route_fingerprint != route["fingerprint"]:
        raise HTTPException(409, "Review the current model route and explicitly consent before processing.")
    if not route["ready"]:
        raise HTTPException(503, "Model route is not configured. Upload is saved; extraction is unavailable.")
    task = queue_agent_task(db, workspace_id=row.workspace_id, project_id=project_id, requested_by_user_id=user.id,
        task_type="meeting_extraction", source_id=row.id)
    changed = db.execute(update(MeetingTranscript).where(MeetingTranscript.id == row.id,
        MeetingTranscript.status.in_(["uploaded", "failed"]))
        .values(status="queued", attempt_id=task.id, requested_by=user.id, route_fingerprint=route["fingerprint"], error=None, updated_at=now_utc()))
    if not changed.rowcount:
        db.rollback()
        raise HTTPException(409, "Transcript is already queued, running or completed. Refresh its saved status.")
    audit(db, user, row, "meeting.extraction_requested")
    db.commit()
    from app.worker import extract_meeting
    try:
        extract_meeting.apply_async(args=[row.id, task.id], retry=False)
    except Exception:
        failed = db.execute(update(MeetingTranscript).where(MeetingTranscript.id == row.id, MeetingTranscript.attempt_id == task.id,
            MeetingTranscript.status == "queued").values(status="failed", error="Could not queue extraction. Please retry.", updated_at=now_utc()))
        if failed.rowcount:
            transition_agent_task(db, task.id, "failed")
        db.commit()
        raise HTTPException(503, "Could not queue extraction. Transcript remains saved.") from None
    db.refresh(row)
    return view(row)


@router.post("/{transcript_id}/signals/{signal_id}/links", status_code=201)
def link_signal(project_id: str, transcript_id: str, signal_id: str, body: Link, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, _ = access(db, principal, project_id)
    row = get_transcript(db, project_id, transcript_id)
    requirement = db.get(Requirement, body.requirement_id)
    if row.status != "completed" or not any(s["id"] == signal_id for s in row.signals) or not requirement or requirement.project_id != project_id:
        raise HTTPException(404, "Saved signal or same-project requirement not found")
    existing = db.scalar(select(MeetingSignalLink).where(MeetingSignalLink.transcript_id == row.id,
        MeetingSignalLink.signal_id == signal_id, MeetingSignalLink.requirement_id == requirement.id))
    if not existing:
        db.add(MeetingSignalLink(transcript_id=row.id, signal_id=signal_id, requirement_id=requirement.id, created_by=user.id))
        audit(db, user, row, "meeting.signal_linked")
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.scalar(select(MeetingSignalLink).where(MeetingSignalLink.transcript_id == row.id,
                MeetingSignalLink.signal_id == signal_id, MeetingSignalLink.requirement_id == requirement.id))
            if not existing:
                raise HTTPException(409, "Link changed. Refresh and retry.") from None
    return {"linked": True, "requirement_id": requirement.id, "signal_id": signal_id}


@router.delete("/{transcript_id}/links/{link_id}")
def unlink_signal(project_id: str, transcript_id: str, link_id: str, principal: Principal = Depends(current_principal), db: Session = Depends(get_db)):
    user, _ = access(db, principal, project_id)
    row = get_transcript(db, project_id, transcript_id)
    link = db.get(MeetingSignalLink, link_id)
    if not link or link.transcript_id != row.id:
        raise HTTPException(404, "Link not found")
    db.delete(link)
    audit(db, user, row, "meeting.signal_unlinked")
    db.commit()
    return {"unlinked": True}
