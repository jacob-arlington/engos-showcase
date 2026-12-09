import hashlib
import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth import current_principal
from app.database import Base, get_db
from app.main import app
from app.models import AuditEvent, Project, User, Workspace, WorkspaceInvitation, WorkspaceMembership
from app.schemas import Principal


class WorkspaceInvitationApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)
        with self.Session() as db:
            admin = User(
                id="admin-user",
                subject="idp:admin",
                email="admin@example.test",
                display_name="Workspace Admin",
                role="Admin",
            )
            developer = User(
                id="developer-user",
                subject="idp:developer",
                email="developer@example.test",
                display_name="Developer",
                role="Developer",
            )
            workspace = Workspace(id="workspace-1", name="Workspace One", slug="workspace-one")
            foreign_workspace = Workspace(id="workspace-foreign", name="Foreign Workspace", slug="workspace-foreign")
            db.add_all([
                admin,
                developer,
                workspace,
                foreign_workspace,
                WorkspaceMembership(id="admin-membership", workspace_id=workspace.id, user_id=admin.id, role="Admin"),
                WorkspaceMembership(id="foreign-admin-membership", workspace_id=foreign_workspace.id, user_id=admin.id, role="Admin"),
                WorkspaceMembership(id="developer-membership", workspace_id=workspace.id, user_id=developer.id, role="Developer"),
                Project(id="project-1", workspace_id=workspace.id, name="Project One", slug="project-one"),
            ])
            db.commit()

        self.principal = Principal(
            subject="idp:admin",
            display_name="Workspace Admin",
            email="admin@example.test",
            role="Admin",
        )

        def override_db():
            with self.Session() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[current_principal] = lambda: self.principal
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.clear()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _create_invitation(self, email: str = "new.member@example.test") -> dict:
        response = self.client.post(
            "/api/workspaces/workspace-1/invitations",
            json={"email": email, "role": "Developer"},
        )
        self.assertEqual(201, response.status_code, response.text)
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        return response.json()

    def test_member_directory_is_membership_scoped_private_and_read_only(self):
        with self.Session() as db:
            db.get(User,'developer-user').is_active=False
            db.get(WorkspaceMembership,'developer-membership').role='Release Manager'
            db.commit()
        response=self.client.get('/api/workspaces/workspace-1/members')
        self.assertEqual(200,response.status_code,response.text)
        self.assertIn('no-store',response.headers['cache-control'])
        page=response.json()
        self.assertEqual('workspace-1',page['workspace_id'])
        self.assertIsNone(page['next_cursor'])
        self.assertEqual(2,len(page['members']))
        member=next(row for row in page['members'] if row['name']=='Developer')
        self.assertEqual('Release Manager',member['role'])
        self.assertFalse(member['active'])
        self.assertEqual({'id','name','role','active','joined_at'},set(member))
        self.assertNotIn('developer@example.test',response.text)
        self.assertNotIn('idp:developer',response.text)
        with self.Session() as db:
            self.assertEqual(0,len(list(db.scalars(select(AuditEvent)))))
        self.principal=Principal(subject='idp:developer',display_name='Developer',role='Admin')
        self.assertEqual(403,self.client.get('/api/workspaces/workspace-1/members').status_code)
        self.assertEqual(404,self.client.get('/api/workspaces/workspace-foreign/members').status_code)

    def test_member_directory_pages_all_members_and_rejects_unknown_or_foreign_cursors(self):
        with self.Session() as db:
            for i in range(52):
                db.add(User(id=f'extra-{i}',subject=f'extra-{i}',display_name=f'Extra {i}',role='Stakeholder'))
                db.flush()
                db.add(WorkspaceMembership(id=f'member-{i:02}',workspace_id='workspace-1',user_id=f'extra-{i}',role='Stakeholder'))
            db.commit()
        first=self.client.get('/api/workspaces/workspace-1/members').json()
        second=self.client.get('/api/workspaces/workspace-1/members',params={'cursor':first['next_cursor']}).json()
        rows=first['members']+second['members']
        self.assertEqual(54,len(rows))
        self.assertEqual(54,len({row['id'] for row in rows}))
        self.assertIsNone(second['next_cursor'])
        for cursor in ['missing','foreign-admin-membership','x'*37,'bad|cursor']:
            with self.subTest(cursor=cursor):
                self.assertEqual(422,self.client.get('/api/workspaces/workspace-1/members',params={'cursor':cursor}).status_code)

    def _card(self, *, project_id: str | None = None) -> dict:
        response = self.client.post("/api/cards/live", json={
            "project_id": project_id,
            "workspace_id": None if project_id else "workspace-1",
            "view": "admin",
            "role": self.principal.role,
            "card_titles": ["Members & Activity"],
        })
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["cards"][0]

    def test_pending_invitation_inventory_is_scoped_and_token_is_hash_only_at_rest(self) -> None:
        invitation = self._create_invitation()
        token = invitation["token"]
        self.assertTrue(token)
        duplicate = self.client.post(
            "/api/workspaces/workspace-1/invitations",
            json={"email": "NEW.MEMBER@example.test", "role": "Developer"},
        )
        self.assertEqual(409, duplicate.status_code)
        foreign = self.client.post(
            "/api/workspaces/workspace-foreign/invitations",
            json={"email": "foreign.member@example.test", "role": "Developer"},
        )
        self.assertEqual(201, foreign.status_code, foreign.text)

        with self.Session() as db:
            stored = db.scalar(select(WorkspaceInvitation))
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(hashlib.sha256(token.encode("utf-8")).hexdigest(), stored.token_hash)
            self.assertNotEqual(token, stored.token_hash)
            audit_details = [event.details for event in db.scalars(select(AuditEvent)).all()]
            self.assertNotIn(token, str(audit_details))
            self.assertNotIn("new.member@example.test", str(audit_details))

        inventory = self.client.get("/api/workspaces/workspace-1/invitations")
        self.assertEqual(200, inventory.status_code, inventory.text)
        self.assertEqual({"pending": 1, "expired": 0, "accepted": 0, "revoked": 0}, inventory.json()["summary"])
        self.assertNotIn(token, inventory.text)
        self.assertNotIn("new.member@example.test", inventory.text)

        for project_id in (None, "project-1"):
            card = self._card(project_id=project_id)
            details = {item["label"]: item["value"] for item in card["details"]}
            self.assertEqual("1", details["Pending invitations"])
            self.assertNotIn(token, str(card))
            self.assertNotIn("new.member@example.test", str(card))

    def test_invitee_email_must_match_and_acceptance_creates_workspace_membership(self) -> None:
        invitation = self._create_invitation("invitee@example.test")
        self.principal = Principal(
            subject="idp:invitee",
            display_name="Invited Member",
            email="different@example.test",
            role="Developer",
        )
        mismatch = self.client.post("/api/invitations/accept", json={"token": invitation["token"]})
        self.assertEqual(403, mismatch.status_code)

        self.principal = Principal(
            subject="idp:invitee",
            display_name="Invited Member",
            email="invitee@example.test",
            email_verified=True,
            role="Developer",
        )
        accepted = self.client.post("/api/invitations/accept", json={"token": invitation["token"]})
        self.assertEqual(200, accepted.status_code, accepted.text)
        self.assertEqual("Developer", accepted.json()["membership"]["role"])
        self.assertEqual("workspace-1", accepted.json()["workspace"]["id"])

        replay = self.client.post("/api/invitations/accept", json={"token": invitation["token"]})
        self.assertEqual(410, replay.status_code)
        with self.Session() as db:
            invitee = db.scalar(select(User).where(User.subject == "idp:invitee"))
            self.assertIsNotNone(invitee)
            assert invitee is not None
            membership = db.scalar(select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == "workspace-1",
                WorkspaceMembership.user_id == invitee.id,
            ))
            self.assertIsNotNone(membership)

    def test_unverified_matching_email_does_not_grant_workspace_access(self) -> None:
        invitation = self._create_invitation('unverified@example.test')
        self.principal = Principal(subject='idp:unverified', display_name='Unverified test account',
            email='unverified@example.test', email_verified=False, role='Stakeholder')
        denied = self.client.post('/api/invitations/accept', json={'token': invitation['token']})
        self.assertEqual(403, denied.status_code)
        with self.Session() as db:
            self.assertEqual('pending', db.get(WorkspaceInvitation, invitation['id']).status)

    def test_recipient_review_requires_verified_matching_identity_and_changes_no_membership(self) -> None:
        invitation = self._create_invitation('review@example.test')
        self.principal = Principal(subject='idp:review', display_name='Review test', email='review@example.test', email_verified=True)
        reviewed = self.client.post('/api/invitations/preview', json={'token': invitation['token']})
        self.assertEqual(200, reviewed.status_code, reviewed.text)
        self.assertEqual('workspace-1', reviewed.json()['workspace']['id'])
        self.assertEqual('Developer', reviewed.json()['role'])
        self.assertIn('no-store', reviewed.headers['cache-control'])
        self.assertNotIn(invitation['token'], reviewed.text)
        with self.Session() as db:
            self.assertIsNone(db.scalar(select(User).where(User.subject == self.principal.subject)))
            self.assertEqual('pending', db.get(WorkspaceInvitation, invitation['id']).status)
        self.principal.email_verified = False
        self.assertEqual(403, self.client.post('/api/invitations/preview', json={'token': invitation['token']}).status_code)
        self.principal.email_verified = True
        self.principal.email = 'wrong@example.test'
        self.assertEqual(403, self.client.post('/api/invitations/preview', json={'token': invitation['token']}).status_code)
        self.assertEqual(410, self.client.post('/api/invitations/preview', json={'token': 'not-a-valid-invitation-code'}).status_code)

    def test_admin_private_inventory_is_cursor_paginated_without_tokens_or_hashes(self) -> None:
        created = self._create_invitation('first@example.test')
        now = datetime.now(timezone.utc)
        with self.Session() as db:
            db.add_all([WorkspaceInvitation(id=f'{index:036d}', workspace_id='workspace-1',
                email=f'fixture-{index}@example.test', role='Stakeholder',
                token_hash=hashlib.sha256(str(index).encode()).hexdigest(), status='pending',
                created_by='admin-user', created_at=now, expires_at=now + timedelta(days=7)) for index in range(51)])
            db.commit()
        first = self.client.get('/api/workspaces/workspace-1/invitation-requests')
        self.assertEqual(200, first.status_code, first.text)
        self.assertEqual(50, len(first.json()['invitations']))
        self.assertTrue(first.json()['next_cursor'])
        second = self.client.get('/api/workspaces/workspace-1/invitation-requests', params={'cursor': first.json()['next_cursor']})
        self.assertEqual(2, len(second.json()['invitations']))
        self.assertIsNone(second.json()['next_cursor'])
        ids = [row['id'] for page in (first, second) for row in page.json()['invitations']]
        self.assertEqual(52, len(set(ids)))
        self.assertNotIn('token_hash', first.text)
        self.assertNotIn(created['token'], first.text + second.text)
        self.assertEqual(422, self.client.get('/api/workspaces/workspace-1/invitation-requests', params={'cursor':'invalid'}).status_code)
        self.principal = Principal(subject='idp:developer', display_name='Developer', role='Developer')
        self.assertEqual(403, self.client.get('/api/workspaces/workspace-1/invitation-requests').status_code)

    def test_revoked_code_cannot_be_reviewed_or_accepted(self) -> None:
        created = self._create_invitation('revoked@example.test')
        self.assertEqual('revoked', self.client.delete(f'/api/workspaces/workspace-1/invitations/{created["id"]}').json()['status'])
        self.principal = Principal(subject='idp:revoked', display_name='Invitee', email='revoked@example.test', email_verified=True)
        for action in ('preview', 'accept'):
            self.assertEqual(410, self.client.post(f'/api/invitations/{action}', json={'token':created['token']}).status_code)

    def test_only_workspace_admin_can_create_and_revoke_invitations(self) -> None:
        self.principal = Principal(
            subject="idp:developer",
            display_name="Developer",
            email="developer@example.test",
            role="Developer",
        )
        denied = self.client.post(
            "/api/workspaces/workspace-1/invitations",
            json={"email": "nope@example.test", "role": "Admin"},
        )
        self.assertEqual(403, denied.status_code)

        self.principal = Principal(
            subject="idp:admin",
            display_name="Workspace Admin",
            email="admin@example.test",
            role="Admin",
        )
        invitation = self._create_invitation("revoke@example.test")
        self.principal = Principal(
            subject="idp:developer",
            display_name="Developer",
            email="developer@example.test",
            role="Developer",
        )
        revoke_denied = self.client.delete(
            f"/api/workspaces/workspace-1/invitations/{invitation['id']}"
        )
        self.assertEqual(403, revoke_denied.status_code)

        self.principal = Principal(
            subject="idp:admin",
            display_name="Workspace Admin",
            email="admin@example.test",
            role="Admin",
        )
        revoked = self.client.delete(
            f"/api/workspaces/workspace-1/invitations/{invitation['id']}"
        )
        self.assertEqual(200, revoked.status_code, revoked.text)
        self.assertEqual("revoked", revoked.json()["status"])
        summary = self.client.get("/api/workspaces/workspace-1/invitations").json()["summary"]
        self.assertEqual(0, summary["pending"])
        self.assertEqual(1, summary["revoked"])

    def test_expired_invitation_is_not_counted_as_pending_or_accepted(self) -> None:
        invitation = self._create_invitation("expired@example.test")
        with self.Session() as db:
            stored = db.get(WorkspaceInvitation, invitation["id"])
            assert stored is not None
            stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()

        inventory = self.client.get("/api/workspaces/workspace-1/invitations")
        self.assertEqual({"pending": 0, "expired": 1, "accepted": 0, "revoked": 0}, inventory.json()["summary"])
        accept = self.client.post("/api/invitations/accept", json={"token": invitation["token"]})
        self.assertEqual(410, accept.status_code)


if __name__ == "__main__":
    unittest.main()
