"""Read-only refinement queue; edits/analysis remain explicit RI operations."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, case
from sqlalchemy.orm import Session
from app.api import ensure_user, require_ri_project, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import Requirement, Project, RISession, now_utc
from app.schemas import Principal
from app.ri_refinement import refinement_conditions, refinement_gaps

router=APIRouter(prefix='/api')


def review(db,workspace_id,project_id,gaps_only,after):
    narrative,analysis,criteria,conflict,queued=refinement_conditions()
    session=select(RISession.id).where(RISession.requirement_id==Requirement.id,RISession.project_id==Requirement.project_id,RISession.workspace_id==workspace_id).correlate(Requirement).scalar_subquery()
    scope=Project.id==project_id if project_id else Project.workspace_id==workspace_id
    inventory=select(Requirement.id,Requirement.title,Requirement.status,Requirement.updated_at,Requirement.project_id,Project.name.label('project_name'),session.label('session_id'),narrative.label('has_narrative'),analysis.label('has_analysis'),criteria.label('has_criteria'),conflict.label('has_conflict'),queued.label('queued')).join(Project,Project.id==Requirement.project_id).where(scope,Requirement.workspace_id==workspace_id).subquery()
    count=lambda condition:func.coalesce(func.sum(case((condition,1),else_=0)),0)
    summary=dict(db.execute(select(func.count(inventory.c.id).label('requirements'),count(inventory.c.queued).label('queued'),count(~inventory.c.has_narrative).label('missing_narrative'),count(~inventory.c.has_criteria).label('missing_criteria'),count(~inventory.c.has_analysis).label('missing_analysis'),count(inventory.c.has_conflict).label('with_open_conflicts'))).mappings().one())
    query=select(inventory)
    if gaps_only:query=query.where(inventory.c.queued)
    if after:query=query.where(inventory.c.id>after)
    rows=db.execute(query.order_by(inventory.c.id).limit(51)).mappings().all()
    items=[{key:row[key] for key in ['id','title','status','project_id','project_name','session_id']}|{'updated_at':row['updated_at'].isoformat(),'gaps':refinement_gaps(row['has_narrative'],row['has_analysis'],row['has_criteria'],row['has_conflict'])} for row in rows[:50]]
    return {'project_id':project_id,'workspace_id':workspace_id,'source':'persisted_ri_enhancement_queue_v1','calculated_at':now_utc().isoformat(),'read_only':True,'gaps_only':gaps_only,'summary':summary,'requirements':items,'next_cursor':rows[49]['id'] if len(rows)>50 else None}


@router.get('/projects/{project_id}/refinement-review')
def project_review(project_id:str,gaps_only:bool=True,after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal);project=require_ri_project(db,user,project_id)
    return review(db,project.workspace_id,project_id,gaps_only,after)


@router.get('/workspaces/{workspace_id}/refinement-review')
def workspace_review(workspace_id:str,gaps_only:bool=True,after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal)
    if not user.is_active:raise HTTPException(403,'An active account is required.')
    require_workspace_access(db,user,workspace_id)
    return review(db,workspace_id,None,gaps_only,after)
