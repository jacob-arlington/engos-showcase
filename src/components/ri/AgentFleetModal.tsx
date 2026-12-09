import React, { useEffect, useState } from 'react';
import {
  Activity, AlertTriangle, Bot, CheckCircle2, Clock, RefreshCw, ShieldCheck, X,
} from 'lucide-react';
import { ApiError } from '../../api/client';
import { getAgentTasks, type AgentTask, type AgentTaskResponse, type AgentTaskScope } from '../../api/agentTasks';
import './AgentFleetModal.css';

export type FleetTab = 'sessions' | 'history' | 'policies';

interface AgentFleetModalProps {
  initialTab?: FleetTab;
  scope: AgentTaskScope;
  onClose: () => void;
}

type HistoryFilter = 'all' | 'completed' | 'failed';

const taskLabel = (task: AgentTask) => task.task_type === 'ri_analysis' ? 'RI analysis' : task.task_type === 'meeting_extraction' ? 'Meeting extraction' : 'Automation generation';

const formatTime = (value: string | null) => {
  if (!value) return 'N/A';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'N/A' : date.toLocaleString();
};

const formatDuration = (value: number | null) => {
  if (value === null || !Number.isFinite(value)) return 'N/A';
  if (value < 1000) return `${Math.max(0, Math.round(value))} ms`;
  const seconds = value / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = seconds / 60;
  return `${minutes.toFixed(1)} min`;
};

export const AgentFleetModal: React.FC<AgentFleetModalProps> = ({ initialTab = 'sessions', scope, onClose }) => {
  const [activeTab, setActiveTab] = useState<FleetTab>(initialTab);
  const [historyFilter, setHistoryFilter] = useState<HistoryFilter>('all');
  const [data, setData] = useState<AgentTaskResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshRevision, setRefreshRevision] = useState(0);

  useEffect(() => {
    if (!scope.workspaceId && !scope.projectId) {
      setData(null);
      setError('Select an authorized project or workspace to view persisted EngOS task activity.');
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    const load = () => {
      void getAgentTasks(scope, controller.signal).then((response) => {
        if (controller.signal.aborted) return;
        setData(response);
        setError(null);
        setLoading(false);
      }).catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(reason instanceof ApiError ? reason.message : 'EngOS task telemetry is unavailable.');
        setLoading(false);
      });
    };

    setLoading(data === null);
    load();
    const timer = window.setInterval(load, 10_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [scope.workspaceId, scope.projectId, refreshRevision]);

  const summary = data?.summary;
  const activeTasks = data?.tasks.filter((task) => task.status === 'queued' || task.status === 'running') ?? [];
  const historyTasks = (data?.tasks ?? []).filter((task) => task.status === 'completed' || task.status === 'failed');
  const filteredHistory = historyFilter === 'all'
    ? historyTasks
    : historyTasks.filter((task) => task.status === historyFilter);

  return (
    <div className="afm-overlay" onClick={onClose}>
      <div className="afm-shell" onClick={(event) => event.stopPropagation()}>
        <div className="afm-head">
          <div className="afm-head-left">
            <Bot size={18} className="afm-head-icon" />
            <span>EngOS AI Task Activity</span>
          </div>
          <div className="afm-head-actions">
            <button className="afm-close afm-refresh" aria-label="Refresh task activity" title="Refresh" onClick={() => setRefreshRevision((value) => value + 1)}>
              <RefreshCw size={14} />
            </button>
            <button className="afm-close" aria-label="Close" onClick={onClose}><X size={16} /></button>
          </div>
        </div>

        <div className="afm-tabs">
          <button className={activeTab === 'sessions' ? 'active' : ''} onClick={() => setActiveTab('sessions')}>
            <Activity size={13} /> Active Tasks
          </button>
          <button className={activeTab === 'history' ? 'active' : ''} onClick={() => setActiveTab('history')}>
            <Clock size={13} /> Task History
          </button>
          <button className={activeTab === 'policies' ? 'active' : ''} onClick={() => setActiveTab('policies')}>
            <ShieldCheck size={13} /> Policies
          </button>
        </div>

        <div className="afm-body">
          {error && <div className="afm-notice" role="alert"><AlertTriangle size={15} />{error}</div>}
          {loading && !data && <div className="afm-empty" role="status">Loading persisted EngOS task activity…</div>}

          {activeTab === 'sessions' && (
            <div className="afm-sessions">
              <div className="afm-scope-note">Persisted RI analysis and automation-generation worker tasks for the selected scope. External agent inventory is not connected.</div>
              <div className="afm-stats-row">
                <div className="afm-stat"><div className="afm-stat-val">{summary?.running ?? 'N/A'}</div><div className="afm-stat-lbl">Running</div></div>
                <div className="afm-stat"><div className="afm-stat-val">{summary?.queued ?? 'N/A'}</div><div className="afm-stat-lbl">Queued</div></div>
                <div className="afm-stat"><div className="afm-stat-val">{summary?.tracked ?? 'N/A'}</div><div className="afm-stat-lbl">Tracked Runs</div></div>
                <div className="afm-stat"><div className="afm-stat-val accent-red">{summary?.failed ?? 'N/A'}</div><div className="afm-stat-lbl">Failed</div></div>
              </div>

              <div className="afm-table-wrap">
                <table className="afm-table">
                  <thead><tr><th>EngOS task</th><th>Project</th><th>Status</th><th>Queued</th><th>Started</th><th>Worker time</th></tr></thead>
                  <tbody>
                    {activeTasks.map((task) => (
                      <tr key={task.id}>
                        <td><div className="afm-cell-name">{taskLabel(task)}</div><div className="afm-cell-meta">First-party EngOS workflow</div></td>
                        <td>{task.project_name}</td>
                        <td><span className={`afm-badge ${task.status}`}>{task.status}</span></td>
                        <td>{formatTime(task.queued_at)}</td>
                        <td>{formatTime(task.started_at)}</td>
                        <td>{formatDuration(task.duration_ms)}</td>
                      </tr>
                    ))}
                    {!loading && !error && activeTasks.length === 0 && (
                      <tr><td colSpan={6} className="afm-empty-cell">No queued or running EngOS AI tasks are recorded for this scope.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {activeTab === 'history' && (
            <div className="afm-history">
              <div className="afm-scope-note">History begins when persisted task telemetry was enabled; older worker activity is not reconstructed.</div>
              <div className="afm-stats-row">
                <div className="afm-stat"><div className="afm-stat-val accent-green">{summary?.completed ?? 'N/A'}</div><div className="afm-stat-lbl">Completed</div></div>
                <div className="afm-stat"><div className="afm-stat-val accent-red">{summary?.failed ?? 'N/A'}</div><div className="afm-stat-lbl">Failed</div></div>
                <div className="afm-stat"><div className="afm-stat-val">{summary?.tracked ?? 'N/A'}</div><div className="afm-stat-lbl">Tracked Runs</div></div>
                <div className="afm-stat"><div className="afm-stat-val">{formatDuration(summary?.median_duration_ms ?? null)}</div><div className="afm-stat-lbl">Median Worker Time</div></div>
              </div>

              <div className="afm-filters">
                {(['all', 'completed', 'failed'] as const).map((filter) => (
                  <button key={filter} className={historyFilter === filter ? 'active' : ''} onClick={() => setHistoryFilter(filter)}>
                    {filter === 'all' ? 'All' : filter === 'completed' ? 'Completed' : 'Failed'}
                  </button>
                ))}
              </div>

              <div className="afm-history-list">
                {filteredHistory.map((task) => (
                  <div key={task.id} className="afm-history-item">
                    <div className="afm-history-avatar">{task.status === 'completed' ? <CheckCircle2 size={16} /> : <AlertTriangle size={16} />}</div>
                    <div className="afm-history-info">
                      <div className="afm-history-top">
                        <span className="afm-history-agent">{taskLabel(task)}</span>
                        <span className={`afm-history-status ${task.status}`}>{task.status}</span>
                      </div>
                      <div className="afm-history-brief">{task.project_name}</div>
                      <div className="afm-history-meta">
                        <span><Clock size={10} /> Finished {formatTime(task.completed_at)}</span>
                        <span>Worker time {formatDuration(task.duration_ms)}</span>
                      </div>
                    </div>
                  </div>
                ))}
                {!loading && !error && filteredHistory.length === 0 && (
                  <div className="afm-empty">No matching completed or failed task runs are recorded.</div>
                )}
              </div>
            </div>
          )}

          {activeTab === 'policies' && (
            <div className="afm-policies">
              <div className="afm-notice afm-notice-info"><ShieldCheck size={16} />
                <div><strong>Policy inventory is not connected</strong><p>EngOS does not currently persist agent authorization policies, spending limits, directory permissions, or policy audit history. No policy records or edit controls are shown here.</p></div>
              </div>
              <div className="afm-policy-unavailable">Policy status: N/A</div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
