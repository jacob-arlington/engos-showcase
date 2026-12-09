"""Saved board connections/import runs, never an outbound publishing queue."""
from typing import Literal
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.api import ensure_user, require_ri_project, require_workspace_access
from app.auth import current_principal
from app.database import get_db
from app.models import Project, IntegrationConnection as Connection, IntegrationSyncRun as Run, IntegrationResource as Resource, now_utc
from app.schemas import Principal

router=APIRouter(prefix='/api')


def review(db,workspace_id,project_id,section,after):
    scope=Project.id==project_id if project_id else Project.workspace_id==workspace_id
    connections=select(Connection.id).join(Project,Project.id==Connection.project_id).where(scope,Connection.workspace_id==workspace_id,Connection.provider.in_(['jira','azure_devops','gitlab_ci']),Connection.status!='disconnected')
    if section=='connections':
        selected=select(func.count(Resource.id)).where(Resource.connection_id==Connection.id,Resource.selected.is_(True)).correlate(Connection).scalar_subquery()
        query=select(Connection,Project.name,selected.label('selected')).join(Project,Project.id==Connection.project_id).where(Connection.id.in_(connections))
        total=db.scalar(select(func.count()).select_from(query.subquery()))
        if after:query=query.where(Connection.id>after)
        rows=db.execute(query.order_by(Connection.id).limit(51)).all()
        items=[{'id':row.id,'project_id':row.project_id,'project_name':name,'provider':row.provider,'account_name':row.external_account_name,'status':row.status,'selected_resources':count,'last_verified_at':row.last_verified_at.isoformat() if row.last_verified_at else None,'last_sync_at':row.last_sync_at.isoformat() if row.last_sync_at else None,'has_error':bool(row.last_error_code)} for row,name,count in rows[:50]]
    else:
        query=select(Run,Connection.provider,Connection.project_id,Project.name).join(Connection,Connection.id==Run.connection_id).join(Project,Project.id==Connection.project_id).where(Connection.id.in_(connections))
        total=db.scalar(select(func.count()).select_from(query.subquery()))
        epoch=datetime(1970,1,1,tzinfo=timezone.utc)
        saved_time=func.coalesce(Run.started_at,epoch)
        if after:
            cursor=db.execute(query.where(Run.id==after)).first()
            if cursor is None:raise HTTPException(422,'The import-history cursor is unavailable in this scope.')
            cursor_time=cursor[0].started_at or epoch
            query=query.where((saved_time<cursor_time)|((saved_time==cursor_time)&(Run.id<after)))
        rows=db.execute(query.order_by(saved_time.desc(),Run.id.desc()).limit(51)).all()
        items=[{'id':row.id,'project_id':pid,'project_name':name,'provider':provider,'status':row.status,'records_seen':row.records_seen,'records_saved':row.records_saved,'has_error':bool(row.error_code),'started_at':row.started_at.isoformat() if row.started_at else None,'completed_at':row.completed_at.isoformat() if row.completed_at else None} for row,provider,pid,name in rows[:50]]
    return {'project_id':project_id,'workspace_id':workspace_id,'section':section,'read_only':True,'outbound_enabled':False,'source':'persisted_board_imports','calculated_at':now_utc().isoformat(),'total':total,'items':items,'next_cursor':items[-1]['id'] if len(rows)>50 else None}


@router.get('/projects/{project_id}/board-review')
def project_review(project_id:str,section:Literal['connections','history']='connections',after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal);project=require_ri_project(db,user,project_id)
    return review(db,project.workspace_id,project_id,section,after)


@router.get('/workspaces/{workspace_id}/board-review')
def workspace_review(workspace_id:str,section:Literal['connections','history']='connections',after:str|None=Query(default=None,max_length=36),principal:Principal=Depends(current_principal),db:Session=Depends(get_db)):
    user=ensure_user(db,principal)
    if not user.is_active:raise HTTPException(403,'An active account is required.')
    require_workspace_access(db,user,workspace_id)
    return review(db,workspace_id,None,section,after)
