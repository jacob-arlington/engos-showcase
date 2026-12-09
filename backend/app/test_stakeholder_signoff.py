"""Requirement sign-offs: managers request, only the named stakeholder decides, the card counts decisions."""
from datetime import date, timedelta
import unittest

from sqlalchemy import select

from app import test_refinement_review
from app.models import AuditEvent, Project, User, WorkspaceMembership
from app.project_card_metrics import _metric_value


class StakeholderSignoffTests(unittest.TestCase):
    setUp = test_refinement_review.RefinementReviewTests.setUp
    signoffs = '/api/projects/p/stakeholder-signoffs'

    def role(self, value):
        self.db.scalar(select(WorkspaceMembership).where(WorkspaceMembership.user_id == 'u')).role = value
        self.db.commit()

    def add_member(self, user_id):
        self.db.add(User(id=user_id, subject=user_id, display_name=user_id.title()))
        self.db.flush()
        self.db.add(WorkspaceMembership(workspace_id='w', user_id=user_id, role='Stakeholder'))
        self.db.commit()

    def request(self, requirement='met', person='u', due=None):
        return self.client.post(self.signoffs, json={'requirement_id': requirement, 'stakeholder_user_id': person,
            'due_on': (due or date.today() + timedelta(days=7)).isoformat()})

    def card(self):
        self.db.expire_all()
        return _metric_value(self.db, self.db.get(Project, 'p'), 'Stakeholder Alignment', [])

    def test_only_managers_request_and_only_the_stakeholder_decides(self):
        self.assertEqual('N/A', self.card()['metric']['value'])
        self.assertEqual(403, self.request().status_code)
        self.role('BA / PO'); self.add_member('sam')
        self.assertEqual(422, self.request(requirement='second').status_code)
        self.assertEqual(422, self.request(person='nobody').status_code)
        own = self.request(); self.assertEqual(201, own.status_code, own.text)
        self.assertEqual(409, self.request().status_code)
        other = self.request(requirement='r', person='sam', due=date.today() - timedelta(days=1)).json()
        self.assertEqual(403, self.client.post(f"{self.signoffs}/{other['id']}/decision", json={'decision': 'approved', 'version': 1}).status_code)
        self.assertEqual(422, self.client.post(f"{self.signoffs}/{own.json()['id']}/decision", json={'decision': 'rejected', 'note': '', 'version': 1}).status_code)
        decided = self.client.post(f"{self.signoffs}/{own.json()['id']}/decision", json={'decision': 'approved', 'version': 1})
        self.assertEqual(200, decided.status_code, decided.text)
        self.assertEqual(409, self.client.post(f"{self.signoffs}/{own.json()['id']}/decision", json={'decision': 'approved', 'version': 2}).status_code)
        card = self.card()
        self.assertEqual('50%', card['metric']['value'])
        self.assertEqual('1 approved · 1 pending (1 overdue) · 0 rejected', card['status_line'])
        self.assertIn({'label': 'Requirements fully approved', 'value': '1 of 2 with requested sign-offs'}, card['details'])
        listing = self.client.get(self.signoffs).json()
        self.assertEqual({'approved': 1, 'pending': 1, 'rejected': 0, 'overdue': 1}, listing['summary'])
        self.assertNotIn('PRIVATE', str(listing))
        withdrawn = self.client.post(f"{self.signoffs}/{other['id']}/withdraw", json={'version': 1})
        self.assertEqual(200, withdrawn.status_code, withdrawn.text)
        self.assertEqual('100%', self.card()['metric']['value'])
        actions = {row.action for row in self.db.scalars(select(AuditEvent)).all()}
        self.assertTrue({'stakeholder_signoff.requested', 'stakeholder_signoff.decided', 'stakeholder_signoff.withdrawn'} <= actions)


if __name__ == '__main__':
    unittest.main()
