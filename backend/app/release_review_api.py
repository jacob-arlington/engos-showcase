"""Append-only retrospective notes tied to exact published release snapshots."""
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api import ensure_user, record_audit, require_workspace_access
from app.auth import current_principal
from app.authorization_policy import RELEASE_REVIEWERS
from app.database import get_db
from app.models import ReleaseReview, SourceRecord, IntegrationConnection, IntegrationResource, Project, now_utc
from app.release_governance_api import _project_member, _clean_text
from app.release_reviews import release_candidates, release_snapshot, fingerprint, utc
from app.schemas import Principal

router=APIRouter(prefix='/api')

class ReviewInput(BaseModel):
    source_record_id: str=Field(min_length=1,max_length=36)
    source_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    request_id: UUID
    window_start: datetime
    window_end: datetime
    outcome: Literal['no_follow_up','follow_up']
    summary: str=Field(min_length=1,max_length=4000)
    follow_up: str=Field(default='',max_length=4000)


def inventory(db,workspace_id,project_id,can_record,after):
    scope=ReleaseReview.project_id==project_id if project_id else ReleaseReview.workspace_id==workspace_id
    query=select(ReleaseReview,Project.name).join(Project,Project.id==ReleaseReview.project_id).where(scope,Project.workspace_id==workspace_id)
    total=db.scalar(select(func.count()).select_from(query.subquery()))
    if after:
        cursor=db.scalar(select(ReleaseReview).where(scope,ReleaseReview.id==after))
        if cursor is None:raise HTTPException(422,'Review cursor is unavailable in this scope.')
        query=query.where((ReleaseReview.created_at<cursor.created_at)|((ReleaseReview.created_at==cursor.created_at)&(ReleaseReview.id<cursor.id)))
    rows=db.execute(query.order_by(ReleaseReview.created_at.desc(),ReleaseReview.id.desc()).limit(51)).all()
    releases,reason=release_candidates(db,db.get(Project,project_id)) if project_id else ([], 'Select one project to record a review.')
    selected_sources={row.id:row for row in db.scalars(select(SourceRecord).join(IntegrationConnection,IntegrationConnection.id==SourceRecord.connection_id).join(IntegrationResource,IntegrationResource.id==SourceRecord.resource_id).where(
        SourceRecord.id.in_([row.source_record_id for row,_ in rows[:50]]),SourceRecord.workspace_id==workspace_id,
        IntegrationConnection.project_id==SourceRecord.project_id,IntegrationConnection.workspace_id==workspace_id,
        IntegrationConnection.status=='connected',IntegrationResource.connection_id==IntegrationConnection.id,IntegrationResource.selected.is_(True))).all()}
    reviews=[]
    for row,project_name in rows[:50]:
        current=release_snapshot(selected_sources[row.source_record_id]) if row.source_record_id in selected_sources else None
        reviews.append(dict(id=row.id,project_id=row.project_id,project_name=project_name,release=row.release_snapshot,
            source_current=bool(current and fingerprint(current)==row.source_fingerprint),
            window_start=utc(row.window_start).isoformat(),window_end=utc(row.window_end).isoformat(),outcome=row.outcome,
            summary=row.summary,follow_up=row.follow_up,created_by=row.created_by,created_at=utc(row.created_at).isoformat()))
    return dict(project_id=project_id,workspace_id=workspace_id,can_record=can_record,source='persisted_release_retrospectives',
        reviews=reviews,total=total,next_cursor=rows[49][0].id if len(rows)>50 else None,
        releases=releases[:100],release_total=len(releases),releases_truncated=len(releases)>100,source_reason=reason,
        calculated_at=now_utc().isoformat())


@router.get('/projects/{project_id}/release-reviews')
def project_reviews(project_id:str,after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    _,project,membership=_project_member(db,principal,project_id)
    return inventory(db,project.workspace_id,project.id,membership.role.strip().casefold() in RELEASE_REVIEWERS,after)


@router.get('/workspaces/{workspace_id}/release-reviews')
def workspace_reviews(workspace_id:str,after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal);require_workspace_access(db,user,workspace_id)
    if not user.is_active:raise HTTPException(403,'An active workspace account is required.')
    return inventory(db,workspace_id,None,False,after)


@router.post('/projects/{project_id}/release-reviews',status_code=201)
def record_review(project_id:str,payload:ReviewInput,principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user,project,membership=_project_member(db,principal,project_id)
    if membership.role.strip().casefold() not in RELEASE_REVIEWERS:raise HTTPException(403,'A BA / PO, Release Manager, Eng Manager or Admin workspace role is required.')
    # Serialize with connector finalization/disconnect before accepting this snapshot.
    connection=db.scalar(select(IntegrationConnection).join(SourceRecord,SourceRecord.connection_id==IntegrationConnection.id).where(
        SourceRecord.id==payload.source_record_id,SourceRecord.project_id==project.id,SourceRecord.workspace_id==project.workspace_id,
        IntegrationConnection.project_id==project.id,IntegrationConnection.workspace_id==project.workspace_id).with_for_update(of=IntegrationConnection))
    if connection is None:raise HTTPException(409,'The selected published release is unavailable. Refresh the release inventory.')
    releases,reason=release_candidates(db,project)
    candidate=next((row for row in releases if row['id']==payload.source_record_id),None)
    if candidate is None or candidate['fingerprint']!=payload.source_fingerprint:raise HTTPException(409,reason or 'The release snapshot changed. Refresh and review it again.')
    for value in [payload.window_start,payload.window_end]:
        if value.tzinfo is None or value.utcoffset() is None:raise HTTPException(422,'Observation dates require a timezone.')
    start,end=utc(payload.window_start),utc(payload.window_end)
    published=datetime.fromisoformat(candidate['published_at'])
    if not published<=start<end<=now_utc() or end-start>timedelta(days=90):raise HTTPException(422,'Use a completed observation window after publication, lasting at most 90 days.')
    if any(ord(char)<32 and char not in '\n\t' or ord(char)==127 for char in payload.summary+payload.follow_up):
        raise HTTPException(422,'Review notes contain unsupported control characters.')
    summary=_clean_text(payload.summary,'Review summary',4000,required=True)
    follow_up=_clean_text(payload.follow_up,'Follow-up notes',4000,required=payload.outcome=='follow_up')
    snapshot={key:value for key,value in candidate.items() if key not in {'id','fingerprint'}}
    row=ReleaseReview(workspace_id=project.workspace_id,project_id=project.id,created_by=user.id,request_id=str(payload.request_id),
        source_record_id=payload.source_record_id,source_fingerprint=payload.source_fingerprint,release_snapshot=snapshot,
        window_start=start,window_end=end,outcome=payload.outcome,summary=summary,follow_up=follow_up)
    db.add(row)
    try:
        db.flush();record_audit(db,user,'release.review_recorded','release_review',row.id,{'outcome':row.outcome,'source_fingerprint':row.source_fingerprint});db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'This review request was already recorded. Refresh saved reviews before submitting again.') from None
    return {'id':row.id,'project_id':project.id,'workspace_id':project.workspace_id}
