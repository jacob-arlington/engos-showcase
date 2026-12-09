import unittest

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.integration_api import (
    EvidenceLinkReviewInput,
    EvidenceRequirementLinkInput,
    LiveCardMetricsInput,
    create_project_evidence_link,
    delete_project_evidence_link,
    get_live_card_metrics,
    list_project_evidence,
    list_project_requirement_link_options,
    review_project_evidence_link,
)
from app.models import (
    AcceptanceCriterion,
    AuditEvent,
    EvidenceArtifact,
    EvidenceRequirementLink,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    ProviderEvidenceLink,
    Requirement,
    SourceRecord,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.schemas import Principal


class EvidenceTraceabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        self.tables = [
            User.__table__, Workspace.__table__, WorkspaceMembership.__table__, Project.__table__,
            Requirement.__table__, AcceptanceCriterion.__table__, EvidenceArtifact.__table__,
            EvidenceRequirementLink.__table__, ProviderEvidenceLink.__table__, AuditEvent.__table__, IntegrationConnection.__table__,
            IntegrationResource.__table__, IntegrationSyncRun.__table__, SourceRecord.__table__,
        ]
        Base.metadata.create_all(self.engine, tables=self.tables)
        self.principal = Principal(
            subject="evidence-user",
            display_name="Evidence User",
            email="evidence-user@example.test",
            role="Admin",
        )

    def tearDown(self) -> None:
        Base.metadata.drop_all(self.engine, tables=self.tables)
        self.engine.dispose()

    def test_project_and_workspace_evidence_metrics_follow_explicit_links(self) -> None:
        with Session(self.engine) as db:
            user = User(id="evidence-user-id", subject=self.principal.subject, email=self.principal.email, display_name=self.principal.display_name, role="Admin")
            workspace = Workspace(id="evidence-workspace", name="Evidence Workspace", slug="evidence-workspace")
            foreign_workspace = Workspace(id="foreign-workspace", name="Foreign Workspace", slug="foreign-workspace")
            db.add_all([user, workspace, foreign_workspace])
            db.flush()
            project = Project(id="evidence-project", workspace_id=workspace.id, name="Evidence Project", slug="evidence-project")
            foreign_project = Project(id="foreign-project", workspace_id=foreign_workspace.id, name="Foreign Project", slug="foreign-project")
            db.add_all([project, foreign_project])
            db.flush()
            db.add(WorkspaceMembership(id="evidence-membership", workspace_id=workspace.id, user_id=user.id, role="Admin"))
            requirement_one = Requirement(id="requirement-one", workspace_id=workspace.id, project_id=project.id, title="Requirement one", description="", status="draft", created_by=user.id)
            requirement_two = Requirement(id="requirement-two", workspace_id=workspace.id, project_id=project.id, title="Requirement two", description="", status="draft", created_by=user.id)
            foreign_requirement = Requirement(id="foreign-requirement", workspace_id=foreign_workspace.id, project_id=foreign_project.id, title="Private requirement", description="", status="draft", created_by=user.id)
            db.add_all([requirement_one, requirement_two, foreign_requirement])
            db.flush()
            criterion_one = AcceptanceCriterion(id="criterion-one", requirement_id=requirement_one.id, text="Criterion one", status="draft")
            criterion_two = AcceptanceCriterion(id="criterion-two", requirement_id=requirement_one.id, text="Criterion two", status="draft")
            foreign_criterion = AcceptanceCriterion(id="foreign-criterion", requirement_id=foreign_requirement.id, text="Private criterion", status="draft")
            db.add_all([criterion_one, criterion_two, foreign_criterion])
            artifact_one = EvidenceArtifact(
                id="artifact-one", workspace_id=workspace.id, project_id=project.id, uploaded_by=user.id,
                artifact_format="junit", kind="test_result", file_name="run.xml", sha256="a" * 64,
                byte_size=100, summary_json={"tests": 1, "passed": 1},
            )
            foreign_artifact = EvidenceArtifact(
                id="foreign-artifact", workspace_id=foreign_workspace.id, project_id=foreign_project.id, uploaded_by=user.id,
                artifact_format="junit", kind="test_result", file_name="private.xml", sha256="b" * 64,
                byte_size=100, summary_json={"tests": 99, "passed": 99},
            )
            db.add_all([artifact_one, foreign_artifact])
            db.flush()

            titles = ["Evidence Coverage", "Unlinked Evidence", "Review & Audit Coverage"]
            project_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal,
                db,
            )["cards"]
            workspace_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=None, workspace_id=workspace.id, view="admin", role="Admin", card_titles=titles),
                self.principal,
                db,
            )["cards"]
            self.assertEqual(["0%", "1", "N/A"], [card["metric"]["value"] for card in project_cards])
            self.assertEqual(["0%", "1", "N/A"], [card["metric"]["value"] for card in workspace_cards])
            self.assertNotIn("private.xml", str(workspace_cards))

            link = create_project_evidence_link(
                project.id,
                artifact_one.id,
                EvidenceRequirementLinkInput(requirement_id=requirement_one.id, acceptance_criterion_id=criterion_one.id, relation_type="tests"),
                self.principal,
                db,
            )
            self.assertEqual(requirement_one.id, link["requirement_id"])
            self.assertEqual(criterion_one.id, link["acceptance_criterion_id"])
            linked_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal,
                db,
            )["cards"]
            self.assertEqual(["50%", "0", "0%"], [card["metric"]["value"] for card in linked_cards])

            duplicate = create_project_evidence_link(
                project.id,
                artifact_one.id,
                EvidenceRequirementLinkInput(requirement_id=requirement_one.id, acceptance_criterion_id=criterion_one.id, relation_type="tests"),
                self.principal,
                db,
            )
            self.assertEqual(link["id"], duplicate["id"])
            self.assertTrue(duplicate["duplicate"])

            with self.assertRaises(HTTPException) as invalid_criterion:
                create_project_evidence_link(
                    project.id,
                    artifact_one.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement_one.id, acceptance_criterion_id=foreign_criterion.id),
                    self.principal,
                    db,
                )
            self.assertEqual(422, invalid_criterion.exception.status_code)

            with self.assertRaises(HTTPException) as foreign_artifact_error:
                create_project_evidence_link(
                    project.id,
                    foreign_artifact.id,
                    EvidenceRequirementLinkInput(requirement_id=requirement_one.id),
                    self.principal,
                    db,
                )
            self.assertEqual(404, foreign_artifact_error.exception.status_code)

            evidence = list_project_evidence(project.id, self.principal, db)
            self.assertEqual(1, len(evidence["artifacts"]))
            self.assertEqual(link["id"], evidence["artifacts"][0]["links"][0]["id"])
            self.assertNotIn("Private", str(evidence))
            options = list_project_requirement_link_options(project.id, principal=self.principal, db=db)
            self.assertEqual({requirement_one.id, requirement_two.id}, {item["id"] for item in options["requirements"]})
            option_by_id = {item["id"]: item for item in options["requirements"]}
            self.assertEqual(2, len(option_by_id[requirement_one.id]["acceptance_criteria"]))

            qa_user = User(id="qa-reviewer", subject="qa-reviewer", email="qa-reviewer@example.test", display_name="QA Reviewer", role="QA Engineer")
            db.add(qa_user)
            db.flush()
            db.add(WorkspaceMembership(id="qa-reviewer-membership", workspace_id=workspace.id, user_id=qa_user.id, role="QA Engineer"))
            db.flush()
            qa_principal = Principal(subject=qa_user.subject, display_name=qa_user.display_name, email=qa_user.email, role="QA Engineer")
            with self.assertRaises(HTTPException) as approval_denied:
                review_project_evidence_link(
                    project.id,
                    artifact_one.id,
                    link["id"],
                    EvidenceLinkReviewInput(decision="approved"),
                    qa_principal,
                    db,
                )
            self.assertEqual(403, approval_denied.exception.status_code)

            reviewed_link = review_project_evidence_link(
                project.id,
                artifact_one.id,
                link["id"],
                EvidenceLinkReviewInput(decision="approved"),
                self.principal,
                db,
            )
            self.assertTrue(reviewed_link["review"]["is_current"])
            reviewed_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=None, workspace_id=workspace.id, view="admin", role="Admin", card_titles=titles),
                self.principal,
                db,
            )["cards"]
            self.assertEqual(["50%", "0", "100%"], [card["metric"]["value"] for card in reviewed_cards])

            requirement_one.description = "Requirement content changed after review."
            db.flush()
            stale_evidence = list_project_evidence(project.id, self.principal, db)
            stale_review = stale_evidence["artifacts"][0]["links"][0]["review"]
            self.assertFalse(stale_review["is_current"])
            self.assertTrue(stale_review["stale"])
            stale_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=titles),
                self.principal,
                db,
            )["cards"]
            self.assertEqual("0%", stale_cards[2]["metric"]["value"])

            db.add(EvidenceArtifact(
                id="artifact-two", workspace_id=workspace.id, project_id=project.id, uploaded_by=user.id,
                artifact_format="sarif", kind="security_scan", file_name="scan.sarif", sha256="c" * 64,
                byte_size=100, summary_json={"findings_total": 0},
            ))
            db.flush()
            unlinked_cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=None, workspace_id=workspace.id, view="admin", role="Admin", card_titles=titles),
                self.principal,
                db,
            )["cards"]
            self.assertEqual(["50%", "1", "0%"], [card["metric"]["value"] for card in unlinked_cards])

            deleted = delete_project_evidence_link(project.id, artifact_one.id, link["id"], self.principal, db)
            self.assertTrue(deleted["deleted"])
            self.assertIsNone(db.get(EvidenceRequirementLink, link["id"]))
            actions = db.scalars(select(AuditEvent.action)).all()
            self.assertIn("project.evidence_link_created", actions)
            self.assertIn("project.evidence_link_deleted", actions)
            self.assertIn("project.evidence_link_reviewed", actions)

    def test_metrics_remain_na_when_requirements_or_uploaded_artifact_inventory_is_missing(self) -> None:
        with Session(self.engine) as db:
            user = User(id="na-user", subject="na-user", email=None, display_name="NA User", role="Admin")
            workspace = Workspace(id="na-workspace", name="NA Workspace", slug="na-workspace")
            db.add_all([user, workspace])
            db.flush()
            project = Project(id="na-project", workspace_id=workspace.id, name="NA Project", slug="na-project")
            db.add(project)
            db.flush()
            db.add(WorkspaceMembership(id="na-membership", workspace_id=workspace.id, user_id=user.id, role="Admin"))
            db.add(Requirement(id="na-requirement", workspace_id=workspace.id, project_id=project.id, title="Requirement", description="", status="draft", created_by=user.id))
            db.flush()
            cards = get_live_card_metrics(
                LiveCardMetricsInput(project_id=project.id, view="admin", role="Admin", card_titles=["Evidence Coverage", "Unlinked Evidence", "Review & Audit Coverage"]),
                Principal(subject="na-user", display_name="NA User", email=None, role="Admin"),
                db,
            )["cards"]
            self.assertEqual(["N/A", "N/A", "N/A"], [card["metric"]["value"] for card in cards])


if __name__ == "__main__":
    unittest.main()
