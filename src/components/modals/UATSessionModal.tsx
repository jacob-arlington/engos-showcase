import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle, ClipboardCheck, Plus, Users } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { ModalShell } from '../ui/ModalShell';
import './UATSessionModal.css';

type UATExecutionStatus = 'not_started' | 'in_progress' | 'passed' | 'failed' | 'blocked';
type UATDecision = 'approved' | 'rejected';

interface UATAssignment {
  id: string;
  user_id: string;
  display_name: string;
  role: string;
  execution_status: UATExecutionStatus;
  execution_notes: string;
  signoff_decision: UATDecision | null;
  signoff_comment: string;
  signed_off_at: string | null;
  can_execute: boolean;
}

interface UATSession {
  id: string;
  title: string;
  status: 'active' | 'completed' | string;
  due_on: string | null;
  assignment_count: number;
  execution_complete_count: number;
  signoff_count: number;
  can_manage: boolean;
  assignments: UATAssignment[];
}

interface UATMember {
  id: string;
  display_name: string;
  role: string;
}

interface UATMembersResponse {
  can_manage: boolean;
  members: UATMember[];
}

interface UATSessionModalProps {
  projectId?: string;
  initialTab?: 'sessions' | 'create';
  onClose: () => void;
  onChanged?: () => void;
}

type ExecutionDraft = { status: Exclude<UATExecutionStatus, 'not_started'>; notes: string };

const percentComplete = (session: UATSession) => session.assignment_count > 0
  ? Math.round((session.signoff_count / session.assignment_count) * 100)
  : null;

export const UATSessionModal: React.FC<UATSessionModalProps> = ({
  projectId,
  initialTab = 'sessions',
  onClose,
  onChanged,
}) => {
  const [tab, setTab] = useState<'sessions' | 'create'>(initialTab);
  const [sessions, setSessions] = useState<UATSession[]>([]);
  const [members, setMembers] = useState<UATMember[]>([]);
  const [canManage, setCanManage] = useState(false);
  const [loading, setLoading] = useState(Boolean(projectId));
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  const [busyKey, setBusyKey] = useState('');
  const [reloadRevision, setReloadRevision] = useState(0);
  const [title, setTitle] = useState('');
  const [dueOn, setDueOn] = useState('');
  const [assigneeIds, setAssigneeIds] = useState<string[]>([]);
  const [assigneeBySession, setAssigneeBySession] = useState<Record<string, string>>({});
  const [executionDrafts, setExecutionDrafts] = useState<Record<string, ExecutionDraft>>({});
  const [signoffComments, setSignoffComments] = useState<Record<string, string>>({});

  const loadData = useCallback(async (signal?: AbortSignal) => {
    if (!projectId) {
      setSessions([]);
      setMembers([]);
      setCanManage(false);
      setLoading(false);
      return;
    }
    setLoading(true);
    setLoaded(false);
    setError('');
    try {
      const projectPath = `/projects/${encodeURIComponent(projectId)}/uat`;
      const [nextSessions, memberResponse] = await Promise.all([
        apiRequest<UATSession[]>(`${projectPath}/sessions`, { signal }),
        apiRequest<UATMembersResponse>(`${projectPath}/members`, { signal }),
      ]);
      if (signal?.aborted) return;
      setSessions(nextSessions);
      setMembers(memberResponse.members);
      setCanManage(memberResponse.can_manage);
      setLoaded(true);
    } catch (loadError) {
      if (signal?.aborted) return;
      setError(loadError instanceof Error ? loadError.message : 'UAT data could not be loaded.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, [loadData, reloadRevision]);

  const mutate = async (key: string, action: () => Promise<unknown>) => {
    setBusyKey(key);
    setError('');
    try {
      await action();
      setReloadRevision((revision) => revision + 1);
      onChanged?.();
      return true;
    } catch (mutationError) {
      setError(mutationError instanceof Error ? mutationError.message : 'The UAT change could not be saved.');
      return false;
    } finally {
      setBusyKey('');
    }
  };

  const createSession = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!projectId || !title.trim()) return;
    const created = await mutate('create', () => apiRequest<UATSession>(
      `/projects/${encodeURIComponent(projectId)}/uat/sessions`,
      {
        method: 'POST',
        body: JSON.stringify({ title: title.trim(), due_on: dueOn || null, assignee_user_ids: assigneeIds }),
      },
    ));
    if (created) {
      setTitle('');
      setDueOn('');
      setAssigneeIds([]);
      setTab('sessions');
    }
  };

  const addParticipant = (sessionId: string) => {
    const userId = assigneeBySession[sessionId];
    if (!userId) return;
    void mutate(`assign:${sessionId}`, () => apiRequest(
      `/uat/sessions/${encodeURIComponent(sessionId)}/assignments`,
      { method: 'POST', body: JSON.stringify({ user_id: userId }) },
    ));
  };

  const recordExecution = (assignment: UATAssignment) => {
    const draft = executionDrafts[assignment.id];
    const status = draft?.status ?? (assignment.execution_status === 'not_started' ? 'in_progress' : assignment.execution_status);
    void mutate(`execution:${assignment.id}`, () => apiRequest(
      `/uat/assignments/${encodeURIComponent(assignment.id)}/execution`,
      {
        method: 'PATCH',
        body: JSON.stringify({ execution_status: status, notes: draft?.notes ?? assignment.execution_notes }),
      },
    ));
  };

  const recordSignOff = (assignment: UATAssignment, decision: UATDecision) => {
    void mutate(`signoff:${assignment.id}`, () => apiRequest(
      `/uat/assignments/${encodeURIComponent(assignment.id)}/sign-off`,
      {
        method: 'POST',
        body: JSON.stringify({ decision, comment: signoffComments[assignment.id] ?? assignment.signoff_comment }),
      },
    ));
  };

  const activeTab = tab === 'create' && !canManage ? 'sessions' : tab;
  const availableTabs = [
    { id: 'sessions', label: `Sessions${sessions.length ? ` (${sessions.length})` : ''}`, icon: <ClipboardCheck size={13} /> },
    ...(canManage ? [{ id: 'create', label: 'Create session', icon: <Plus size={13} /> }] : []),
  ];

  return (
    <ModalShell
      title="User Acceptance Testing"
      dialogLabel="User Acceptance Testing"
      icon={<Users size={16} />}
      tabs={availableTabs}
      activeTab={activeTab}
      onTabChange={(nextTab) => setTab(nextTab as typeof tab)}
      onClose={onClose}
    >
      {!projectId ? (
        <div className="dm-empty uat-empty">Select a single project to manage its UAT sessions. Workspace-level cards remain aggregated from API data.</div>
      ) : (
        <>
          {error && <div className="uat-error" role="alert">{error}</div>}
          {loading && <div className="dm-empty uat-empty" role="status">Loading persisted UAT sessions…</div>}

          {!loading && activeTab === 'create' && (
            canManage ? (
              <form className="uat-create-form" onSubmit={(event) => void createSession(event)}>
                <div className="dm-section-title">Create a persisted UAT session</div>
                <label className="uat-field">
                  <span>Session title</span>
                  <input className="dm-input" value={title} onChange={(event) => setTitle(event.target.value)} minLength={3} maxLength={240} required placeholder="For example, checkout acceptance" />
                </label>
                <label className="uat-field">
                  <span>Due date <small>(optional)</small></span>
                  <input className="dm-input" type="date" value={dueOn} onChange={(event) => setDueOn(event.target.value)} />
                </label>
                <fieldset className="uat-member-list">
                  <legend>Assign workspace members <small>(optional)</small></legend>
                  {members.map((member) => (
                    <label className="uat-member-option" key={member.id}>
                      <input
                        type="checkbox"
                        checked={assigneeIds.includes(member.id)}
                        onChange={(event) => setAssigneeIds((current) => event.target.checked
                          ? [...current, member.id]
                          : current.filter((id) => id !== member.id))}
                      />
                      <span>{member.display_name}</span>
                      <small>{member.role}</small>
                    </label>
                  ))}
                  {members.length === 0 && <div className="dm-empty">No active workspace members are available to assign.</div>}
                </fieldset>
                <div className="uat-form-footnote">Only active members of this project's workspace can be assigned. Results and sign-offs are recorded by each assigned participant.</div>
                <button className="low-btn uat-primary-action" type="submit" disabled={busyKey === 'create' || title.trim().length < 3}>
                  <Plus size={13} />{busyKey === 'create' ? 'Creating…' : 'Create UAT session'}
                </button>
              </form>
            ) : <div className="dm-empty uat-empty">UAT session management requires the QA Lead or Admin workspace role.</div>
          )}

          {!loading && loaded && activeTab === 'sessions' && (
            <>
              <div className="dm-stats-row">
                <div className="dm-stat"><div className="dm-stat-label">Active sessions</div><div className="dm-stat-val">{sessions.filter((session) => session.status === 'active').length}</div></div>
                <div className="dm-stat"><div className="dm-stat-label">Assigned participants</div><div className="dm-stat-val">{sessions.reduce((count, session) => count + session.assignment_count, 0)}</div></div>
                <div className="dm-stat"><div className="dm-stat-label">Recorded sign-offs</div><div className="dm-stat-val">{sessions.reduce((count, session) => count + session.signoff_count, 0)}</div></div>
              </div>
              {sessions.length === 0 ? (
                <div className="dm-empty uat-empty">No persisted UAT sessions exist for this project yet.</div>
              ) : (
                <div className="uat-session-list">
                  {sessions.map((session) => {
                    const progress = percentComplete(session);
                    const assignedIds = new Set(session.assignments.map((assignment) => assignment.user_id));
                    const candidates = members.filter((member) => !assignedIds.has(member.id));
                    return (
                      <section className="uat-session-card" key={session.id}>
                        <div className="uat-session-card-head">
                          <div>
                            <div className="dm-card-title">{session.title}</div>
                            <div className="dm-card-sub">Due {session.due_on || 'date not set'} · {session.execution_complete_count}/{session.assignment_count} results · {session.signoff_count}/{session.assignment_count} signed off</div>
                          </div>
                          <span className={`dm-pill ${session.status === 'active' ? 'amber' : 'green'}`}>{session.status}</span>
                        </div>
                        {progress !== null && <div className="uat-session-progress" aria-label={`Sign-off progress ${progress}%`}><span style={{ width: `${progress}%` }} /></div>}
                        <div className="uat-assignment-list">
                          {session.assignments.map((assignment) => {
                            const draft = executionDrafts[assignment.id];
                            const executionStatus = draft?.status ?? (assignment.execution_status === 'not_started' ? 'in_progress' : assignment.execution_status);
                            const executionIsTerminal = ['passed', 'failed', 'blocked'].includes(assignment.execution_status);
                            return (
                              <article className="uat-assignment-card" key={assignment.id}>
                                <div className="uat-assignment-head">
                                  <div>
                                    <strong>{assignment.display_name}</strong>
                                    <small>{assignment.role}</small>
                                  </div>
                                  <span className={`dm-pill ${assignment.signoff_decision === 'approved' ? 'green' : assignment.signoff_decision === 'rejected' ? 'red' : assignment.execution_status === 'not_started' ? '' : 'amber'}`}>
                                    {assignment.signoff_decision ?? assignment.execution_status.replace('_', ' ')}
                                  </span>
                                </div>
                                {assignment.can_execute && (
                                  <div className="uat-participant-actions">
                                    <label className="uat-field">
                                      <span>Result</span>
                                      <select className="dm-input" value={executionStatus} onChange={(event) => setExecutionDrafts((current) => ({
                                        ...current,
                                        [assignment.id]: { status: event.target.value as ExecutionDraft['status'], notes: current[assignment.id]?.notes ?? assignment.execution_notes },
                                      }))}>
                                        <option value="in_progress">In progress</option>
                                        <option value="passed">Passed</option>
                                        <option value="failed">Failed</option>
                                        <option value="blocked">Blocked</option>
                                      </select>
                                    </label>
                                    <label className="uat-field">
                                      <span>Execution notes</span>
                                      <textarea className="dm-input uat-textarea" value={draft?.notes ?? assignment.execution_notes} maxLength={4000} onChange={(event) => setExecutionDrafts((current) => ({
                                        ...current,
                                        [assignment.id]: { status: current[assignment.id]?.status ?? executionStatus, notes: event.target.value },
                                      }))} placeholder="Record acceptance evidence or explain a failure/blocker" />
                                    </label>
                                    <button className="low-btn uat-action-button" type="button" disabled={busyKey === `execution:${assignment.id}`} onClick={() => recordExecution(assignment)}>
                                      {busyKey === `execution:${assignment.id}` ? 'Saving…' : 'Save result'}
                                    </button>
                                    {executionIsTerminal && !assignment.signoff_decision && (
                                      <>
                                        <label className="uat-field">
                                          <span>Sign-off comment <small>(optional)</small></span>
                                          <textarea className="dm-input uat-textarea" value={signoffComments[assignment.id] ?? assignment.signoff_comment} maxLength={4000} onChange={(event) => setSignoffComments((current) => ({ ...current, [assignment.id]: event.target.value }))} placeholder="Add context for your decision" />
                                        </label>
                                        <div className="uat-signoff-actions">
                                          <button className="low-btn uat-action-button" type="button" disabled={busyKey === `signoff:${assignment.id}` || assignment.execution_status !== 'passed'} onClick={() => recordSignOff(assignment, 'approved')}>
                                            <CheckCircle size={13} />Approve
                                          </button>
                                          <button className="wide-btn uat-action-button" type="button" disabled={busyKey === `signoff:${assignment.id}`} onClick={() => recordSignOff(assignment, 'rejected')}>
                                            Reject
                                          </button>
                                        </div>
                                        {assignment.execution_status !== 'passed' && <small className="uat-form-footnote">Approval is enabled only after a passed execution result.</small>}
                                      </>
                                    )}
                                  </div>
                                )}
                                {!assignment.can_execute && assignment.signoff_decision && (
                                  <div className="uat-assignment-readonly">Signed off {assignment.signed_off_at ? new Date(assignment.signed_off_at).toLocaleString() : ''}{assignment.signoff_comment ? ` · ${assignment.signoff_comment}` : ''}</div>
                                )}
                              </article>
                            );
                          })}
                          {session.assignments.length === 0 && <div className="dm-empty">No participants assigned. Sign-off progress is not measurable.</div>}
                        </div>
                        {canManage && session.status === 'active' && candidates.length > 0 && (
                          <div className="uat-add-participant">
                            <select className="dm-input" aria-label={`Add participant to ${session.title}`} value={assigneeBySession[session.id] ?? ''} onChange={(event) => setAssigneeBySession((current) => ({ ...current, [session.id]: event.target.value }))}>
                              <option value="">Assign a workspace member…</option>
                              {candidates.map((member) => <option key={member.id} value={member.id}>{member.display_name} · {member.role}</option>)}
                            </select>
                            <button className="low-btn uat-action-button" type="button" disabled={!assigneeBySession[session.id] || busyKey === `assign:${session.id}`} onClick={() => addParticipant(session.id)}>
                              <Plus size={13} />Assign
                            </button>
                          </div>
                        )}
                      </section>
                    );
                  })}
                </div>
              )}
            </>
          )}
        </>
      )}
    </ModalShell>
  );
};
