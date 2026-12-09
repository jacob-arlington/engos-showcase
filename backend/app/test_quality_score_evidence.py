"""Only complete, selected, current GitHub CI evidence is used in a score."""
from datetime import datetime, timedelta, timezone
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (User, Workspace, Project, IntegrationConnection, IntegrationResource,
                        IntegrationSyncRun, SourceRecord)
from app.quality_score_evidence import quality_score_evidence


class QualityScoreEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        self.addCleanup(self.engine.dispose)
        names=['users','workspaces','projects','integration_connections','integration_resources','integration_sync_runs','source_records']
        Base.metadata.create_all(self.engine,tables=[Base.metadata.tables[name] for name in names])
        self.db=Session(self.engine);self.addCleanup(self.db.close)
        self.now=datetime.now(timezone.utc)
        self.db.add_all([User(id='u',subject='u',display_name='Test'),Workspace(id='w',name='Test',slug='test')]);self.db.flush()
        self.db.add(Project(id='p',workspace_id='w',name='Project',slug='p'));self.db.flush()
        self.db.add(IntegrationConnection(id='c',workspace_id='w',project_id='p',created_by='u',provider='github',
            external_account_id='fixture',auth_type='test',credential_ciphertext='',status='connected'));self.db.flush()
        self.db.add(IntegrationResource(id='repo',connection_id='c',resource_type='repository',external_id='test/repo',name='Repo',selected=True))
        self.db.add(IntegrationSyncRun(id='sync',connection_id='c',status='completed',started_at=self.now-timedelta(minutes=2),completed_at=self.now));self.db.flush()
        def row(id,kind,payload,updated=None):
            return SourceRecord(id=id,workspace_id='w',project_id='p',connection_id='c',resource_id='repo',object_type=kind,
                external_id=id,title=id,payload=payload,source_updated_at=updated or self.now-timedelta(minutes=1),ingested_at=self.now)
        self.db.add_all([row('junit-marker','github_junit_sync',{'status':'completed','test_run_ids':['run']}),
            row('run','test_result',{'source':'github_actions','state':'completed','summary_complete':True,'tests':10,'passed':8,'failures':2,'errors':0,'skipped':0}),
            row('coverage-marker','github_coverage_sync',{'status':'completed','coverage_ids':['coverage']}),
            row('coverage','coverage_report',{'source':'github_actions_coverage','status':'completed','run_attempt':'1',
                'run_id':'11','commit_sha':'a'*40,'covered_lines':75,'total_lines':100})])
        self.db.commit();self.project=self.db.get(Project,'p')

    def test_observations_are_derived_from_both_validated_reports(self):
        evidence,fingerprint,error=quality_score_evidence(self.db,self.project)
        self.assertIsNone(error);self.assertEqual(64,len(fingerprint))
        self.assertEqual(80,evidence['quality_trend']['value']);self.assertEqual(75,evidence['test_coverage']['value'])
        self.assertTrue(all(item['complete'] for item in evidence.values()))

    def test_incomplete_missing_unselected_or_failed_evidence_is_unavailable(self):
        for kind in ['incomplete_junit','missing_coverage','unselected','failed_sync','multiple_repositories']:
            with self.subTest(kind=kind):
                if kind=='incomplete_junit':self.db.get(SourceRecord,'junit-marker').payload={'status':'incomplete','test_run_ids':['run']}
                if kind=='missing_coverage':self.db.delete(self.db.get(SourceRecord,'coverage'))
                if kind=='unselected':self.db.get(IntegrationResource,'repo').selected=False
                if kind=='failed_sync':self.db.get(IntegrationSyncRun,'sync').status='failed'
                if kind=='multiple_repositories':self.db.add(IntegrationResource(id='repo2',connection_id='c',resource_type='repository',external_id='test/other',name='Other',selected=True))
                self.db.flush();observations,fingerprint,error=quality_score_evidence(self.db,self.project)
                self.assertEqual({},observations);self.assertEqual('',fingerprint);self.assertTrue(error)
                self.db.rollback()

    def test_changed_import_or_report_changes_the_fingerprint(self):
        before=quality_score_evidence(self.db,self.project)[1]
        report=self.db.get(SourceRecord,'coverage');report.payload={**report.payload,'covered_lines':80};self.db.flush()
        self.assertNotEqual(before,quality_score_evidence(self.db,self.project)[1])

    def test_reimporting_unchanged_reports_keeps_the_same_fingerprint(self):
        before=quality_score_evidence(self.db,self.project)[1]
        newer=self.now+timedelta(seconds=3)
        self.db.add(IntegrationSyncRun(id='sync-new',connection_id='c',status='completed',
            started_at=newer-timedelta(seconds=1),completed_at=newer))
        for row in self.db.query(SourceRecord).all():
            row.ingested_at=newer
        self.db.flush()
        evidence,after,error=quality_score_evidence(self.db,self.project)
        self.assertIsNone(error);self.assertTrue(evidence);self.assertEqual(before,after)


if __name__=='__main__':unittest.main()
