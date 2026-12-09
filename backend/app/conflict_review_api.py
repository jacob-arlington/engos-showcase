"""Read-only, scoped inventory of saved RI conflicts and current resolutions."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.api import ensure_user, require_ri_project, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import Conflict, Project, Requirement, RISession, now_utc
from app.analysis_provenance import conflict_analysis_input_status
from app.schemas import Principal

router=APIRouter(prefix='/api')


def review(db, workspace_id, project_id, status, after):
    scope=(Project.id==project_id) if project_id else (Project.workspace_id==workspace_id)
    requirements=select(Requirement.id).join(Project,Project.id==Requirement.project_id).where(scope,Requirement.workspace_id==workspace_id)
    counts=dict(db.execute(select(Conflict.status,func.count(Conflict.id)).where(Conflict.requirement_id.in_(requirements)).group_by(Conflict.status)).all())
    total=sum(counts.values());summary={'total':total,'open':counts.get('open',0),'resolved':counts.get('resolved',0),'other':total-counts.get('open',0)-counts.get('resolved',0)}
    session_id=select(RISession.id).where(RISession.requirement_id==Requirement.id,RISession.project_id==Requirement.project_id,RISession.workspace_id==workspace_id).correlate(Requirement).scalar_subquery()
    query=select(Conflict,Requirement.title,Requirement.project_id,Project.name,session_id).join(Requirement,Requirement.id==Conflict.requirement_id).join(Project,Project.id==Requirement.project_id).where(scope,Requirement.workspace_id==workspace_id)
    if status!='all':query=query.where(Conflict.status==status)
    if after:query=query.where(Conflict.id>after)
    rows=db.execute(query.order_by(Conflict.id).limit(51)).all()
    current={}
    related_ids={row[0].related_requirement_id for row in rows[:50] if row[0].related_requirement_id}
    allowed_related=set(db.scalars(requirements.where(Requirement.id.in_(related_ids)))) if related_ids else set()
    items=[]
    for conflict,title,project,name,session in rows[:50]:
        items.append({'id':conflict.id,'requirement_id':conflict.requirement_id,'requirement_title':title,'project_id':project,'project_name':name,'session_id':session,
            'related_requirement_id':conflict.related_requirement_id if conflict.related_requirement_id in allowed_related else None,
            'summary':conflict.summary,'severity':conflict.severity,'status':conflict.status,'recommendation':conflict.recommendation,
            'analysis_input_status':conflict_analysis_input_status(db,conflict,current),
            'resolution':conflict.resolution,'created_at':conflict.created_at.isoformat(),'resolved_at':conflict.resolved_at.isoformat() if conflict.resolved_at else None})
    return {'project_id':project_id,'workspace_id':workspace_id,'source':'persisted_ri_conflicts','calculated_at':now_utc().isoformat(),'read_only':True,
        'summary':summary,'status':status,'conflicts':items,'next_cursor':rows[49][0].id if len(rows)>50 else None}


@router.get('/projects/{project_id}/conflict-review')
def project_review(project_id:str,status:Literal['open','resolved','all']='open',after:str|None=Query(default=None,max_length=36),
    principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal);project=require_ri_project(db,user,project_id)
    return review(db,project.workspace_id,project_id,status,after)


@router.get('/workspaces/{workspace_id}/conflict-review')
def workspace_review(workspace_id:str,status:Literal['open','resolved','all']='open',after:str|None=Query(default=None,max_length=36),
    principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal)
    if not user.is_active:raise HTTPException(403,'An active account is required.')
    require_workspace_access(db,user,workspace_id)
    return review(db,workspace_id,None,status,after)
