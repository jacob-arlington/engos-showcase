"""Private immutable observations, with whole-report scheduled generation."""
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, or_, select
from app.api import record_audit
from app.authorization_policy import EVIDENCE_REPORT_MANAGERS
from app.models import AuditEvent, EvidenceReport, EvidenceReportSchedule, Project, User, Workspace, WorkspaceMembership
from app.project_card_metrics import live_card_metrics

REPORT_VERSION = 'evidence-summary-v1'
REPORT_CARDS = (
    'Team Velocity', 'Flow Efficiency', 'Quality Trends', 'Test Coverage',
    'Security Findings', 'Dependency Health', 'Team Collaboration',
    'Deployment Success', 'Release Frequency', 'SBOM Management',
    'Artifact Cryptography', 'Integration Health',
)
CADENCES = {'daily': 86400, 'weekly': 604800}


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def text(value, limit=2000):
    if value is None:
        return ''
    if not isinstance(value, (str, int, float, bool)):
        return 'N/A - unsupported source value'
    if isinstance(value, float) and not math.isfinite(value):
        return 'N/A - non-finite source value'
    clean = ''.join(char if ord(char) >= 32 and ord(char) != 127 else ' ' for char in str(value))
    return clean if len(clean) <= limit else clean[:limit] + ' [source text truncated]'


def capture_report(db, user, workspace, project, title, note, *, request_id=None, schedule=None, scheduled_for=None):
    started = datetime.now(timezone.utc)
    cards = live_card_metrics(db, project, list(REPORT_CARDS), workspace=workspace if project is None else None,
                             principal_email=user.email, principal_user_id=user.id)
    if len(cards) != len(REPORT_CARDS) or [card.get('title') for card in cards] != list(REPORT_CARDS):
        raise ValueError('report_source_inventory_invalid')
    sections = []
    for card in cards:
        metric = card.get('metric') if isinstance(card.get('metric'), dict) else {}
        provenance = card.get('provenance') if isinstance(card.get('provenance'), dict) else {}
        value = text(metric.get('value') if metric.get('value') is not None else 'N/A', 512) or 'N/A'
        expected_scope = {'workspace_id': workspace.id, 'project_id': project.id if project else None}
        if any(provenance.get(key) is not None and provenance[key] != expected for key, expected in expected_scope.items()):
            raise ValueError('report_source_scope_mismatch')
        details = card.get('details') if isinstance(card.get('details'), list) else []
        sections.append({
            'title': card['title'], 'value': value, 'label': text(metric.get('label'), 180),
            'available': not value.startswith('N/A'), 'description': text(card.get('description')),
            'reason': text(provenance.get('reason')), 'metric_id': text(card.get('id'), 100),
            'details': [{'label': text(item.get('label'), 180), 'value': text(item.get('value'))}
                        for item in details[:20] if isinstance(item, dict)],
            'additional_details': max(0, len(details) - 20),
            'provenance': {key: text(provenance.get(key)) for key in
                ['source', 'formula', 'calculated_at', 'record_count', 'project_id', 'workspace_id'] if key in provenance},
        })
    captured = datetime.now(timezone.utc)
    snapshot = {'version': REPORT_VERSION, 'workspace_id': workspace.id, 'project_id': project.id if project else None,
        'scope_name': project.name if project else workspace.name + ' - All Projects',
        'project_slug': project.slug if project else None, 'workspace_name': workspace.name,
        'started_at': started.isoformat(), 'captured_at': captured.isoformat(), 'created_by_name': text(user.display_name, 180),
        'title': title, 'note': note, 'measured_sections': sum(item['available'] for item in sections),
        'total_sections': len(sections), 'sections': sections,
        'measurement_limit': 'Saved observations collected during the capture interval. Each metric retains its own source window and definition. Missing data remains unavailable. This is not a forecast, composite quality score, release approval or certification.'}
    encoded = json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    row = EvidenceReport(workspace_id=workspace.id, project_id=project.id if project else None,
        request_id=request_id, created_by=user.id, schedule_id=schedule.id if schedule else None,
        scheduled_for=scheduled_for, title=title, snapshot=snapshot,
        fingerprint=hashlib.sha256(encoded.encode()).hexdigest(), created_at=captured)
    db.add(row); db.flush()
    record_audit(db, user, 'evidence_report.created', 'evidence_report', row.id,
        {'workspace_id': workspace.id, 'project_id': row.project_id, 'version': REPORT_VERSION,
         'fingerprint': row.fingerprint, 'schedule_id': row.schedule_id})
    return row


def schedule_owner_authorized(db, schedule):
    user = db.get(User, schedule.created_by) if schedule.created_by else None
    membership = db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.workspace_id == schedule.workspace_id,
        WorkspaceMembership.user_id == schedule.created_by)) if user else None
    return bool(user and user.is_active and membership and str(membership.role).strip().casefold() in EVIDENCE_REPORT_MANAGERS)


def process_due_reports(db, now=None):
    now = utc(now or datetime.now(timezone.utc))
    schedules = db.scalars(select(EvidenceReportSchedule).where(
        EvidenceReportSchedule.status == 'active', EvidenceReportSchedule.next_run_at <= now,
        or_(EvidenceReportSchedule.retry_after.is_(None), EvidenceReportSchedule.retry_after <= now))
        .order_by(EvidenceReportSchedule.next_run_at, EvidenceReportSchedule.id)
        .with_for_update(skip_locked=True).limit(5)).all()
    generated = paused = failed = 0
    for schedule in schedules:
        user = db.get(User, schedule.created_by) if schedule.created_by else None
        workspace = db.get(Workspace, schedule.workspace_id)
        project = db.get(Project, schedule.project_id) if schedule.project_id else None
        if (not schedule_owner_authorized(db, schedule)
                or workspace is None or schedule.project_id and (project is None or project.workspace_id != workspace.id)):
            schedule.status = 'paused'; schedule.last_error = 'owner_not_authorized'; schedule.version += 1
            db.add(AuditEvent(actor_name='EngOS scheduler',action='evidence_report.schedule_paused',
                entity_type='report_schedule',entity_id=schedule.id,
                details={'reason':'owner_not_authorized','version':schedule.version}))
            paused += 1
            continue
        due = utc(schedule.next_run_at)
        try:
            with db.begin_nested():
                existing = db.scalar(select(EvidenceReport.id).where(EvidenceReport.schedule_id == schedule.id,
                    EvidenceReport.scheduled_for == due))
                if existing is None:
                    capture_report(db, user, workspace, project, schedule.title, schedule.note,
                        schedule=schedule, scheduled_for=due)
                interval = CADENCES[schedule.cadence]
                skipped = int((now - due).total_seconds() // interval)
                schedule.next_run_at = due + timedelta(seconds=(skipped + 1) * interval)
                schedule.last_run_at = now; schedule.last_error = None; schedule.retry_after = None
                db.flush()
            generated += 1
        except Exception:
            # Keep the due slot pending; never retain a partially generated report.
            schedule.last_error = 'generation_failed'; schedule.retry_after = now + timedelta(minutes=15)
            failed += 1
    return {'generated': generated, 'paused': paused, 'failed': failed}


def report_card(db, title, *, project_id=None, workspace_id=None):
    project = db.get(Project, project_id) if db is not None and project_id else None
    workspace_id = project.workspace_id if project else workspace_id
    if db is None or not workspace_id:
        return {'id':'executive_summary','title':title,'metric':{'value':'N/A','label':'saved evidence summaries'},
                'description':'A saved report scope and database are required.','details':[],
                'provenance':{'source':'private_saved_evidence_reports'}}
    query = select(EvidenceReport).where(EvidenceReport.workspace_id == workspace_id)
    if project_id:
        query = query.where(EvidenceReport.project_id == project_id)
    else:
        query = query.where(or_(EvidenceReport.project_id.is_(None),EvidenceReport.project_id.in_(
            select(Project.id).where(Project.workspace_id == workspace_id))))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    latest = db.scalar(query.order_by(EvidenceReport.created_at.desc(),EvidenceReport.id.desc()).limit(1))
    details = [{'label':'Report access','value':'Private; current workspace membership required'},
               {'label':'Snapshot meaning','value':'Saved observations, not a forecast, approval or quality score'}]
    if latest:
        details.extend([{'label':'Latest report','value':latest.title},
            {'label':'Captured','value':utc(latest.created_at).isoformat()},
            {'label':'Measured sections','value':f"{latest.snapshot['measured_sections']} / {latest.snapshot['total_sections']}"},
            {'label':'Scope','value':latest.snapshot['scope_name']},
            {'label':'Snapshot fingerprint','value':latest.fingerprint}])
    return {'id':'executive_summary','title':title,'metric':{'value':str(total),'label':'saved evidence summaries'},
        'description':'Private saved evidence summaries. Each report preserves capture times, source definitions and unavailable values; saved snapshots may differ from current data.',
        'status_line':'Saved reports in this scope','source':'project_live_data','details':details,
        'provenance':{'source':'private_saved_evidence_reports','formula':'count immutable saved evidence summaries in the authorized scope; not a business performance or readiness measure',
            'record_count':total,'workspace_id':workspace_id,'project_id':project_id}}
