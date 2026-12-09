"""Risk review persistence must retain history without retaining connector records."""
from datetime import timedelta
import importlib.util
from pathlib import Path
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (IntegrationConnection, Project, RiskAssessmentItem,
                        RiskAssessmentPolicyRecord, RiskAssessmentReview, SourceRecord,
                        User, Workspace, now_utc)


class RiskAssessmentSchemaTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        self.addCleanup(self.engine.dispose)
        event.listen(self.engine, 'connect', lambda connection, _: connection.execute('PRAGMA foreign_keys=ON'))
        names = ('users', 'workspaces', 'projects', 'integration_connections', 'integration_resources',
                 'source_records', 'risk_assessment_policies', 'risk_assessment_items', 'risk_assessment_reviews')
        Base.metadata.create_all(self.engine, tables=[Base.metadata.tables[name] for name in names])
        self.db = Session(self.engine)
        self.addCleanup(self.db.close)
        self.db.add_all([User(id='u', subject='fixture', display_name='Reviewer'),
                         Workspace(id='w', name='Test', slug='test')])
        self.db.flush()
        self.db.add(Project(id='p', workspace_id='w', name='Test project', slug='test-project'))
        self.db.flush()
        self.db.add(IntegrationConnection(id='c', workspace_id='w', project_id='p', created_by='u',
                    provider='jira', external_account_id='fixture', auth_type='test', credential_ciphertext=''))
        self.db.flush()
        self.db.add(SourceRecord(id='s', workspace_id='w', project_id='p', connection_id='c',
                                 object_type='issue', external_id='TEST-1', title='Fixture'))
        self.db.add(RiskAssessmentPolicyRecord(id='policy', workspace_id='w', project_id='p', version=1,
                    name='Explicit test policy', definition={}, rationale='Test approval', approved_by='u', approved_by_name='Reviewer'))
        self.db.flush()
        self.db.add(RiskAssessmentItem(id='risk', workspace_id='w', project_id='p', request_id='request', request_fingerprint='a' * 64,
                    title='Recorded test risk', description='Test description', owner_id='u', source_record_id='s', created_by='u'))
        self.db.commit()

    def review(self, **overrides):
        values = dict(id='review', workspace_id='w', project_id='p', risk_id='risk', policy_id='policy',
                      request_id='review-request', request_fingerprint='b' * 64, version=2, owner_id='u', owner_name='Reviewer',
                      source_record_id='s', source_was_linked=True,
                      reviewed_by='u', reviewed_by_name='Reviewer', impact=3, likelihood=2, score=6,
                      band='medium', rationale='Recorded rationale', mitigation_plan='Recorded plan',
                      created_at=now_utc(), due_at=now_utc() + timedelta(days=2))
        values.update(overrides)
        return RiskAssessmentReview(**values)

    def test_removing_connector_record_unlinks_source_without_deleting_risk_or_review(self):
        self.db.add(self.review()); self.db.commit()
        self.db.delete(self.db.get(SourceRecord, 's')); self.db.commit()
        self.db.expire_all()
        self.assertIsNone(self.db.get(RiskAssessmentItem, 'risk').source_record_id)
        self.assertEqual('Recorded test risk', self.db.get(RiskAssessmentItem, 'risk').title)
        self.assertEqual('Recorded plan', self.db.get(RiskAssessmentReview, 'review').mitigation_plan)
        self.assertIsNone(self.db.get(RiskAssessmentReview, 'review').source_record_id)
        self.assertTrue(self.db.get(RiskAssessmentReview, 'review').source_was_linked)

    def test_invalid_score_band_level_or_due_date_cannot_be_stored(self):
        now = now_utc()
        cases = [dict(score=7), dict(impact=0), dict(band='unknown'),
                 dict(created_at=now, due_at=now - timedelta(seconds=1)), dict(version=0)]
        for case in cases:
            with self.subTest(case=case):
                self.db.add(self.review(**case))
                with self.assertRaises(IntegrityError):
                    self.db.flush()
                self.db.rollback()

    def test_review_idempotency_and_version_are_unique_within_their_scope(self):
        self.db.add(self.review()); self.db.commit()
        for values in (dict(id='second', request_id='review-request', version=3),
                       dict(id='second', request_id='other-request', version=2)):
            with self.subTest(values=values):
                self.db.add(self.review(**values))
                with self.assertRaises(IntegrityError):
                    self.db.flush()
                self.db.rollback()

    def test_forward_migration_matches_model_columns_constraints_and_indexes(self):
        engine = create_engine('sqlite://')
        self.addCleanup(engine.dispose)
        prerequisites = ('users', 'workspaces', 'projects', 'integration_connections',
                         'integration_resources', 'source_records')
        Base.metadata.create_all(engine, tables=[Base.metadata.tables[name] for name in prerequisites])
        path = Path(__file__).resolve().parent.parent / 'migrations/versions/0038_risk_assessments.py'
        spec = importlib.util.spec_from_file_location('risk_assessments_migration', path)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        self.assertEqual('0037_gate_overrides', migration.down_revision)
        with engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                path = Path(__file__).resolve().parent.parent / 'migrations/versions/0041_strategic_risk_domains.py'
                spec = importlib.util.spec_from_file_location('strategic_risk_domains_migration', path)
                domains = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(domains)
                self.assertEqual('0040_risk_mitigation_outcomes', domains.down_revision)
                domains.upgrade()
        expected, actual = inspect(self.engine), inspect(engine)
        for table in ('risk_assessment_policies', 'risk_assessment_items', 'risk_assessment_reviews'):
            with self.subTest(table=table):
                self.assertEqual({(row['name'], row['nullable']) for row in expected.get_columns(table)},
                                 {(row['name'], row['nullable']) for row in actual.get_columns(table)})
                self.assertEqual({(row['name'], tuple(row['column_names'])) for row in expected.get_indexes(table)},
                                 {(row['name'], tuple(row['column_names'])) for row in actual.get_indexes(table)})
                self.assertEqual({(row['name'], tuple(row['column_names'])) for row in expected.get_unique_constraints(table)},
                                 {(row['name'], tuple(row['column_names'])) for row in actual.get_unique_constraints(table)})
                self.assertEqual({row['name'] for row in expected.get_check_constraints(table)},
                                 {row['name'] for row in actual.get_check_constraints(table)})
                def foreign_keys(inspector):
                    return {(tuple(row['constrained_columns']), row['referred_table'],
                             tuple(row['referred_columns']), row.get('options', {}).get('ondelete'))
                            for row in inspector.get_foreign_keys(table)}
                self.assertEqual(foreign_keys(expected), foreign_keys(actual))


if __name__ == '__main__':
    unittest.main()
