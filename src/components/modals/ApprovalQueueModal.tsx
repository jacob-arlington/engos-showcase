import React, { useState } from 'react';
import { ListChecks, CheckCircle, Clock } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';

export interface ApprovalItem {
  id: string;
  title: string;
  project: string;
  origin: 'AI-generated' | 'manual' | string;
  status: 'draft' | 'stale' | 'pending' | string;
  quality: number;       // LLM-as-Judge score out of 5
  generated: string;     // relative time
}

interface ApprovalQueueModalProps {
  onClose: () => void;
  initialTab?: 'pending' | 'approved';
  items?: ApprovalItem[];
  stats?: {
    pending?: number;
    drafts?: number;
    stale?: number;
    avgQuality?: number;
  };
}

const defaultItems: ApprovalItem[] = [
  { id: 'TC-1281', title: 'Token approval flow',          project: 'FlowLine',         origin: 'AI-generated', status: 'draft', quality: 4.9, generated: '2h ago'  },
  { id: 'TC-1192', title: 'Checkout schema validation',   project: 'InsightEdge',         origin: 'AI-generated', status: 'draft', quality: 4.8, generated: '3h ago'  },
  { id: 'TC-1190', title: 'Multi-currency rounding',      project: 'FlowLine',         origin: 'AI-generated', status: 'draft', quality: 4.6, generated: '5h ago'  },
  { id: 'TC-1188', title: 'Candidate shortlist ranking',  project: 'SQ Talent Portal', origin: 'AI-generated', status: 'draft', quality: 4.4, generated: '6h ago'  },
  { id: 'TC-9021', title: 'Stale field removal',          project: 'InsightEdge',         origin: 'manual',       status: 'stale', quality: 3.9, generated: '1d ago'  },
];

const approvedItems: ApprovalItem[] = [
  { id: 'TC-1275', title: 'Session timeout enforcement',  project: 'InsightEdge',  origin: 'AI-generated', status: 'pending', quality: 4.9, generated: 'Approved 1h ago' },
  { id: 'TC-1270', title: 'FX rate lock window',          project: 'FlowLine',  origin: 'AI-generated', status: 'pending', quality: 4.7, generated: 'Approved 4h ago' },
  { id: 'TC-1262', title: 'Workspace archival warning',   project: 'WorkNest',   origin: 'manual',       status: 'pending', quality: 4.5, generated: 'Approved 1d ago' },
];

const matchesProject = (itemProj: string, currentProj: string) => {
  if (currentProj === 'All Projects') return true;
  const p1 = itemProj.toLowerCase().replace(' engine', '').trim();
  const p2 = currentProj.toLowerCase().replace(' engine', '').trim();
  return p1 === p2;
};

export const ApprovalQueueModal: React.FC<ApprovalQueueModalProps> = ({
  onClose,
  initialTab = 'pending',
  items = defaultItems,
  stats = {},
}) => {
  const [tab, setTab] = useState(initialTab);
  const [approved, setApproved] = useState<Set<string>>(new Set());
  const { currentProject } = useAppStore();

  const filteredItems = items.filter(i => matchesProject(i.project, currentProject));
  const filteredApprovedItems = approvedItems.filter(i => matchesProject(i.project, currentProject));

  const pending = filteredItems.filter((i) => !approved.has(i.id));

  const {
    pending: pendingCount = pending.length,
    drafts = filteredItems.filter((i) => i.status === 'draft').length,
    stale = filteredItems.filter((i) => i.status === 'stale').length,
    avgQuality = filteredItems.length > 0
      ? Math.round((filteredItems.reduce((n, i) => n + i.quality, 0) / filteredItems.length) * 10) / 10
      : 0,
  } = stats;

  const approve = (id: string) => setApproved((prev) => new Set([...prev, id]));
  const approveAll = () => setApproved(new Set(filteredItems.map((i) => i.id)));

  return (
    <ModalShell
      title="My Approval Queue"
      icon={<ListChecks size={16} />}
      tabs={[
        { id: 'pending',  label: `Pending${pending.length ? ` (${pending.length})` : ''}`, icon: <Clock size={13} /> },
        { id: 'approved', label: 'Approved', icon: <CheckCircle size={13} /> },
      ]}
      activeTab={tab}
      onTabChange={t => setTab(t as typeof tab)}
      onClose={onClose}
    >
      {tab === 'pending' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Pending</div><div className="dm-stat-val" style={{ color: pending.length ? 'var(--amber)' : 'var(--green)' }}>{approved.size ? pending.length : pendingCount}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Drafts</div><div className="dm-stat-val">{drafts}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Stale</div><div className="dm-stat-val" style={{ color: 'var(--red)' }}>{stale}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Avg Quality</div><div className="dm-stat-val" style={{ color: 'var(--green)' }}>{avgQuality} ★</div></div>
          </div>

          {pending.length > 0 && (
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: '12px' }}>
              <button className="low-btn" style={{ padding: '7px 14px', fontSize: '0.75rem', display: 'flex', alignItems: 'center', gap: '6px' }} onClick={approveAll}>
                <CheckCircle size={13} /> Approve All
              </button>
            </div>
          )}

          {pending.length === 0 ? (
            <div className="dm-empty" style={{ paddingTop: '32px' }}>
              <CheckCircle size={28} style={{ margin: '0 auto 12px', display: 'block', color: 'var(--green)' }} />
              Queue clear — all test cases approved.
            </div>
          ) : (
            <div className="dm-card-list">
              {pending.map((i) => (
                <div key={i.id} className="dm-card">
                  <div className="dm-card-head">
                    <div>
                      <div className="dm-card-title" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <span style={{ fontFamily: 'monospace', color: 'var(--blue)', fontSize: '0.75rem' }}>{i.id}</span>
                        {i.title}
                      </div>
                      <div className="dm-card-sub" style={{ marginTop: '4px', display: 'flex', gap: '8px' }}>
                        <span>{i.project}</span>
                        <span>·</span>
                        <span>{i.origin}</span>
                        <span>·</span>
                        <span>{i.generated}</span>
                        <span>·</span>
                        <span style={{ color: i.quality >= 4.5 ? 'var(--green)' : 'var(--amber)' }}>{i.quality} ★</span>
                      </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
                      <span className={`dm-pill ${i.status === 'stale' ? 'red' : 'amber'}`} style={{ fontSize: '0.625rem' }}>{i.status}</span>
                      <button className="low-btn" style={{ padding: '4px 12px', fontSize: '0.6875rem', display: 'flex', alignItems: 'center', gap: '4px' }} onClick={() => approve(i.id)}>
                        <CheckCircle size={11} /> Approve
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {tab === 'approved' && (
        <>
          <div className="dm-stats-row" style={{ gridTemplateColumns: 'repeat(3, 1fr)' }}>
            <div className="dm-stat"><div className="dm-stat-label">Approved This Session</div><div className="dm-stat-val" style={{ color: 'var(--green)' }}>{approved.size}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Approved Today</div><div className="dm-stat-val">{filteredApprovedItems.length + approved.size}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Pushed to Pipeline</div><div className="dm-stat-val">{filteredApprovedItems.length}</div></div>
          </div>
          <table className="dm-table">
            <thead><tr><th>ID</th><th>Test</th><th>Project</th><th>Quality</th><th>Status</th></tr></thead>
            <tbody>
              {[...filteredItems.filter((i) => approved.has(i.id)), ...filteredApprovedItems].map((i) => (
                <tr key={i.id}>
                  <td style={{ fontWeight: 600 }}>{i.id}</td>
                  <td>{i.title}</td>
                  <td>{i.project}</td>
                  <td style={{ color: 'var(--green)' }}>{i.quality} ★</td>
                  <td><span className="dm-pill green">approved</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </ModalShell>
  );
};
