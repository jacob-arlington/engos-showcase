import React, { useState } from 'react';
import { RotateCw, ListChecks, Play, CheckCircle } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { trustedWorkItemUrl } from '../ui/trustedWorkItemUrl';

export interface TestItem {
  id: string;
  title: string;
  project: string;
  status: 'draft' | 'stale' | 'active' | string;
  priority?: 'high' | 'medium' | 'low';
  source_record_id?: string;
  provider?: string;
  url?: string | null;
}

export interface PipelineItem {
  name: string;
  status: 'running' | 'idle' | string;
  passRate: number;
  duration: string;
  lastRun: string;
}

export interface CoverageProject {
  name: string;
  rate: number;
}

interface QATestModalProps {
  onClose: () => void;
  initialTab?: 'coverage' | 'queue' | 'pipeline';
  tests?: TestItem[];
  pipelines?: PipelineItem[];
  coverageProjects?: CoverageProject[];
  stats?: {
    coverageValue?: string;
    coverageLabel?: string;
    assignedCases?: string;
    pipelineRuns?: string;
  };
}

const matchesProject = (itemProj: string, currentProj: string) => {
  if (currentProj === 'All Projects') return true;
  const p1 = itemProj.toLowerCase().replace(' engine', '').trim();
  const p2 = currentProj.toLowerCase().replace(' engine', '').trim();
  return p1 === p2;
};

export const QATestModal: React.FC<QATestModalProps> = ({
  onClose,
  initialTab = 'coverage',
  tests = [],
  pipelines = [],
  coverageProjects = [],
  stats = {},
}) => {
  const [tab, setTab] = useState(initialTab);
  const { currentProject, currentProjectId } = useAppStore();
  const { active, dialogRef } = useScopedDialog(currentProjectId, onClose);

  // The API has already selected and validated rows by project and workspace ID.
  const filteredTests = tests;
  
  const filteredPipelines = pipelines.filter(p => {
    if (currentProject === 'All Projects') return true;
    const nameLower = p.name.toLowerCase();
    const projLower = currentProject.toLowerCase().replace(' engine', '').trim();
    return nameLower.includes(projLower);
  });

  const filteredCoverageProjects = coverageProjects.filter(p => matchesProject(p.name, currentProject));

  const coverageValue = stats.coverageValue?.trim() || 'N/A';
  const coverageLabel = stats.coverageLabel?.trim() || 'mapped coverage';
  const assignedCases = stats.assignedCases?.trim() || 'N/A';
  const pipelineRuns = stats.pipelineRuns?.trim() || 'N/A';

  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Test coverage and assigned cases" tabIndex={-1} data-api-live-action="true" style={{position: 'fixed', inset: 0, zIndex: 1000}}>
    <ModalShell
      title="Test Coverage"
      icon={<RotateCw size={16} />}
      tabs={[
        { id: 'coverage', label: 'Coverage', icon: <CheckCircle size={13} /> },
        { id: 'queue', label: 'Queue', icon: <ListChecks size={13} /> },
        { id: 'pipeline', label: 'Pipeline', icon: <Play size={13} /> },
      ]}
      activeTab={tab}
      onTabChange={t => setTab(t as typeof tab)}
      onClose={onClose}
    >
      {tab === 'coverage' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">{coverageLabel}</div><div className="dm-stat-val">{coverageValue}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Open assigned cases</div><div className="dm-stat-val">{assignedCases}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Coverage sources</div><div className="dm-stat-val">{coverageProjects.length || 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Pipeline runs</div><div className="dm-stat-val">{pipelineRuns}</div></div>
          </div>
          <div className="dm-section-title">Coverage by Project</div>
          {filteredCoverageProjects.length > 0 ? <div className="dm-card-list">
            {filteredCoverageProjects.map((p) => (
              <div key={p.name} className="dm-card">
                <div className="dm-card-head">
                  <div className="dm-card-title">{p.name}</div>
                  <span className={`dm-pill ${p.rate >= 90 ? 'green' : p.rate >= 70 ? 'amber' : 'red'}`}>{p.rate}%</span>
                </div>
                <div className="dm-progress"><div className="dm-progress-fill" style={{ width: `${p.rate}%`, background: p.rate >= 90 ? 'var(--green)' : p.rate >= 70 ? 'var(--amber)' : 'var(--red)' }} /></div>
              </div>
            ))}
          </div> : <div className="dm-section-title">N/A · the API returned no project-level coverage breakdown.</div>}
        </>
      )}
      {tab === 'queue' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Open assigned cases</div><div className="dm-stat-val">{assignedCases}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Cases returned by API</div><div className="dm-stat-val">{assignedCases.startsWith('N/A') ? 'N/A' : filteredTests.length}</div></div>
          </div>
          <table className="dm-table">
            <thead><tr><th>ID</th><th>Test</th><th>Project</th><th>Status</th></tr></thead>
            <tbody>
              {filteredTests.length > 0 ? filteredTests.map((t) => {
                const url = trustedWorkItemUrl({key:t.id, provider:t.provider ?? '', url:t.url ?? null});
                return <tr key={t.source_record_id || t.id}>
                  <td style={{ fontWeight: 600 }}>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{t.id}</a> : <>{t.id}<div className="tiny">Provider link unavailable</div></>}</td>
                  <td>{t.title}</td>
                  <td>{t.project}</td>
                  <td><span className="dm-pill">{t.status}</span></td>
                </tr>;
              }) : <tr><td colSpan={4}>{assignedCases === '0' ? 'No open test cases are assigned to your account.' : 'N/A · test case rows are unavailable.'}</td></tr>}
            </tbody>
          </table>
        </>
      )}
      {tab === 'pipeline' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Pipeline runs</div><div className="dm-stat-val">{pipelineRuns}</div></div>
          </div>
          <div className="dm-section-title">Active Pipeline Runs</div>
          {filteredPipelines.length > 0 ? <div className="dm-card-list">
            {filteredPipelines.map((p) => (
              <div key={p.name} className="dm-card">
                <div className="dm-card-head">
                  <div><div className="dm-card-title">{p.name}</div><div className="dm-card-sub">Last run {p.lastRun} · {p.duration}</div></div>
                  <span className={`dm-pill ${p.status === 'running' ? 'green' : 'blue'}`}>{p.status}</span>
                </div>
                <div className="dm-line-item"><span>Pass Rate</span><span>{p.passRate}%</span></div>
                <div className="dm-progress"><div className="dm-progress-fill" style={{ width: `${p.passRate}%`, background: p.passRate >= 90 ? 'var(--green)' : 'var(--amber)' }} /></div>
              </div>
            ))}
          </div> : <div className="dm-section-title">N/A · individual pipeline run details are not available from the API.</div>}
        </>
      )}
    </ModalShell>
  </section>;
};
