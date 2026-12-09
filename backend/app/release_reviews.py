"""Safe published-release snapshots and manual retrospective counts."""
from datetime import timedelta, timezone
from hashlib import sha256
import json
from sqlalchemy import select, func
from app.models import Project, ReleaseReview, now_utc


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def release_snapshot(row):
    from app.project_card_metrics import _explicit_source_datetime
    payload=row.payload if isinstance(row.payload,dict) else {}
    provider=payload.get('source')
    if provider=='github' and payload.get('draft') is False:
        published=_explicit_source_datetime(payload.get('published_at'))
    elif provider=='jira' and payload.get('released') is True:
        published=_explicit_source_datetime(payload.get('release_date'))
    else:return None
    title=payload.get('tag_name') or row.title
    if published is None or published>now_utc() or not isinstance(title,str) or not title.strip() or len(title)>180:
        return None
    if any(ord(char)<32 or ord(char)==127 for char in title):return None
    return dict(source_record_id=row.id,resource_id=row.resource_id,provider=provider,title=title.strip(),published_at=published.isoformat())


def fingerprint(snapshot):
    return sha256(json.dumps(snapshot,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def release_candidates(db,project):
    from app.project_card_metrics import _live_source_rows, _current_release_frequency_inventory
    rows,reason,_=_current_release_frequency_inventory(db,project,_live_source_rows(db,project.id))
    if reason:return [],reason
    candidates=[]
    for row in rows:
        snapshot=release_snapshot(row)
        if snapshot:
            candidates.append(dict(id=row.id,fingerprint=fingerprint(snapshot),**snapshot))
    candidates.sort(key=lambda row:(row['published_at'],row['id']),reverse=True)
    return candidates,None


def retrospective_card(db,title,*,project_id=None,workspace_id=None):
    if db is None:
        from app.project_card_metrics import _na
        return _na(title,'Saved retrospective records require a database-backed scope.','release_reviews','count saved manual retrospective records in the rolling 30-day UTC window','persisted_release_retrospectives','manual reviews recorded in last 30 days')
    scope=ReleaseReview.workspace_id==workspace_id if workspace_id else ReleaseReview.project_id==project_id
    start=now_utc()-timedelta(days=30)
    counts=dict(db.execute(select(ReleaseReview.outcome,func.count()).join(Project,Project.id==ReleaseReview.project_id).where(scope,Project.workspace_id==ReleaseReview.workspace_id,ReleaseReview.created_at>=start).group_by(ReleaseReview.outcome)).all())
    total=sum(counts.values())
    return dict(id='release_reviews',title=title,metric={'value':str(total),'label':'manual reviews recorded in last 30 days'},
        description='Counts saved manual post-release observations, not release approvals, deployment success, issue-free releases or automatically measured quality. Multiple reviews may refer to one release; follow-up notes are not tracked tasks.',
        status_line='Saved retrospective outcomes; source snapshots may be historical.',source='project_live_data',
        details=[{'label':'Follow-up recorded','value':str(counts.get('follow_up',0))},{'label':'No follow-up recorded','value':str(counts.get('no_follow_up',0))},{'label':'Counting window','value':f"{start.isoformat()} to {now_utc().isoformat()}"}],
        provenance={'source':'persisted_release_retrospectives','formula':'count user-authored review records created in the rolling 30-day UTC window; no release denominator or quality percentage is inferred','project_id':None if workspace_id else project_id,'workspace_id':workspace_id,'mapping_status':'mapped','record_count':total,'calculated_at':now_utc().isoformat()})
