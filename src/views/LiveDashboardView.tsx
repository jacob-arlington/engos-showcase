import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, ArrowUpRight, CheckCircle2, CircleAlert, RefreshCw } from 'lucide-react';
import { apiRequest } from '../api/client';
import { getRISessions, type RISessionSummary } from '../api/riSessions';
import { useAppStore } from '../store';
import './views.css';
import './components.css';

type LoadState<T> = { status: 'loading' } | { status: 'ready'; value: T } | { status: 'error'; message: string };

export const LiveDashboardView: React.FC<{ onRefresh?: () => void }> = ({ onRefresh }) => {
  const { userName, userRole, authSubject, authMode, isAuthenticated, canAccessView, setView, setRiSessionId, currentProjectId, currentWorkspaceId } = useAppStore();
  const [health, setHealth] = useState<LoadState<{ status: string }>>({ status: 'loading' });
  const scope = JSON.stringify([currentProjectId, currentWorkspaceId, userName, userRole, authSubject, authMode, isAuthenticated]);
  const [sessionState, setSessions] = useState<LoadState<RISessionSummary[]> & { scope: string }>({ status: 'loading', scope });
  const sessions: LoadState<RISessionSummary[]> = sessionState.scope === scope ? sessionState : { status: 'loading' };
  const generation = useRef(0);
  const canUseRI = canAccessView('intelligence');

  const load = useCallback(() => {
    const request = ++generation.current;
    setHealth({ status: 'loading' });
    void apiRequest<{ status: string }>('/health')
      .then(value => { if (request === generation.current) setHealth({ status: 'ready', value }); })
      .catch(error => { if (request === generation.current) setHealth({ status: 'error', message: error instanceof Error ? error.message : 'Health check failed.' }); });
    if (canUseRI && currentProjectId && currentWorkspaceId) {
      setSessions({ status: 'loading', scope });
      void getRISessions(currentProjectId, currentWorkspaceId)
        .then(value => { if (request === generation.current) setSessions({ status: 'ready', value, scope }); })
        .catch(error => { if (request === generation.current) setSessions({ status: 'error', scope, message: error instanceof Error ? error.message : 'Could not load RI sessions.' }); });
    } else {
      setSessions({ status: 'ready', value: [], scope });
    }
  }, [canUseRI, currentProjectId, currentWorkspaceId, scope]);

  useEffect(() => { load(); return () => { generation.current++; }; }, [load]);

  const openSession = (sessionId: string) => {
    if (!canUseRI || sessions.status !== 'ready' || !sessions.value.some(item => item.id === sessionId)) return;
    setRiSessionId(sessionId);
    setView('intelligence');
  };

  const apiStatus = health.status === 'loading'
    ? 'Checking…'
    : health.status === 'ready' && health.value.status === 'ok'
      ? 'Available'
      : 'Unavailable';

  return (
    <section className="view">
      <div className="top-actions">
        <span className="tag">{userName ? `Welcome, ${userName}` : userRole}</span>
        <button className="low-btn" onClick={() => { load(); onRefresh?.(); }} aria-label="Refresh live dashboard data"><RefreshCw size={13} /><span className="btn-label">Refresh</span></button>
      </div>

      <div className="section-lbl"><span>Live workspace</span></div>
      <section className="dashboard-grid">
        <article className={`card ${canUseRI ? 'span-4' : 'span-12'}`}>
          <div className="card-head">
            <div><div className="card-title">API &amp; database</div><div className="card-sub">Live health endpoint</div></div>
            {health.status === 'ready' && health.value.status === 'ok'
              ? <CheckCircle2 className="accent-green" size={18} />
              : <Activity className="accent-amber" size={18} />}
          </div>
          <div className="metric-row" style={{ marginTop: 12 }}>
            <div className="metric-main" style={{ fontSize: '1.3rem' }}>{apiStatus}</div>
          </div>
          {health.status === 'error' && <div className="status-line" role="alert">{health.message}</div>}
          {health.status === 'ready' && health.value.status === 'ok' && <div className="tiny" style={{ marginTop: 8 }}>The API answered its database health check.</div>}
        </article>

        {canUseRI && <article className="card span-8">
          <div className="card-head">
            <div><div className="card-title">Requirements Intelligence sessions</div><div className="card-sub">Persisted sessions available to your account</div></div>
            <button className="primary" onClick={() => setView('intelligence')} disabled={!canAccessView('intelligence')}>
              <ArrowUpRight size={13} /><span className="btn-label">Open RI</span>
            </button>
          </div>
          {sessions.status === 'loading' && <div className="tiny" style={{ marginTop: 12 }}>Loading saved sessions…</div>}
          {sessions.status === 'error' && <div className="status-line" role="alert"><CircleAlert size={13} /> {sessions.message}</div>}
          {sessions.status === 'ready' && sessions.value.length === 0 && <div className="tiny" style={{ marginTop: 12 }}>No persisted RI sessions are available yet.</div>}
          {sessions.status === 'ready' && sessions.value.length > 0 && (
            <div style={{ marginTop: 8 }}>
              {sessions.value.slice(0, 5).map(session => (
                <button key={session.id} className="line-item session-row" onClick={() => openSession(session.id)}>
                  <span>{session.project_name} · {session.title}</span>
                  <span>{session.status} · {new Date(session.updated_at).toLocaleString()}</span>
                </button>
              ))}
            </div>
          )}
        </article>}
      </section>

      <div className="section-lbl"><span>Role access</span></div>
      <article className="card">
        <div className="card-title">{userRole}</div>
        <div className="card-sub">Navigation and permissions follow your authenticated role.</div>
        <div className="tiny" style={{ marginTop: 8 }}>Module cards preserve their role-specific layout and show project-scoped API data where supported. Metrics without connected evidence remain N/A.</div>
      </article>
    </section>
  );
};
