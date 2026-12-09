from __future__ import annotations

import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from fastapi import HTTPException

from app.api import approve_criterion, update_acceptance_criterion, update_requirement
from app.database import Base
from app.models import (
    AcceptanceCriterion,
    AgentTaskRun,
    AnalysisRun,
    AuditEvent,
    Conflict,
    DomainPattern,
    GeneratedBDDScenario,
    GeneratedTestCase,
    GeneratedTestCaseReview,
    IntegrationConnection,
    IntegrationResource,
    LLMUsageEvent,
    PlatformCredentialConfig,
    Project,
    Requirement,
    RISession,
    SourceRecord,
    TraceabilityLink,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.project_card_metrics import _metric_value, _workspace_metric_value
from app.provider import ProviderUsage
from app.schemas import AcceptanceCriterionUpdate, Principal, RequirementUpdate
from app.test_generation import RI_ARTIFACT_GENERATION_VERSION, TEST_GENERATION_VERSION, test_case_source_fingerprint


class GeneratedTestCaseTests(unittest.TestCase):
    def test_generated_steps_accept_a_string_without_inventing_steps(self) -> None:
        from app.worker import _normalize_generated_test_steps

        self.assertEqual(['Open the form; submit invalid credentials'], _normalize_generated_test_steps(' Open the form; submit invalid credentials '))
        self.assertEqual(['Open the form', 'Submit credentials'], _normalize_generated_test_steps(['Open the form', '', 'Submit credentials']))
        self.assertEqual([], _normalize_generated_test_steps('  '))
        self.assertEqual([], _normalize_generated_test_steps({'step': 'not an array'}))

    def test_source_fingerprint_changes_when_the_requirement_or_criterion_changes(self) -> None:
        baseline = test_case_source_fingerprint("Sign in", "Users can authenticate.", "Given a valid user, sign-in succeeds.")

        self.assertEqual(
            baseline,
            test_case_source_fingerprint(" Sign in ", "Users can authenticate. ", "Given a valid user, sign-in succeeds. "),
        )
        self.assertNotEqual(
            baseline,
            test_case_source_fingerprint("Sign in", "Users can authenticate.", "Given a locked user, sign-in is rejected."),
        )
        self.assertNotEqual(
            baseline,
            test_case_source_fingerprint("Sign in", "Users can use passkeys.", "Given a valid user, sign-in succeeds."),
        )

    def test_ri_worker_persists_generated_cases_and_the_card_uses_saved_provenance(self) -> None:
        engine = create_engine("sqlite+pysqlite:///:memory:")
        tables = [
            User.__table__, Workspace.__table__, Project.__table__, Requirement.__table__, RISession.__table__,
            AnalysisRun.__table__, AcceptanceCriterion.__table__, Conflict.__table__, TraceabilityLink.__table__,
            AuditEvent.__table__, GeneratedTestCase.__table__, GeneratedTestCaseReview.__table__, GeneratedBDDScenario.__table__, DomainPattern.__table__,
            LLMUsageEvent.__table__, PlatformCredentialConfig.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, SourceRecord.__table__, WorkspaceMembership.__table__,
            AgentTaskRun.__table__,
        ]
        Base.metadata.create_all(engine, tables=tables)
        test_sessions = sessionmaker(bind=engine, expire_on_commit=False)
        try:
            with test_sessions() as db:
                user = User(id="testgen-user", subject="testgen-user", display_name="Test Generator", role="Admin")
                workspace = Workspace(id="testgen-workspace", name="Test Generation", slug="test-generation")
                db.add_all([user, workspace])
                db.flush()
                db.add(WorkspaceMembership(id="testgen-membership", workspace_id=workspace.id, user_id=user.id, role="Admin"))
                db.flush()
                project = Project(id="testgen-project", workspace_id=workspace.id, name="Test Generation Project", slug="test-generation-project")
                requirement = Requirement(
                    id="testgen-requirement", workspace_id=workspace.id, project_id=project.id, created_by=user.id,
                    title="Protect account sign-in", description="Reject disabled accounts and accept valid credentials.",
                )
                db.add_all([project, requirement])
                db.flush()
                session = RISession(
                    id="testgen-session", workspace_id=workspace.id, project_id=project.id,
                    requirement_id=requirement.id, created_by=user.id, title=requirement.title,
                )
                db.add(session)
                db.flush()
                run = AnalysisRun(id="testgen-run", session_id=session.id, requirement_id=requirement.id, status="queued")
                db.add(run)
                db.add(AgentTaskRun(
                    id="testgen-agent-task", workspace_id=workspace.id, project_id=project.id,
                    requested_by_user_id=user.id, task_type="ri_analysis", source_id=run.id,
                ))
                db.commit()
                pending_drift = _metric_value(db, project, "Pipeline Drift", [])
                self.assertEqual("N/A", pending_drift["metric"]["value"])
                self.assertIn("Run Requirements Intelligence analysis", pending_drift["description"])

            structured_result = {
                "acceptance_criteria": [{
                    "text": "Given a disabled account, when its owner signs in, then access is denied.",
                    "priority": "high",
                }],
                "conflicts": [],
                "test_cases": [
                    {
                        "acceptance_criterion_index": 1,
                        "title": "Disabled account cannot authenticate",
                        "test_type": "negative",
                        "steps": "Create a disabled account; submit valid credentials",
                        "expected_result": "The request is denied and no authenticated session is created.",
                    },
                    {
                        "acceptance_criterion_index": 999,
                        "title": "Unmapped model output is discarded",
                        "test_type": "functional",
                        "steps": ["Attempt to invent an acceptance-criterion ID"],
                        "expected_result": "No test is saved without a real criterion mapping.",
                    },
                ],
                "bdd_scenarios": [{
                    "acceptance_criterion_index": 1,
                    "title": "Disabled account is denied sign-in",
                    "given": "a disabled account exists",
                    "when": "the owner submits valid credentials",
                    "then": "the service denies access and creates no authenticated session",
                }],
                "domain_patterns": [{
                    "acceptance_criterion_index": 1,
                    "title": "Disabled accounts cannot authenticate",
                    "rule_text": "A disabled account must never establish an authenticated session.",
                    "category": "security",
                }],
            }
            with (
                patch("app.worker.SessionLocal", test_sessions),
                patch(
                    "app.worker.complete_json_with_usage",
                    return_value=(structured_result, ProviderUsage(18, 42, 60, "reported")),
                ),
            ):
                from app.worker import analyze_requirement

                worker_result = analyze_requirement(run.id)

            self.assertEqual({"status", "acceptance_criteria_count", "conflict_count", "generated_test_case_count", "test_generation_version", "ri_artifact_version", "bdd_scenario_count", "domain_pattern_count", "analysis_input_version", "analysis_input_fingerprint", "analysis_related_count"}, set(worker_result))
            self.assertEqual(("completed", 1, 0, 1, TEST_GENERATION_VERSION, RI_ARTIFACT_GENERATION_VERSION, 1, 1),
                tuple(worker_result[key] for key in ("status", "acceptance_criteria_count", "conflict_count", "generated_test_case_count", "test_generation_version", "ri_artifact_version", "bdd_scenario_count", "domain_pattern_count")))
            self.assertEqual("requirement_context_v1", worker_result["analysis_input_version"])
            self.assertEqual(64, len(worker_result["analysis_input_fingerprint"]))
            with Session(engine) as db:
                saved_run = db.get(AnalysisRun, run.id)
                tracked_task = db.get(AgentTaskRun, "testgen-agent-task")
                saved_case = db.scalar(select(GeneratedTestCase).where(GeneratedTestCase.analysis_run_id == run.id))
                saved_scenario = db.scalar(select(GeneratedBDDScenario).where(GeneratedBDDScenario.analysis_run_id == run.id))
                saved_pattern = db.scalar(select(DomainPattern).where(DomainPattern.analysis_run_id == run.id))
                criterion = db.get(AcceptanceCriterion, saved_case.acceptance_criterion_id)
                saved_project = db.get(Project, project.id)
                usage_event = db.scalar(select(LLMUsageEvent).where(LLMUsageEvent.purpose == "ri_analysis"))

                self.assertEqual("completed", saved_run.status)
                self.assertEqual("completed", tracked_task.status)
                self.assertIsNotNone(tracked_task.started_at)
                self.assertIsNotNone(tracked_task.completed_at)
                self.assertIsNotNone(tracked_task.duration_ms)
                self.assertIsNotNone(usage_event)
                self.assertEqual(workspace.id, usage_event.workspace_id)
                self.assertEqual(project.id, usage_event.project_id)
                self.assertEqual(user.id, usage_event.user_id)
                self.assertEqual(60, usage_event.total_tokens)
                self.assertIsNone(usage_event.provider_reported_cost)
                self.assertEqual(1, saved_run.result["generated_test_case_count"])
                self.assertEqual("draft", saved_case.status)
                self.assertEqual(["Create a disabled account; submit valid credentials"], saved_case.steps_json)
                self.assertEqual(criterion.requirement_id, requirement.id)
                self.assertEqual(
                    test_case_source_fingerprint(requirement.title, requirement.description, criterion.text),
                    saved_case.source_fingerprint,
                )
                expected_artifact_fingerprint = test_case_source_fingerprint(requirement.title, requirement.description, criterion.text)
                self.assertEqual(expected_artifact_fingerprint, saved_scenario.source_fingerprint)
                self.assertEqual(expected_artifact_fingerprint, saved_pattern.source_fingerprint)
                self.assertEqual(criterion.id, saved_scenario.acceptance_criterion_id)
                self.assertEqual(criterion.id, saved_pattern.acceptance_criterion_id)
                self.assertEqual("draft", saved_scenario.status)
                self.assertEqual("proposed", saved_pattern.status)

                metric = _metric_value(db, saved_project, "AI Test Generation", [])
                self.assertEqual("1", metric["metric"]["value"])
                self.assertEqual("persisted_ri_generated_test_cases", metric["provenance"]["source"])
                self.assertEqual(1, metric["provenance"]["record_count"])
                self.assertIn({"label": "Draft", "value": "1"}, metric["details"])
                self.assertIn({"label": "Stale", "value": "0"}, metric["details"])
                self.assertIn("N/A · no judge evaluation is configured", str(metric["details"]))

                original_run_result = dict(saved_run.result)
                saved_run.result = {**original_run_result, "bdd_scenario_count": 2}
                db.flush()
                inconsistent_bdd = _metric_value(db, saved_project, "BDD Scenarios", [])
                self.assertEqual("N/A", inconsistent_bdd["metric"]["value"])
                self.assertIn("do not match", inconsistent_bdd["description"])

                saved_run.result = {key: value for key, value in original_run_result.items() if key != "ri_artifact_version"}
                db.flush()
                unsupported_bdd = _metric_value(db, saved_project, "BDD Scenarios", [])
                self.assertEqual("N/A", unsupported_bdd["metric"]["value"])
                saved_run.result = original_run_result
                db.flush()

                bdd_metric = _metric_value(db, saved_project, "BDD Scenarios", [])
                self.assertEqual("1", bdd_metric["metric"]["value"])
                self.assertEqual("persisted_ri_generated_bdd_scenarios", bdd_metric["provenance"]["source"])
                self.assertIn("not execution evidence", bdd_metric["description"])
                bdd_review_metric = _metric_value(db, saved_project, "BDD Scenario Review", [])
                self.assertEqual("1", bdd_review_metric["metric"]["value"])
                self.assertEqual("persisted_ri_bdd_scenario_review_queue", bdd_review_metric["provenance"]["source"])
                self.assertIn("human review", bdd_review_metric["description"])
                self.assertIn("not execution evidence", bdd_review_metric["description"])
                domain_metric = _metric_value(db, saved_project, "Domain Patterns", [])
                self.assertEqual("1", domain_metric["metric"]["value"])
                self.assertEqual("persisted_ri_generated_domain_patterns", domain_metric["provenance"]["source"])
                self.assertIn("human validates", domain_metric["description"])

                traceability_metric = _metric_value(db, saved_project, "Traceability Summary", [])
                self.assertEqual("100%", traceability_metric["metric"]["value"])
                self.assertIn({"label": "Requirements", "value": "1"}, traceability_metric["details"])
                self.assertIn({"label": "Requirements with criterion links", "value": "1"}, traceability_metric["details"])
                self.assertIn({"label": "Requirement-to-criterion links", "value": "1"}, traceability_metric["details"])
                self.assertIn("N/A · no persisted commit-to-requirement links", str(traceability_metric["details"]))
                self.assertIn("N/A · no persisted defect-to-requirement links", str(traceability_metric["details"]))
                self.assertIn("N/A · no persisted execution-to-test-case links", str(traceability_metric["details"]))

                drift_metric = _metric_value(db, saved_project, "Pipeline Drift", [])
                self.assertEqual("0", drift_metric["metric"]["value"])
                self.assertEqual("stale generated tests", drift_metric["metric"]["label"])
                self.assertEqual("persisted_ri_generated_test_cases_and_drift_audit_events", drift_metric["provenance"]["source"])
                self.assertIn({"label": "Generated cases checked", "value": "1"}, drift_metric["details"])
                self.assertIn({"label": "Stale generated cases", "value": "0"}, drift_metric["details"])
                self.assertIn("tracking begins with this release", str(drift_metric["details"]).casefold())

                workspace_metric = _workspace_metric_value(db, db.get(Workspace, workspace.id), "AI Test Generation")
                self.assertEqual("1", workspace_metric["metric"]["value"])
                self.assertEqual("workspace_persisted_ri_generated_test_cases", workspace_metric["provenance"]["source"])
                self.assertIn("independent of external integration selection", workspace_metric["provenance"]["formula"])
                workspace_bdd_metric = _workspace_metric_value(db, db.get(Workspace, workspace.id), "BDD Scenarios")
                self.assertEqual("1", workspace_bdd_metric["metric"]["value"])
                self.assertEqual("workspace_persisted_ri_generated_bdd_scenarios", workspace_bdd_metric["provenance"]["source"])
                workspace_bdd_review_metric = _workspace_metric_value(db, db.get(Workspace, workspace.id), "BDD Scenario Review")
                self.assertEqual("1", workspace_bdd_review_metric["metric"]["value"])
                self.assertEqual("workspace_persisted_ri_bdd_scenario_review_queue", workspace_bdd_review_metric["provenance"]["source"])
                workspace_domain_metric = _workspace_metric_value(db, db.get(Workspace, workspace.id), "Domain Patterns")
                self.assertEqual("1", workspace_domain_metric["metric"]["value"])
                self.assertEqual("workspace_persisted_ri_generated_domain_patterns", workspace_domain_metric["provenance"]["source"])

                workspace_traceability_metric = _workspace_metric_value(db, db.get(Workspace, workspace.id), "Traceability Matrix")
                self.assertEqual("100%", workspace_traceability_metric["metric"]["value"])
                self.assertIn({"label": "Requirement-to-criterion links", "value": "1"}, workspace_traceability_metric["details"])

                workspace_drift_metric = _workspace_metric_value(db, db.get(Workspace, workspace.id), "Pipeline Drift")
                self.assertEqual("0", workspace_drift_metric["metric"]["value"])
                self.assertEqual("workspace_persisted_ri_generated_test_cases_and_drift_audit_events", workspace_drift_metric["provenance"]["source"])
                self.assertIn("independent of external integration selection", workspace_drift_metric["provenance"]["formula"])

                principal = Principal(subject=user.subject, display_name=user.display_name, email=user.email, role="Admin")
                approve_criterion(criterion.id, principal=principal, db=db)
                original_criterion_text = criterion.text
                original_requirement_description = requirement.description
                update_acceptance_criterion(
                    criterion.id,
                    AcceptanceCriterionUpdate(text="Given an active account, when valid credentials are submitted, then sign-in succeeds."),
                    principal=principal,
                    db=db,
                )
                self.assertEqual("draft", criterion.status, "editing approved criteria must revoke the stale approval")
                self.assertIsNone(criterion.approved_at)
                self.assertIsNone(db.scalar(select(TraceabilityLink).where(TraceabilityLink.acceptance_criterion_id == criterion.id)))
                stale_metric = _metric_value(db, saved_project, "AI Test Generation", [])
                self.assertIn({"label": "Stale", "value": "1"}, stale_metric["details"])
                self.assertIn("STALE", str(stale_metric["details"]))
                stale_bdd_metric = _metric_value(db, saved_project, "BDD Scenarios", [])
                self.assertEqual("0", stale_bdd_metric["metric"]["value"])
                self.assertIn({"label": "Stale generated scenarios", "value": "1"}, stale_bdd_metric["details"])
                stale_bdd_review_metric = _metric_value(db, saved_project, "BDD Scenario Review", [])
                self.assertEqual("0", stale_bdd_review_metric["metric"]["value"])
                self.assertIn({"label": "Stale generated scenarios excluded", "value": "1"}, stale_bdd_review_metric["details"])
                stale_domain_metric = _metric_value(db, saved_project, "Domain Patterns", [])
                self.assertEqual("0", stale_domain_metric["metric"]["value"])
                self.assertIn({"label": "Stale extracted patterns", "value": "1"}, stale_domain_metric["details"])

                stale_drift_metric = _metric_value(db, saved_project, "Pipeline Drift", [])
                self.assertEqual("1", stale_drift_metric["metric"]["value"])
                self.assertIn({"label": "Stale generated cases", "value": "1"}, stale_drift_metric["details"])
                self.assertIn("Disabled account cannot authenticate", str(stale_drift_metric["details"]))
                self.assertIn({"label": "Drift history", "value": "1 detected · 0 resolved"}, stale_drift_metric["details"])

                update_requirement(
                    requirement.id,
                    RequirementUpdate(title=requirement.title, description="The source requirement has changed."),
                    principal=principal,
                    db=db,
                )
                still_stale = _metric_value(db, saved_project, "Pipeline Drift", [])
                self.assertIn({"label": "Drift history", "value": "1 detected · 0 resolved"}, still_stale["details"])

                update_requirement(
                    requirement.id,
                    RequirementUpdate(title=requirement.title, description=original_requirement_description),
                    principal=principal,
                    db=db,
                )
                update_acceptance_criterion(
                    criterion.id,
                    AcceptanceCriterionUpdate(text=original_criterion_text),
                    principal=principal,
                    db=db,
                )
                resolved_drift_metric = _metric_value(db, saved_project, "Pipeline Drift", [])
                self.assertEqual("0", resolved_drift_metric["metric"]["value"])
                self.assertIn({"label": "Drift history", "value": "1 detected · 1 resolved"}, resolved_drift_metric["details"])
                self.assertIn("tests are not automatically rewritten or approved", str(resolved_drift_metric["details"]).casefold())
                workspace_history = _workspace_metric_value(db, db.get(Workspace, workspace.id), "Pipeline Drift")
                self.assertIn({"label": "Drift history", "value": "1 detected · 1 resolved"}, workspace_history["details"])

                audit_events = db.scalars(select(AuditEvent).where(AuditEvent.entity_type == "generated_test_case", AuditEvent.entity_id == saved_case.id)).all()
                self.assertEqual(2, len(audit_events))
                self.assertTrue(all("text" not in event.details for event in audit_events))

                with self.assertRaises(HTTPException) as denied:
                    update_requirement(
                        requirement.id,
                        RequirementUpdate(title="Unauthorized edit", description="Must remain unchanged."),
                        principal=Principal(subject="outside-user", display_name="Outside User", role="Admin"),
                        db=db,
                    )
                self.assertEqual(404, denied.exception.status_code)
                self.assertEqual(original_requirement_description, requirement.description)

                saved_case.status = "archived"
                db.flush()
                archived_drift_metric = _metric_value(db, saved_project, "Pipeline Drift", [])
                self.assertEqual("0", archived_drift_metric["metric"]["value"])
                self.assertIn({"label": "Stale generated cases", "value": "0"}, archived_drift_metric["details"])
                saved_case.status = "draft"
                db.flush()

                saved_run.result = {**saved_run.result, "generated_test_case_count": 2}
                db.flush()
                inconsistent_metric = _metric_value(db, saved_project, "AI Test Generation", [])
                self.assertEqual("N/A", inconsistent_metric["metric"]["value"])
                self.assertIn("do not match", inconsistent_metric["description"].casefold())
        finally:
            Base.metadata.drop_all(engine, tables=tables)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
