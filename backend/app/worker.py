from datetime import datetime, timedelta, timezone
import os

from celery import Celery
from sqlalchemy import select

from app.database import SessionLocal
from app.agent_task_tracking import claim_queued_agent_task, transition_agent_task
from app.automation_artifacts import (
    AUTOMATION_ARTIFACT_GENERATION_VERSION,
    automation_artifact_fingerprint,
    clean_automation_generation_result,
    configured_test_framework,
)
from app.generated_case_review import generated_test_case_review_fingerprint, latest_generated_case_reviews
from app.models import (
    AcceptanceCriterion,
    AIRecommendation,
    AnalysisRun,
    AuditEvent,
    Conflict,
    DomainPattern,
    GeneratedBDDScenario,
    GeneratedAutomationArtifact,
    GeneratedTestCase,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    Requirement,
    RISession,
    SourceRecord,
    TraceabilityLink,
)
from app.llm_usage import record_llm_usage
from app.analysis_provenance import ANALYSIS_INPUT_VERSION, analysis_source_context, analysis_source_fingerprint, recommendation_source_fingerprint
from app.provider import ProviderError, ProviderUsage, complete_json_with_usage
from app.platform_credentials import resolve_platform_values
from app.settings import LLM_MODEL, REDIS_URL
from app.test_generation import RI_ARTIFACT_GENERATION_VERSION, TEST_GENERATION_VERSION, test_case_source_fingerprint


celery_app = Celery("engos", broker=REDIS_URL)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
)


celery_app.conf.beat_schedule = {
    "saved-evidence-reports": {"task": "engos.capture_due_reports", "schedule": 60.0},
    "integration-sync-recovery": {
        "task": "engos.expire_abandoned_integration_syncs", "schedule": 60.0,
    },
    "github-pending-sbom": {
        "task": "engos.poll_github_artifacts", "schedule": 30.0,
        "kwargs": {"pending_sbom_only": True},
    },
}


@celery_app.task(name="engos.capture_due_reports")
def capture_due_reports():
    from app.evidence_reports import process_due_reports
    with SessionLocal() as db:
        result = process_due_reports(db)
        db.commit()
        return result
if os.getenv("GITHUB_AUTO_SYNC", "false").lower() == "true":
    celery_app.conf.beat_schedule["github-artifacts"] = {
        "task": "engos.poll_github_artifacts", "schedule": 300.0,
    }
if os.getenv("PROMETHEUS_AUTO_SYNC", "false").lower() == "true":
    # Trend cards require hourly history no older than 3 hours, so refresh well inside that window.
    celery_app.conf.beat_schedule["prometheus-metrics"] = {
        "task": "engos.poll_github_artifacts", "schedule": 1800.0,
        "kwargs": {"provider": "prometheus"},
    }


@celery_app.task(name="engos.extract_meeting", soft_time_limit=150, time_limit=180)
def extract_meeting(transcript_id, attempt_id):
    from app.meeting_transcripts import extract_transcript
    extract_transcript(transcript_id, attempt_id, SessionLocal)


@celery_app.task(name="engos.expire_abandoned_integration_syncs")
def expire_abandoned_integration_syncs():
    """Release abandoned imports; late workers must discard their snapshots."""
    now = datetime.now(timezone.utc)
    # Bounded snapshots exceeding an hour fail closed; retained evidence is not deleted.
    cutoff = now - timedelta(hours=1)
    expired = 0
    with SessionLocal() as db:
        connection_ids = db.scalars(select(IntegrationSyncRun.connection_id).where(
            IntegrationSyncRun.status.in_(("queued", "running")), IntegrationSyncRun.started_at < cutoff,
        ).distinct().limit(100)).all()
        for connection_id in connection_ids:
            connection = db.scalar(select(IntegrationConnection).where(
                IntegrationConnection.id == connection_id,
            ).with_for_update(skip_locked=True))
            if connection is None:
                continue
            runs = db.scalars(select(IntegrationSyncRun).where(
                IntegrationSyncRun.connection_id == connection_id,
                IntegrationSyncRun.status.in_(("queued", "running")), IntegrationSyncRun.started_at < cutoff,
            ).with_for_update(skip_locked=True)).all()
            for run in runs:
                run.status = "failed"
                run.error_code = "sync_abandoned"
                run.completed_at = now
                db.add(AuditEvent(actor_name="Integration Recovery", action="integration.sync_abandoned",
                    entity_type="integration", entity_id=connection.id, details={"sync_run_id": run.id}))
                expired += 1
            if runs and connection.status == "connected":
                connection.last_error_code = "sync_abandoned"
        db.commit()
    return {"expired": expired}


@celery_app.task(name="engos.poll_github_artifacts")
def poll_github_artifacts(pending_sbom_only: bool = False, provider: str = "github"):
    """Queue selected GitHub (or Prometheus) sources without credentials in tasks or overlapping imports."""
    if provider not in {"github", "prometheus"}:
        return {"queued": 0}
    queued = []
    with SessionLocal() as db:
        connections = db.scalars(select(IntegrationConnection).where(
            IntegrationConnection.provider == provider, IntegrationConnection.status == "connected",
        ).with_for_update(skip_locked=True)).all()
        for connection in connections:
            if pending_sbom_only and provider == "github":
                graphs = db.scalars(select(SourceRecord).join(
                    IntegrationResource, SourceRecord.resource_id == IntegrationResource.id,
                ).where(
                    SourceRecord.connection_id == connection.id,
                    SourceRecord.object_type == "github_dependency_graph",
                    IntegrationResource.selected.is_(True),
                )).all()
                if not any(isinstance(row.payload, dict) and row.payload.get("status") == "pending"
                           and isinstance(row.payload.get("report_id"), str) for row in graphs):
                    continue
            if not db.scalar(select(IntegrationResource.id).where(
                IntegrationResource.connection_id == connection.id, IntegrationResource.selected.is_(True),
            ).limit(1)):
                continue
            if db.scalar(select(IntegrationSyncRun.id).where(
                IntegrationSyncRun.connection_id == connection.id, IntegrationSyncRun.status.in_(("queued", "running")),
            ).limit(1)):
                continue
            run = IntegrationSyncRun(connection_id=connection.id, status="queued")
            db.add(run)
            db.flush()
            db.add(AuditEvent(actor_name="GitHub Import Scheduler" if provider == "github" else "Prometheus Import Scheduler", action="integration.auto_sync_queued",
                              entity_type="integration", entity_id=connection.id, details={"sync_run_id": run.id}))
            queued.append(run.id)
        db.commit()
    for run_id in queued:
        try:
            sync_integration.delay(run_id)
        except Exception:
            with SessionLocal() as db:
                run = db.get(IntegrationSyncRun, run_id)
                run.status = "failed"
                run.error_code = "sync_queue_unavailable"
                run.completed_at = datetime.now(timezone.utc)
                db.commit()
    return {"queued": len(queued)}


def _normalize_generated_test_steps(raw_steps: object) -> list[str]:
    # Some providers return the whole procedure as a single string. Preserve it
    # as one step rather than inventing a split or silently dropping the case.
    if isinstance(raw_steps, str):
        raw_steps = [raw_steps]
    if not isinstance(raw_steps, list):
        return []
    return [step.strip()[:1000] for step in raw_steps[:8] if isinstance(step, str) and step.strip()]


@celery_app.task(name="engos.analyze_requirement")
def analyze_requirement(run_id: str) -> dict:
    db = SessionLocal()
    agent_task_id: str | None = None
    provider_usage: ProviderUsage | None = None
    usage_scope: tuple[str, str, str] | None = None
    try:
        agent_task_id = claim_queued_agent_task(db, task_type="ri_analysis", source_id=run_id)
        run = db.get(AnalysisRun, run_id)
        if run is None:
            transition_agent_task(db, agent_task_id, "failed")
            db.commit()
            return {"status": "missing"}
        session = db.get(RISession, run.session_id)
        requirement = db.get(Requirement, run.requirement_id)
        project = db.get(Project, session.project_id) if session else None
        if not session or not requirement or not project:
            run.status = "failed"
            run.error_message = "The requirement session could not be loaded."
            run.completed_at = datetime.now(timezone.utc)
            transition_agent_task(db, agent_task_id, "failed")
            db.commit()
            return {"status": run.status}

        run.status = "running"
        transition_agent_task(db, agent_task_id, "running")
        db.commit()
        usage_scope = (session.workspace_id, project.id, session.created_by)
        source_context = analysis_source_context(db, project, requirement)
        source_fingerprint = analysis_source_fingerprint(source_context)
        related_context = source_context['related']
        result, provider_usage = complete_json_with_usage([
            {
                "role": "system",
                "content": (
                    "You are a requirements analyst. Return one JSON object with keys acceptance_criteria, conflicts, test_cases, bdd_scenarios, and domain_patterns. "
                    "acceptance_criteria is an array of {text, priority}; write specific, testable Given/When/Then criteria. "
                    "conflicts is an array of {summary, severity, recommendation, related_requirement_id}; report only "
                    "material contradictions with the supplied existing requirements, and set related_requirement_id to "
                    "one of the supplied IDs or null. Do not invent IDs. If none exist, return an empty array. "
                    "test_cases is an array of {acceptance_criterion_index, title, test_type, steps, expected_result}; steps must be an array of strings. "
                    "Generate up to two concise, executable test cases per generated acceptance criterion, including negative "
                    "or boundary cases when supported by the requirement. acceptance_criterion_index is the 1-based position "
                    "in acceptance_criteria. Do not invent external identifiers or claim a test was executed. "
                    "bdd_scenarios is an array of {acceptance_criterion_index, title, given, when, then}; generate up to two "
                    "concise, concrete Gherkin scenarios per criterion and link every scenario using its 1-based criterion index. "
                    "domain_patterns is an array of {acceptance_criterion_index, title, rule_text, category}; extract only "
                    "explicit business rules supported by this requirement and its generated criteria, link each to a criterion, "
                    "and use category workflow, policy, calculation, data, security, or other. Do not invent industry rules; "
                    "return empty arrays when no supported scenario or reusable rule exists."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Project: {project.name}\nRequirement: {requirement.title}\n"
                    f"Description:\n{requirement.description}\nExisting requirements (JSON): {related_context}"
                ),
            },
        ], session_id=session.id)
        # A provider response may arrive after the project or any input requirement changed.
        db.expire_all()
        project = db.get(Project, project.id)
        requirement = db.get(Requirement, requirement.id)
        if not project or not requirement or analysis_source_fingerprint(analysis_source_context(db, project, requirement)) != source_fingerprint:
            raise ValueError('The analysis inputs changed while the model was responding.')
        record_llm_usage(
            db,
            provider_usage,
            purpose="ri_analysis",
            user_id=session.created_by,
            workspace_id=session.workspace_id,
            project_id=project.id,
        )
        valid_related_ids = {item['id'] for item in related_context}
        raw_acs = result.get("acceptance_criteria", [])
        raw_conflicts = result.get("conflicts", [])
        raw_test_cases = result.get("test_cases")
        raw_bdd_scenarios = result.get("bdd_scenarios")
        raw_domain_patterns = result.get("domain_patterns")
        if not isinstance(raw_acs, list) or not isinstance(raw_conflicts, list) or not isinstance(raw_test_cases, list):
            raise ProviderError("The language model returned an invalid structured result.")
        ri_artifacts_available = (
            isinstance(raw_bdd_scenarios, list)
            and len(raw_bdd_scenarios) <= 40
            and isinstance(raw_domain_patterns, list)
            and len(raw_domain_patterns) <= 20
        )

        saved_acs = []
        criteria_by_position: dict[int, AcceptanceCriterion] = {}
        for position, item in enumerate(raw_acs[:20], start=1):
            if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
                continue
            criterion = AcceptanceCriterion(
                requirement_id=requirement.id,
                analysis_run_id=run.id,
                text=item["text"].strip()[:4000],
                priority=str(item.get("priority", "medium")).lower()[:16],
            )
            db.add(criterion)
            db.flush()
            db.add(TraceabilityLink(requirement_id=requirement.id, acceptance_criterion_id=criterion.id))
            saved_acs.append(criterion)
            criteria_by_position[position] = criterion

        saved_test_cases = []
        seen_test_case_keys: set[tuple[str, str]] = set()
        allowed_test_types = {"functional", "negative", "boundary", "security", "accessibility", "performance", "other"}
        for item in raw_test_cases[:40]:
            if not isinstance(item, dict):
                continue
            criterion_position = item.get("acceptance_criterion_index")
            if type(criterion_position) is not int:
                continue
            criterion = criteria_by_position.get(criterion_position)
            title = item.get("title")
            raw_steps = item.get("steps")
            expected_result = item.get("expected_result")
            if (
                criterion is None
                or not isinstance(title, str)
                or not title.strip()
                or not isinstance(expected_result, str)
                or not expected_result.strip()
            ):
                continue
            steps = _normalize_generated_test_steps(raw_steps)
            if not steps:
                continue
            clean_title = title.strip()[:240]
            dedupe_key = (criterion.id, clean_title.casefold())
            if dedupe_key in seen_test_case_keys:
                continue
            seen_test_case_keys.add(dedupe_key)
            test_type = str(item.get("test_type") or "functional").strip().casefold()
            if test_type not in allowed_test_types:
                test_type = "other"
            generated_case = GeneratedTestCase(
                workspace_id=requirement.workspace_id,
                project_id=requirement.project_id,
                requirement_id=requirement.id,
                acceptance_criterion_id=criterion.id,
                analysis_run_id=run.id,
                generation_version=TEST_GENERATION_VERSION,
                generation_model=resolve_platform_values("opencode", {"model": LLM_MODEL}, db).get("model", "").strip(),
                source_fingerprint=test_case_source_fingerprint(
                    requirement.title,
                    requirement.description,
                    criterion.text,
                ),
                title=clean_title,
                test_type=test_type,
                steps_json=steps,
                expected_result=expected_result.strip()[:4000],
                status="draft",
            )
            db.add(generated_case)
            saved_test_cases.append(generated_case)

        normalized_bdd_scenarios: list[dict] = []
        normalized_domain_patterns: list[dict] = []
        if ri_artifacts_available:
            seen_scenario_keys: set[tuple[str, str]] = set()
            for item in raw_bdd_scenarios:
                criterion_position = item.get("acceptance_criterion_index") if isinstance(item, dict) else None
                criterion = criteria_by_position.get(criterion_position) if type(criterion_position) is int else None
                title = item.get("title") if isinstance(item, dict) else None
                clauses = [item.get(key) for key in ("given", "when", "then")] if isinstance(item, dict) else []
                if (
                    criterion is None
                    or not isinstance(title, str) or not title.strip()
                    or len(title.strip()) > 240
                    or len(clauses) != 3
                    or any(not isinstance(clause, str) or not clause.strip() or len(clause.strip()) > 2000 for clause in clauses)
                ):
                    ri_artifacts_available = False
                    break
                clean_title = title.strip()
                dedupe_key = (criterion.id, clean_title.casefold())
                if dedupe_key in seen_scenario_keys:
                    continue
                seen_scenario_keys.add(dedupe_key)
                normalized_bdd_scenarios.append({
                    "criterion": criterion,
                    "title": clean_title,
                    "given": clauses[0].strip(),
                    "when": clauses[1].strip(),
                    "then": clauses[2].strip(),
                })

        if ri_artifacts_available:
            allowed_pattern_categories = {"workflow", "policy", "calculation", "data", "security", "other"}
            seen_pattern_keys: set[tuple[str, str]] = set()
            for item in raw_domain_patterns:
                criterion_position = item.get("acceptance_criterion_index") if isinstance(item, dict) else None
                criterion = criteria_by_position.get(criterion_position) if type(criterion_position) is int else None
                title = item.get("title") if isinstance(item, dict) else None
                rule_text = item.get("rule_text") if isinstance(item, dict) else None
                category = item.get("category") if isinstance(item, dict) else None
                if (
                    criterion is None
                    or not isinstance(title, str) or not title.strip()
                    or len(title.strip()) > 240
                    or not isinstance(rule_text, str) or not rule_text.strip()
                    or len(rule_text.strip()) > 4000
                    or not isinstance(category, str)
                    or category.strip().casefold() not in allowed_pattern_categories
                ):
                    ri_artifacts_available = False
                    break
                clean_rule = rule_text.strip()
                category = category.strip().casefold()
                dedupe_key = (criterion.id, clean_rule.casefold())
                if dedupe_key in seen_pattern_keys:
                    continue
                seen_pattern_keys.add(dedupe_key)
                normalized_domain_patterns.append({
                    "criterion": criterion,
                    "title": title.strip(),
                    "rule_text": clean_rule,
                    "category": category,
                })

        saved_bdd_scenarios = []
        saved_domain_patterns = []
        if ri_artifacts_available:
            for item in normalized_bdd_scenarios:
                criterion = item["criterion"]
                saved_bdd_scenarios.append(GeneratedBDDScenario(
                    workspace_id=requirement.workspace_id,
                    project_id=requirement.project_id,
                    requirement_id=requirement.id,
                    acceptance_criterion_id=criterion.id,
                    analysis_run_id=run.id,
                    generation_version=RI_ARTIFACT_GENERATION_VERSION,
                    source_fingerprint=test_case_source_fingerprint(requirement.title, requirement.description, criterion.text),
                    title=item["title"],
                    given_clause=item["given"],
                    when_clause=item["when"],
                    then_clause=item["then"],
                    status="draft",
                ))
            for item in normalized_domain_patterns:
                criterion = item["criterion"]
                saved_domain_patterns.append(DomainPattern(
                    workspace_id=requirement.workspace_id,
                    project_id=requirement.project_id,
                    requirement_id=requirement.id,
                    acceptance_criterion_id=criterion.id,
                    analysis_run_id=run.id,
                    generation_version=RI_ARTIFACT_GENERATION_VERSION,
                    source_fingerprint=test_case_source_fingerprint(requirement.title, requirement.description, criterion.text),
                    title=item["title"],
                    rule_text=item["rule_text"],
                    pattern_category=item["category"],
                    status="proposed",
                ))
            db.add_all([*saved_bdd_scenarios, *saved_domain_patterns])

        saved_conflicts = []
        for item in raw_conflicts[:20]:
            if not isinstance(item, dict) or not isinstance(item.get("summary"), str) or not item["summary"].strip():
                continue
            related_id = item.get("related_requirement_id")
            suggestion = item.get("recommendation")
            suggestion = suggestion.strip()[:4000] if isinstance(suggestion, str) else ""
            conflict = Conflict(
                requirement_id=requirement.id,
                analysis_run_id=run.id,
                related_requirement_id=related_id if related_id in valid_related_ids else None,
                summary=item["summary"].strip()[:4000],
                severity=str(item.get("severity", "medium")).lower()[:16],
                recommendation=suggestion,
            )
            db.add(conflict)
            if suggestion:
                db.flush()
                db.add(AIRecommendation(
                    workspace_id=requirement.workspace_id, project_id=requirement.project_id,
                    conflict_id=conflict.id, analysis_run_id=run.id, requirement_id=requirement.id,
                    source_fingerprint=recommendation_source_fingerprint(source_fingerprint, conflict), suggestion=suggestion,
                ))
            saved_conflicts.append(conflict)

        run.status = "completed"
        run.result = {
            "acceptance_criteria_count": len(saved_acs),
            "conflict_count": len(saved_conflicts),
            "generated_test_case_count": len(saved_test_cases),
            "test_generation_version": TEST_GENERATION_VERSION,
            "analysis_input_version": ANALYSIS_INPUT_VERSION,
            "analysis_input_fingerprint": source_fingerprint,
            "analysis_related_count": len(related_context),
        }
        if ri_artifacts_available:
            run.result.update({
                "ri_artifact_version": RI_ARTIFACT_GENERATION_VERSION,
                "bdd_scenario_count": len(saved_bdd_scenarios),
                "domain_pattern_count": len(saved_domain_patterns),
            })
        run.error_message = None
        run.completed_at = datetime.now(timezone.utc)
        transition_agent_task(db, agent_task_id, "completed")
        requirement.status = "in_review"
        session.updated_at = datetime.now(timezone.utc)
        db.add(AuditEvent(
            actor_name="RI Worker",
            action="requirement.analyzed",
            entity_type="analysis_run",
            entity_id=run.id,
            details=run.result,
        ))
        db.commit()
        return {"status": run.status, **(run.result or {})}
    except Exception as exc:
        usage_to_persist = provider_usage or (exc.usage if isinstance(exc, ProviderError) else None)
        db.rollback()
        run = db.get(AnalysisRun, run_id)
        if run is not None:
            run.status = "failed"
            run.error_message = exc.args[0] if isinstance(exc, ProviderError) else "Analysis failed. Check the service configuration and retry."
            run.completed_at = datetime.now(timezone.utc)
            if usage_to_persist is not None and usage_scope is not None:
                workspace_id, project_id, user_id = usage_scope
                record_llm_usage(
                    db,
                    usage_to_persist,
                    purpose="ri_analysis",
                    user_id=user_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                )
        transition_agent_task(db, agent_task_id, "failed")
        db.commit()
        # Log the exception class only; exception messages may contain provider response data.
        print(f"RI analysis failed ({type(exc).__name__})", flush=True)
        return {"status": "failed"}
    finally:
        db.close()


@celery_app.task(name="engos.generate_automation_artifact")
def generate_automation_artifact(artifact_id: str) -> dict:
    """Generate a reviewable code draft for a currently approved RI case; never execute it."""
    db = SessionLocal()
    agent_task_id: str | None = None
    provider_usage: ProviderUsage | None = None
    usage_scope: tuple[str, str, str | None] | None = None
    try:
        agent_task_id = claim_queued_agent_task(db, task_type="automation_generation", source_id=artifact_id)
        artifact = db.get(GeneratedAutomationArtifact, artifact_id)
        if artifact is None:
            transition_agent_task(db, agent_task_id, "failed")
            db.commit()
            return {"status": "missing"}
        if artifact.status not in {"queued", "failed"}:
            return {"status": artifact.status}

        artifact.status = "running"
        artifact.error_message = None
        transition_agent_task(db, agent_task_id, "running")
        db.commit()

        case = db.get(GeneratedTestCase, artifact.test_case_id)
        requirement = db.get(Requirement, case.requirement_id) if case else None
        criterion = db.get(AcceptanceCriterion, case.acceptance_criterion_id) if case else None
        run = db.get(AnalysisRun, case.analysis_run_id) if case else None
        project = db.get(Project, artifact.project_id)
        if (
            case is None
            or requirement is None
            or criterion is None
            or run is None
            or project is None
            or artifact.project_id != case.project_id
            or artifact.workspace_id != case.workspace_id
            or requirement.project_id != case.project_id
            or criterion.requirement_id != requirement.id
            or run.requirement_id != requirement.id
            or run.status != "completed"
            or not isinstance(run.result, dict)
            or run.result.get("test_generation_version") != case.generation_version
        ):
            raise ValueError("The linked RI case source is unavailable or incomplete.")

        source_fingerprint = test_case_source_fingerprint(requirement.title, requirement.description, criterion.text)
        case_review_fingerprint = generated_test_case_review_fingerprint(case, source_fingerprint)
        current_case_review = latest_generated_case_reviews(db, {str(case.id)}).get(str(case.id))
        if (
            source_fingerprint != case.source_fingerprint
            or current_case_review is None
            or current_case_review.review_fingerprint != case_review_fingerprint
            or current_case_review.decision != "approved"
        ):
            raise ValueError("The RI test case no longer has a current QA approval.")

        framework, language = configured_test_framework(project.configuration or {}, artifact.framework, artifact.language)
        if (
            artifact.generation_version != AUTOMATION_ARTIFACT_GENERATION_VERSION
            or artifact.source_fingerprint != automation_artifact_fingerprint(case_review_fingerprint, framework, language)
        ):
            raise ValueError("The framework, language, or approved RI source changed after generation was requested.")

        usage_scope = (artifact.workspace_id, artifact.project_id, artifact.requested_by_user_id)
        response, provider_usage = complete_json_with_usage(
            [
                {
                    "role": "system",
                    "content": (
                        "Generate one reviewable automation test file for the exact framework and language requested. "
                        "Return JSON with filename, code, and missing_context (an array of strings). Use only facts "
                        "from the supplied requirement, acceptance criterion, and approved test case. Do not invent "
                        "application URLs, selectors, API routes, credentials, test accounts, fixtures, or environment "
                        "configuration. If a required detail is absent, mark it in missing_context and use an explicit "
                        "TODO only where a safe draft is still useful. Never include secrets. Keep source under 100 KB. "
                        "This output is source code only: it is not executed, validated, approved, or evidence of a test run."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Framework: {framework}\nLanguage: {language}\n"
                        f"Requirement: {requirement.title}\nRequirement description:\n{requirement.description}\n"
                        f"Acceptance criterion: {criterion.text}\n"
                        f"Approved test case: {case.title}\nSteps: {case.steps_json}\n"
                        f"Expected result: {case.expected_result}"
                    ),
                },
            ], session_id=run.session_id,
        )
        cleaned = clean_automation_generation_result(response, framework=framework, language=language)
        record_llm_usage(
            db,
            provider_usage,
            purpose="automation_generation",
            user_id=artifact.requested_by_user_id,
            workspace_id=artifact.workspace_id,
            project_id=artifact.project_id,
        )
        artifact.framework = framework
        artifact.language = language
        artifact.file_name = cleaned["file_name"]
        artifact.source_code = cleaned["source_code"]
        artifact.missing_context_json = cleaned["missing_context"]
        artifact.status = cleaned["status"]
        artifact.generation_model = resolve_platform_values("opencode", {"model": LLM_MODEL}, db).get("model", "")[:255]
        artifact.updated_at = datetime.now(timezone.utc)
        transition_agent_task(db, agent_task_id, "completed")
        db.add(AuditEvent(
            actor_name="Automation Worker",
            action="automation_artifact.generated",
            entity_type="generated_automation_artifact",
            entity_id=artifact.id,
            details={
                "test_case_id": case.id,
                "framework": framework,
                "language": language,
                "status": artifact.status,
                "execution_status": "not executed by EngOS",
                "source_fingerprint": artifact.source_fingerprint,
            },
        ))
        db.commit()
        return {"status": artifact.status, "artifact_id": artifact.id}
    except Exception as exc:
        usage_to_persist = provider_usage or (exc.usage if isinstance(exc, ProviderError) else None)
        db.rollback()
        artifact = db.get(GeneratedAutomationArtifact, artifact_id)
        if artifact is not None:
            artifact.status = "failed"
            artifact.error_message = "Generation could not be completed because the source or provider was unavailable."
            artifact.updated_at = datetime.now(timezone.utc)
            if usage_to_persist is not None and usage_scope is not None:
                workspace_id, project_id, user_id = usage_scope
                record_llm_usage(
                    db,
                    usage_to_persist,
                    purpose="automation_generation",
                    user_id=user_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                )
        transition_agent_task(db, agent_task_id, "failed")
        db.commit()
        print(f"Automation artifact generation failed ({type(exc).__name__})", flush=True)
        return {"status": "failed"}
    finally:
        db.close()


def _with_dependency_graph_history(record: SourceRecord | None, payload: dict) -> dict:
    """Carry bounded change history from the overwritten GitHub dependency graph."""
    from app.dependency_graph_history import carry_dependency_graph_history
    from app.project_card_metrics import _dependency_graph_snapshot

    def completed_graph(value):
        if not isinstance(value, dict) or value.get("status") != "completed":
            return None
        return _dependency_graph_snapshot(value)

    previous_payload = record.payload if record is not None else None
    return carry_dependency_graph_history(
        previous_payload,
        completed_graph(previous_payload),
        record.ingested_at if record is not None else None,
        payload,
        completed_graph(payload),
        datetime.now(timezone.utc),
    )


@celery_app.task(name="engos.sync_integration")
def sync_integration(sync_run_id: str) -> dict:
    """Ingest one bounded snapshot from only the resources explicitly selected by a user."""
    import json

    from app.credential_vault import decrypt_credentials, encrypt_credentials
    from app.integration_connectors import ConnectorError
    from app.integration_catalog import connection_unavailable_reason
    from app.integration_ingestion import build_defect_inventory_records, fetch_selected_records

    db = SessionLocal()
    try:
        run = db.execute(select(IntegrationSyncRun).where(
            IntegrationSyncRun.id == sync_run_id,
        ).with_for_update(skip_locked=True)).scalar_one_or_none()
        if run is None:
            return {"status": "missing"}
        if run.status != "queued":
            db.rollback()
            return {"status": "skipped", "run_status": run.status}
        connection = db.get(IntegrationConnection, run.connection_id)
        if connection is None or connection.status != "connected":
            run.status = "failed"
            run.error_code = "integration_unavailable"
            run.completed_at = datetime.now(timezone.utc)
            db.commit()
            return {"status": run.status, "error_code": run.error_code}

        unavailable_reason = connection_unavailable_reason(
            connection.provider,
            connection.auth_type,
            connection.settings if isinstance(connection.settings, dict) else {},
        )
        if unavailable_reason:
            run.status = "failed"
            run.error_code = unavailable_reason
            run.completed_at = datetime.now(timezone.utc)
            connection.last_error_code = unavailable_reason
            db.commit()
            return {"status": run.status, "error_code": run.error_code}

        run.status = "running"
        run.started_at = datetime.now(timezone.utc)
        db.commit()
        resources = db.scalars(select(IntegrationResource).where(
            IntegrationResource.connection_id == connection.id,
            IntegrationResource.selected.is_(True),
        ).order_by(IntegrationResource.resource_type, IntegrationResource.external_id).limit(20)).all()
        if not resources:
            run.status = "failed"
            run.error_code = "no_resources_selected"
            run.completed_at = datetime.now(timezone.utc)
            db.commit()
            return {"status": run.status, "error_code": run.error_code}

        if connection.auth_type == "oauth_authorization_code":
            connection = db.execute(select(IntegrationConnection).where(
                IntegrationConnection.id == connection.id,
            ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
            if connection is None or connection.status != "connected":
                db.rollback()
                return {"status": "cancelled", "error_code": "integration_disconnected"}
        credentials = json.loads(decrypt_credentials(connection.credential_ciphertext))
        if connection.auth_type == "oauth_authorization_code":
            from app.provider_oauth import OAUTH_PROVIDERS, OAuthProviderError, refresh_credentials

            if connection.provider in OAUTH_PROVIDERS:
                try:
                    refreshed_credentials = refresh_credentials(connection.provider, credentials)
                except OAuthProviderError as exc:
                    raise ConnectorError(
                        exc.code,
                        "The provider authorization needs attention. Reconnect this integration and try syncing again.",
                    ) from None
                if refreshed_credentials != credentials:
                    connection.credential_ciphertext = encrypt_credentials(
                        json.dumps(refreshed_credentials, separators=(",", ":")),
                    )
                    credentials = refreshed_credentials
                    db.commit()
                else:
                    db.commit()
        if connection.provider == "github" and connection.auth_type == "github_app":
            from app.github_app import credentials_for_selected_repositories

            credentials = credentials_for_selected_repositories(
                credentials,
                [resource.external_id for resource in resources if resource.resource_type == "repository"],
                include_projects=any(resource.resource_type == "github_project" for resource in resources),
            )
        pending_github_sbom_report_ids: dict[str, str] = {}
        if connection.provider == "github":
            pending_graph_rows = db.scalars(select(SourceRecord).where(
                SourceRecord.connection_id == connection.id,
                SourceRecord.resource_id.in_([resource.id for resource in resources]),
                SourceRecord.object_type == "github_dependency_graph",
            )).all()
            for row in pending_graph_rows:
                if (
                    isinstance(row.payload, dict)
                    and row.payload.get("status") == "pending"
                    and isinstance(row.payload.get("report_id"), str)
                ):
                    pending_github_sbom_report_ids[row.resource_id] = row.payload["report_id"]
        fetched = fetch_selected_records(
            connection,
            resources,
            credentials,
            pending_github_sbom_report_ids=pending_github_sbom_report_ids,
            verify_github_release_attestations=True,
        )
        for resource in resources:
            fetched.setdefault(resource.id, []).extend(build_defect_inventory_records(
                connection.provider,
                resource,
                run.id,
                fetched.get(resource.id, []),
            ))

        # Disconnect may have completed while the provider request was in
        # flight. Re-lock and re-check before writing any imported rows so a
        # late worker cannot repopulate connector data after a reset.
        connection = db.execute(select(IntegrationConnection).where(
            IntegrationConnection.id == connection.id,
        ).with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
        run = db.scalar(select(IntegrationSyncRun).where(
            IntegrationSyncRun.id == sync_run_id,
        ).with_for_update().execution_options(populate_existing=True))
        if connection is None or connection.status != "connected" or run is None:
            db.rollback()
            return {"status": "cancelled", "error_code": "integration_disconnected"}
        if run.status != "running":
            db.rollback()
            return {"status": "cancelled", "error_code": "sync_superseded"}

        seen = 0
        saved = 0
        for resource in resources:
            for item in fetched.get(resource.id, []):
                seen += 1
                record = db.scalar(select(SourceRecord).where(
                    SourceRecord.connection_id == connection.id,
                    SourceRecord.object_type == item.object_type,
                    SourceRecord.external_id == item.external_id,
                ))
                payload = item.payload
                if item.object_type == "github_dependency_graph" and isinstance(payload, dict):
                    payload = _with_dependency_graph_history(record, payload)
                if record is None:
                    record = SourceRecord(
                        workspace_id=connection.workspace_id,
                        project_id=connection.project_id,
                        connection_id=connection.id,
                        resource_id=resource.id,
                        object_type=item.object_type,
                        external_id=item.external_id,
                    )
                    db.add(record)
                record.title = item.title
                record.external_url = item.external_url
                record.payload = payload
                record.source_created_at = item.source_created_at
                record.source_updated_at = item.source_updated_at
                # A successful observation refreshes freshness even when the
                # provider payload is unchanged (SQLAlchemy would skip UPDATE).
                record.ingested_at = datetime.now(timezone.utc)
                saved += 1

        now = datetime.now(timezone.utc)
        run.status = "completed"
        run.records_seen = seen
        run.records_saved = saved
        run.error_code = None
        run.cursor = {"selected_resources": len(resources), "snapshot": "first_page", "truncated": seen >= 2000}
        run.completed_at = now
        connection.last_sync_at = now
        connection.last_error_code = None
        db.commit()
        return {"status": run.status, "records_seen": seen, "records_saved": saved}
    except ConnectorError as exc:
        db.rollback()
        run = db.get(IntegrationSyncRun, sync_run_id)
        connection = db.scalar(select(IntegrationConnection).where(
            IntegrationConnection.id == run.connection_id,
        ).with_for_update()) if run else None
        if run:
            db.refresh(run, with_for_update=True)
        if run is None or run.status not in ("queued", "running"):
            db.rollback()
            return {"status": "cancelled", "error_code": "sync_superseded"}
        if run:
            run.status = "failed"
            run.error_code = exc.code[:80]
            run.completed_at = datetime.now(timezone.utc)
        if connection and connection.status != "disconnected":
            connection.last_error_code = exc.code[:80]
        db.commit()
        return {"status": "failed", "error_code": exc.code}
    except Exception:
        db.rollback()
        run = db.get(IntegrationSyncRun, sync_run_id)
        connection = db.scalar(select(IntegrationConnection).where(
            IntegrationConnection.id == run.connection_id,
        ).with_for_update()) if run else None
        if run:
            db.refresh(run, with_for_update=True)
        if run is None or run.status not in ("queued", "running"):
            db.rollback()
            return {"status": "cancelled", "error_code": "sync_superseded"}
        if run:
            run.status = "failed"
            run.error_code = "sync_internal_error"
            run.completed_at = datetime.now(timezone.utc)
        if connection and connection.status != "disconnected":
            connection.last_error_code = "sync_internal_error"
        db.commit()
        return {"status": "failed", "error_code": "sync_internal_error"}
    finally:
        db.close()
