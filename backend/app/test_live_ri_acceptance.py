"""Opt-in end-to-end acceptance test against the running EngOS Compose stack.

Run inside the API container with ENGOS_LIVE_RI_ACCEPTANCE=1. It uses the
configured OpenCode provider and removes its uniquely scoped test data afterward.
"""

from __future__ import annotations

import json
import os
import time
import unittest
import uuid
import httpx

from sqlalchemy import delete, or_, select

from app.database import SessionLocal
from app.models import (
    AcceptanceCriterion,
    AnalysisRun,
    AuditEvent,
    ChatMessage,
    Conflict,
    IntegrationConnection,
    IntegrationResource,
    IntegrationSyncRun,
    Project,
    Requirement,
    RISession,
    SourceRecord,
    TraceabilityLink,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.settings import LLM_API_KEY


@unittest.skipUnless(
    os.getenv("ENGOS_LIVE_RI_ACCEPTANCE") == "1",
    "set ENGOS_LIVE_RI_ACCEPTANCE=1 to run against live Compose services",
)
class LiveRIAcceptanceTest(unittest.TestCase):
    def test_create_chat_analyze_approve_resolve_and_reload(self) -> None:
        self.assertTrue(LLM_API_KEY, "OpenCode Go API key is not configured in the API container")

        suffix = uuid.uuid4().hex[:12]
        subject = f"codex-ri-acceptance-{suffix}@example.invalid"
        workspace_name = f"Codex RI Acceptance {suffix}"
        project_name = f"Acceptance Project {suffix}"
        role = "BA / PO"
        headers = {"X-Dev-User": subject, "X-Dev-Role": role}

        def request_json(path: str, method: str = "GET", payload: dict | None = None) -> dict | list:
            body = json.dumps(payload).encode("utf-8") if payload is not None else None
            request_headers = dict(headers)
            if body is not None:
                request_headers["Content-Type"] = "application/json"
            try:
                response = httpx.request(method, f"http://api:8000/api{path}", content=body,
                    headers=request_headers, timeout=35, follow_redirects=False)
                response.raise_for_status()
                raw = response.content
                response_headers = response.headers
            except httpx.HTTPStatusError as exc:
                raw = exc.response.content
                message = raw.decode("utf-8", errors="replace")[:500]
                self.fail(f"{method} {path} returned HTTP {exc.response.status_code}: {message}")
            except httpx.RequestError as exc:
                self.fail(f"{method} {path} could not reach the API: {type(exc).__name__}")
            if LLM_API_KEY.encode("utf-8") in raw:
                self.fail(f"{method} {path} exposed the provider credential in its response body")
            for value in response_headers.values():
                if LLM_API_KEY in value:
                    self.fail(f"{method} {path} exposed the provider credential in a response header/cookie")
            return json.loads(raw) if raw else {}

        def upload_evidence(project_id: str, artifact_format: str, filename: str, content: bytes) -> dict:
            boundary = f"engos-{uuid.uuid4().hex}"
            body = b"".join((
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"artifact_format\"\r\n\r\n{artifact_format}\r\n".encode(),
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode(),
                content,
                f"\r\n--{boundary}--\r\n".encode(),
            ))
            try:
                response = httpx.post(f"http://api:8000/api/projects/{project_id}/evidence", content=body,
                    headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
                    timeout=20, follow_redirects=False)
                response.raise_for_status()
                raw = response.content
                response_headers = response.headers
            except httpx.HTTPStatusError as exc:
                message = exc.response.content.decode("utf-8", errors="replace")[:500]
                self.fail(f"POST /projects/{project_id}/evidence returned HTTP {exc.response.status_code}: {message}")
            if LLM_API_KEY.encode("utf-8") in raw:
                self.fail("Evidence upload exposed the provider credential in its response body")
            for value in response_headers.values():
                if LLM_API_KEY in value:
                    self.fail("Evidence upload exposed the provider credential in a response header/cookie")
            return json.loads(raw)

        try:
            baseline = request_json(
                "/ri/sessions",
                "POST",
                {
                    "workspace_name": workspace_name,
                    "project_name": project_name,
                    "title": "Password reset links expire after ten minutes",
                    "description": "A password-reset link expires exactly ten minutes after issuance and must not be usable after that point.",
                },
            )
            target = request_json(
                "/ri/sessions",
                "POST",
                {
                    "workspace_name": workspace_name,
                    "project_name": project_name,
                    "title": "Password reset links remain valid for sixty minutes",
                    "description": "A password-reset link remains valid for exactly sixty minutes after issuance. It must be usable until the full sixty minutes have elapsed.",
                },
            )
            self.assertEqual(target["project_id"], baseline["project_id"])

            chat = request_json(
                f"/ri/sessions/{target['id']}/messages",
                "POST",
                {
                    "chat_role": role,
                    "content": "Summarize the proposed reset-link behavior and flag any unresolved policy choice. Do not claim to resolve it.",
                },
            )
            self.assertEqual(chat["role"], "assistant")
            self.assertTrue(chat["content"].strip(), "RI chat returned an empty assistant response")
            messages = request_json(f"/ri/sessions/{target['id']}/messages")
            self.assertEqual([item["role"] for item in messages][-2:], ["user", "assistant"])

            run = request_json(f"/ri/sessions/{target['id']}/analysis", "POST")
            deadline = time.monotonic() + 120
            analysis: dict = run
            while time.monotonic() < deadline:
                time.sleep(2)
                analysis = request_json(f"/ri/analysis/{run['id']}")
                if analysis["status"] in {"completed", "failed"}:
                    break
            self.assertEqual(analysis["status"], "completed", "RI background analysis did not complete")

            detail = request_json(f"/ri/sessions/{target['id']}")
            self.assertGreaterEqual(len(detail["acceptance_criteria"]), 1, "analysis produced no acceptance criteria")
            self.assertGreaterEqual(len(detail["conflicts"]), 1, "analysis failed to identify the contradictory existing requirement")

            criterion = detail["acceptance_criteria"][0]
            conflict = detail["conflicts"][0]
            approved = request_json(f"/ri/acceptance-criteria/{criterion['id']}/approve", "POST")
            self.assertEqual(approved["status"], "approved")
            resolution_text = "The product owner confirms a ten-minute expiry; the sixty-minute requirement is rejected and must be revised before release."
            resolved = request_json(
                f"/ri/conflicts/{conflict['id']}/resolve",
                "POST",
                {"resolution": resolution_text},
            )
            self.assertEqual(resolved["status"], "resolved")

            reloaded = request_json(f"/ri/sessions/{target['id']}")
            saved_criterion = next(item for item in reloaded["acceptance_criteria"] if item["id"] == criterion["id"])
            saved_conflict = next(item for item in reloaded["conflicts"] if item["id"] == conflict["id"])
            self.assertEqual(saved_criterion["status"], "approved")
            self.assertEqual(saved_conflict["status"], "resolved")
            self.assertEqual(saved_conflict["resolution"], resolution_text)

            project_id = target["project_id"]
            reports = [
                ("junit", "run.xml", b"<testsuites><testsuite><testcase/><testcase><failure/></testcase></testsuite></testsuites>"),
                ("lcov", "coverage.info", b"SF:src/app.py\nLF:100\nLH:75\nend_of_record\n"),
                ("sarif", "security.sarif", json.dumps({
                    "version": "2.1.0",
                    "runs": [{"tool": {"driver": {"name": "acceptance-scan"}}, "results": [{"ruleId": "ENGOS-1", "level": "error"}]}],
                }).encode()),
                ("cyclonedx", "bom.json", json.dumps({
                    "bomFormat": "CycloneDX",
                    "components": [{"type": "library"}, {"type": "framework"}],
                }).encode()),
            ]
            uploaded = [upload_evidence(project_id, *report) for report in reports]
            self.assertEqual([item["format"] for item in uploaded], ["junit", "lcov", "sarif", "cyclonedx"])
            self.assertTrue(all(item["summary"] for item in uploaded))
            duplicate = upload_evidence(project_id, *reports[0])
            self.assertTrue(duplicate["duplicate"], "identical evidence must be idempotent")
            persisted = request_json(f"/projects/{project_id}/evidence")
            self.assertEqual(len(persisted["artifacts"]), 4, "evidence metadata did not persist or duplicate upload was stored twice")

            cards = request_json(
                "/cards/live",
                "POST",
                {
                    "project_id": target["project_id"],
                    "view": "intelligence",
                    "role": role,
                    "card_titles": [
                        "AC Coverage", "Traceability Matrix", "Analysis Runs", "Test Coverage",
                        "Recent Executions", "Security Findings", "Automated Scanning", "SBOM Management",
                    ],
                },
            )
            metrics = {item["title"]: item["metric"]["value"] for item in cards["cards"]}
            self.assertEqual(set(metrics), {
                "AC Coverage", "Traceability Matrix", "Analysis Runs", "Test Coverage",
                "Recent Executions", "Security Findings", "Automated Scanning", "SBOM Management",
            })
            self.assertTrue(all(metrics[title] != "N/A" for title in ("AC Coverage", "Traceability Matrix", "Analysis Runs")), "RI-generated records did not reach live card metrics")
            self.assertEqual(metrics["Test Coverage"], "75.0%")
            self.assertEqual(metrics["Recent Executions"], "1")
            self.assertEqual(metrics["Security Findings"], "1")
            self.assertEqual(metrics["Automated Scanning"], "1")
            self.assertEqual(metrics["SBOM Management"], "2")
        finally:
            self._remove_test_data(workspace_name, subject)

    def _remove_test_data(self, workspace_name: str, subject: str) -> None:
        with SessionLocal() as db:
            workspace = db.scalar(select(Workspace).where(Workspace.name == workspace_name))
            user = db.scalar(select(User).where(User.subject == subject))
            project_ids: list[str] = []
            requirement_ids: list[str] = []
            session_ids: list[str] = []
            connection_ids: list[str] = []
            entity_ids: set[str] = set()

            if workspace is not None:
                entity_ids.add(workspace.id)
                project_ids = list(db.scalars(select(Project.id).where(Project.workspace_id == workspace.id)))
                requirement_ids = list(db.scalars(select(Requirement.id).where(Requirement.workspace_id == workspace.id)))
                session_ids = list(db.scalars(select(RISession.id).where(RISession.workspace_id == workspace.id)))
                connection_ids = list(db.scalars(select(IntegrationConnection.id).where(IntegrationConnection.workspace_id == workspace.id)))
                entity_ids.update(project_ids)
                entity_ids.update(requirement_ids)
                entity_ids.update(session_ids)

            for model, column, identifiers in (
                (AnalysisRun, AnalysisRun.session_id, session_ids),
                (AnalysisRun, AnalysisRun.requirement_id, requirement_ids),
                (AcceptanceCriterion, AcceptanceCriterion.requirement_id, requirement_ids),
                (Conflict, Conflict.requirement_id, requirement_ids),
            ):
                if identifiers:
                    entity_ids.update(db.scalars(select(model.id).where(column.in_(identifiers))))

            if requirement_ids:
                db.execute(delete(TraceabilityLink).where(TraceabilityLink.requirement_id.in_(requirement_ids)))
                db.execute(delete(AcceptanceCriterion).where(AcceptanceCriterion.requirement_id.in_(requirement_ids)))
                db.execute(delete(Conflict).where(Conflict.requirement_id.in_(requirement_ids)))
            if session_ids:
                db.execute(delete(ChatMessage).where(ChatMessage.session_id.in_(session_ids)))
                db.execute(delete(AnalysisRun).where(AnalysisRun.session_id.in_(session_ids)))
                db.execute(delete(RISession).where(RISession.id.in_(session_ids)))
            if requirement_ids:
                db.execute(delete(AnalysisRun).where(AnalysisRun.requirement_id.in_(requirement_ids)))
                db.execute(delete(Requirement).where(Requirement.id.in_(requirement_ids)))
            if connection_ids:
                db.execute(delete(IntegrationSyncRun).where(IntegrationSyncRun.connection_id.in_(connection_ids)))
                db.execute(delete(SourceRecord).where(SourceRecord.connection_id.in_(connection_ids)))
                db.execute(delete(IntegrationResource).where(IntegrationResource.connection_id.in_(connection_ids)))
                db.execute(delete(IntegrationConnection).where(IntegrationConnection.id.in_(connection_ids)))
            if project_ids:
                db.execute(delete(SourceRecord).where(SourceRecord.project_id.in_(project_ids)))
                db.execute(delete(Project).where(Project.id.in_(project_ids)))
            if workspace is not None:
                db.execute(delete(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace.id))
                db.execute(delete(Workspace).where(Workspace.id == workspace.id))

            if user is not None:
                entity_ids.add(user.id)
                db.execute(delete(AuditEvent).where(AuditEvent.actor_user_id == user.id))
                if entity_ids:
                    db.execute(delete(AuditEvent).where(AuditEvent.entity_id.in_(entity_ids)))
                db.execute(delete(User).where(User.id == user.id))
            db.commit()


if __name__ == "__main__":
    unittest.main(verbosity=2)
