import React, { useState } from 'react';
import { Bug, ListFilter } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import { trustedWorkItemUrl } from '../ui/trustedWorkItemUrl';

export interface DefectItem {
  id: string;
  title: string;
  status: string;
  project: string;
  priority?: string;
  source?: string;
  source_record_id: string;
  project_id: string;
  workspace_id: string;
  url: string | null;
}

interface DefectModalProps {
  onClose: () => void;
  initialTab?: 'defects' | 'triage';
  defects?: DefectItem[];
  metricValue?: string;
  description?: string;
  scopeName?: string;
  projectId: string | null;
  workspaceId: string | null;
}

const stateTone = (status: string) => {
  const value = status.trim().toLowerCase();
  if (value === 'in progress' || value === 'active' || value === 'doing') return 'amber';
  if (value.includes('open') || value === 'new' || value === 'to do') return 'red';
  return 'blue';
};

export const DefectModal: React.FC<DefectModalProps> = ({
  onClose,
  initialTab = 'defects',
  defects,
  metricValue = 'N/A',
  description = 'No live defect data is available for this selection.',
  scopeName = 'Selected scope',
  projectId,
  workspaceId,
}) => {
  const [tab, setTab] = useState(initialTab);
  const count = /^\d+$/.test(metricValue) ? Number(metricValue) : null;
  const ids = new Set<string>();
  const inventoryComplete = !!workspaceId && count !== null && Number.isSafeInteger(count) && Array.isArray(defects) && defects.length === count && defects.every(defect => {
    if (!defect || typeof defect.source_record_id !== 'string' || !defect.source_record_id || ids.has(defect.source_record_id)
      || typeof defect.project_id !== 'string' || !defect.project_id || defect.workspace_id !== workspaceId
      || (projectId && defect.project_id !== projectId) || typeof defect.id !== 'string' || typeof defect.title !== 'string'
      || typeof defect.project !== 'string' || typeof defect.status !== 'string' || typeof defect.source !== 'string'
      || (defect.url !== null && typeof defect.url !== 'string')) return false;
    ids.add(defect.source_record_id);
    return true;
  });
  const visibleDefects = inventoryComplete ? defects : [];
  const inProgressCount = visibleDefects.filter((defect) => {
    const state = defect.status.trim().toLowerCase();
    return state === 'in progress' || state === 'active' || state === 'doing';
  }).length;
  const projectCounts = new Map<string, {name: string; count: number}>();
  const stateCounts = new Map<string, number>();
  visibleDefects.forEach((defect) => {
    const existing = projectCounts.get(defect.project_id);
    projectCounts.set(defect.project_id, {name: defect.project, count: (existing?.count ?? 0) + 1});
    stateCounts.set(defect.status, (stateCounts.get(defect.status) ?? 0) + 1);
  });

  return (
    <ModalShell
      title="Defect Management"
      icon={<Bug size={16} />}
      tabs={[
        { id: 'defects', label: 'Defects', icon: <Bug size={13} /> },
        { id: 'triage', label: 'Triage', icon: <ListFilter size={13} /> },
      ]}
      activeTab={tab}
      onTabChange={(nextTab) => setTab(nextTab as typeof tab)}
      onClose={onClose}
      dialogLabel="Defect Management"
    >
      <p>{scopeName} · current selected-source defect inventory</p>
      {!inventoryComplete && <p role="status">{count === null ? description : 'Defect details are incomplete or do not match the selected scope. Refresh the selected source before relying on a breakdown.'}</p>}
      <p>Counts cover selected project sources. The recognized active-state count uses source states named in progress, active or doing; it is not a severity or triage decision.</p>
      {tab === 'defects' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Open defects</div><div className="dm-stat-val">{inventoryComplete ? metricValue : 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Recognized active states</div><div className="dm-stat-val">{inventoryComplete ? inProgressCount : 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Projects represented</div><div className="dm-stat-val">{inventoryComplete ? projectCounts.size : 'N/A'}</div></div>
          </div>
          <table className="dm-table">
            <thead><tr><th>ID</th><th>Title</th><th>Project</th><th>State</th><th>Source priority</th><th>Source</th></tr></thead>
            <tbody>
              {visibleDefects.length > 0 ? visibleDefects.map((defect) => {
                const url = trustedWorkItemUrl({key:defect.id, provider:defect.source ?? '', url:defect.url});
                return <tr key={defect.source_record_id}>
                  <td style={{ fontWeight: 600 }}>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{defect.id}</a> : <>{defect.id}<div className="tiny">Provider link unavailable</div></>}</td>
                  <td>{defect.title}</td>
                  <td>{defect.project}</td>
                  <td><span className={`dm-pill ${stateTone(defect.status)}`}>{defect.status}</span></td>
                  <td>{defect.priority || 'N/A'}</td>
                  <td>{defect.source || 'N/A'}</td>
                </tr>;
              }) : (
                <tr><td colSpan={6}>{inventoryComplete ? 'No open defects were present in the latest complete source inventory.' : 'Defect rows are unavailable.'}</td></tr>
              )}
            </tbody>
          </table>
        </>
      )}
      {tab === 'triage' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Open defects</div><div className="dm-stat-val">{inventoryComplete ? metricValue : 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Recognized active states</div><div className="dm-stat-val">{inventoryComplete ? inProgressCount : 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Current source states</div><div className="dm-stat-val">{inventoryComplete ? stateCounts.size : 'N/A'}</div></div>
          </div>
          <div className="dm-section-title">By Source State</div>
          <div className="dm-card-list">
            {stateCounts.size > 0 ? [...stateCounts.entries()].sort(([left], [right]) => left.localeCompare(right)).map(([status, count]) => (
              <div key={status} className="dm-card">
                <div className="dm-card-head">
                  <div className="dm-card-title">{status}</div>
                  <span className={`dm-pill ${stateTone(status)}`}>{count}</span>
                </div>
              </div>
            )) : <div className="dm-card">{inventoryComplete ? 'No open defects to review.' : 'Source-state breakdown unavailable.'}</div>}
          </div>
          <div className="dm-section-title" style={{ marginTop: '14px' }}>By Project</div>
          <div className="dm-card-list">
            {projectCounts.size > 0 ? [...projectCounts.entries()].sort(([, left], [, right]) => left.name.localeCompare(right.name)).map(([projectId, project]) => (
              <div key={projectId} className="dm-card">
                <div className="dm-card-head">
                  <div className="dm-card-title">{project.name}{[...projectCounts.values()].filter(item => item.name === project.name).length > 1 ? ` (${projectId})` : ''}</div>
                  <span className="dm-pill amber">{project.count} open</span>
                </div>
              </div>
            )) : <div className="dm-card">{inventoryComplete ? 'No open defects to review.' : 'Project breakdown unavailable.'}</div>}
          </div>
        </>
      )}
    </ModalShell>
  );
};
