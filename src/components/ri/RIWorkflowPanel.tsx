import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Check, CheckCircle, CircleAlert, LoaderCircle, Plus, RefreshCw, Sparkles, XCircle } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { assertRISessionScope, getRISession, getRISessions, type RISessionSummary } from '../../api/riSessions';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import './RIWorkflowPanel.css';

type SessionDetail = RISessionSummary & {
  requirement: { id: string; title: string; description: string; status: string };
  acceptance_criteria: Array<{ id: string; text: string; status: string; priority: string }>;
  generated_test_cases: Array<{
    id: string;
    title: string;
    test_type: string;
    steps: string[];
    expected_result: string;
    status: string;
    stale: boolean;
    review: { decision: string; comment: string; reviewer_name: string; reviewed_at: string | null; is_current: boolean; stale: boolean } | null;
  }>;
  can_review_generated_test_cases: boolean;
  can_approve_generated_test_cases: boolean;
  conflicts: Array<{ id: string; summary: string; severity: string; status: string; recommendation: string; resolution: string | null; analysis_input_status?: 'current'|'changed_or_unknown'|'not_recorded' }>;
  analysis_runs: Array<{ id: string; status: string; error_message: string | null }>;
};
type AnalysisRun = { id: string; status: string; error_message?: string | null };

const wait = (ms: number) => new Promise(resolve => window.setTimeout(resolve, ms));

const RIWorkflowPanelContent: React.FC<{initialSessionId:string|null}> = ({initialSessionId}) => {
  const { riSessionId, setRiSessionId, currentProjectId, currentWorkspaceId, currentWorkspace, currentProject } = useAppStore();
  const cardSeeds = useCardSeeds();
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const [sessions, setSessions] = useState<RISessionSummary[]>([]);
  const [catalogReady, setCatalogReady] = useState(false);
  const [detail, setDetail] = useState<SessionDetail | null>(null);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [editingRequirement, setEditingRequirement] = useState(false);
  const [requirementDraft, setRequirementDraft] = useState({ title: '', description: '' });
  const [editingCriterionId, setEditingCriterionId] = useState<string | null>(null);
  const [criterionDraft, setCriterionDraft] = useState('');
  const [resolutions, setResolutions] = useState<Record<string, string>>({});
  const [reviewComments, setReviewComments] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const refreshSessions = useCallback(async () => {
    if (!mounted.current || !currentProjectId || !currentWorkspaceId) return;
    const result = await getRISessions(currentProjectId, currentWorkspaceId, riSessionId||initialSessionId);
    if (!mounted.current) return;
    setSessions(result);
    setCatalogReady(true);
    const preferred=riSessionId||initialSessionId;
    if (preferred && result.some(item => item.id === preferred)) {
      if(riSessionId!==preferred)setRiSessionId(preferred);
      return;
    }
    setRiSessionId(result[0]?.id ?? null);
  }, [riSessionId, initialSessionId, setRiSessionId, currentProjectId, currentWorkspaceId]);

  const refreshDetail = useCallback(async (sessionId: string) => {
    if (!mounted.current || !currentProjectId || !currentWorkspaceId) return;
    setDetail(null);
    const result = await getRISession<SessionDetail>(sessionId, currentProjectId, currentWorkspaceId);
    if (!mounted.current) return;
    setDetail(result);
  }, [currentProjectId, currentWorkspaceId]);

  const refreshCurrentSession = async () => {
    setError('');
    try {
      await refreshSessions();
      if (riSessionId) await refreshDetail(riSessionId);
    } catch (reason) {
      if (!mounted.current) return;
      setCatalogReady(false);
      setSessions([]);
      setDetail(null);
      setError(reason instanceof Error ? reason.message : 'Could not refresh this RI session.');
    }
  };

  useEffect(() => {
    let active = true;
    if (!currentProjectId || !currentWorkspaceId) return;
    const preferred=riSessionId||initialSessionId;
    getRISessions(currentProjectId, currentWorkspaceId, preferred)
      .then(result => {
        if (!active) return;
        setSessions(result);
        setCatalogReady(true);
        const selected = preferred && result.some(item => item.id === preferred) ? preferred : result[0]?.id ?? null;
        if (selected !== riSessionId) setRiSessionId(selected);
      })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Could not load RI sessions.'); });
    return () => { active = false; };
  }, [riSessionId, initialSessionId, setRiSessionId, currentProjectId, currentWorkspaceId]);

  useEffect(() => {
    let active = true;
    if (!riSessionId || !catalogReady || !sessions.some(item => item.id === riSessionId) || !currentProjectId || !currentWorkspaceId) {
      setDetail(null);
      return () => { active = false; };
    }
    getRISession<SessionDetail>(riSessionId, currentProjectId, currentWorkspaceId)
      .then(result => { if (active) { setDetail(result); setError(''); } })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Could not load this RI session.'); });
    return () => { active = false; };
  }, [riSessionId, catalogReady, sessions, currentProjectId, currentWorkspaceId]);

  const createSession = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!currentProjectId || !currentWorkspaceId) return;
    setBusy(true);
    setError('');
    try {
      const result = await apiRequest<SessionDetail>('/ri/sessions', {
        method: 'POST',
        body: JSON.stringify({ project_id: currentProjectId, workspace_name: currentWorkspace, project_name: currentProject, title: title.trim(), description: description.trim() }),
      });
      if (!mounted.current) return;
      assertRISessionScope(result, currentProjectId, currentWorkspaceId);
      cardSeeds?.refresh();
      setCreating(false);
      setTitle('');
      setDescription('');
      setRiSessionId(result.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not create the requirement session.');
    } finally {
      setBusy(false);
    }
  };

  const analyze = async () => {
    if (!riSessionId) return;
    setBusy(true);
    setError('');
    setNotice('RI is analyzing the requirement…');
    try {
      const run = await apiRequest<AnalysisRun>(`/ri/sessions/${riSessionId}/analysis`, { method: 'POST' });
      for (let attempt = 0; attempt < 60; attempt += 1) {
        await wait(1500);
        if (!mounted.current) return;
        const status = await apiRequest<AnalysisRun>(`/ri/analysis/${run.id}`);
        if (status.status === 'completed') {
          await refreshDetail(riSessionId);
          if (!mounted.current) return;
          cardSeeds?.refresh();
          setNotice('Analysis is complete. Review the drafted criteria and conflicts below.');
          return;
        }
        if (status.status === 'failed') {
          setError(status.error_message || 'RI analysis failed.');
          setNotice('');
          return;
        }
      }
      setError('Analysis is still running. Refresh the session in a moment.');
      setNotice('');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not start RI analysis.');
      setNotice('');
    } finally {
      setBusy(false);
    }
  };

  const approveCriterion = async (criterionId: string) => {
    setBusy(true);
    setError('');
    try {
      await apiRequest(`/ri/acceptance-criteria/${criterionId}/approve`, { method: 'POST' });
      if (!mounted.current) return;
      cardSeeds?.refresh();
      if (riSessionId) await refreshDetail(riSessionId);
      setNotice('Acceptance criterion approved and linked to its requirement.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not approve this criterion.');
    } finally {
      setBusy(false);
    }
  };

  const reviewGeneratedTestCase = async (testCaseId: string, decision: 'approved' | 'rejected' | 'needs_changes') => {
    setBusy(true);
    setError('');
    try {
      await apiRequest(`/ri/test-cases/${testCaseId}/reviews`, {
        method: 'POST',
        body: JSON.stringify({ decision, comment: reviewComments[testCaseId] ?? '' }),
      });
      if (!mounted.current) return;
      cardSeeds?.refresh();
      if (riSessionId) await refreshDetail(riSessionId);
      setNotice(decision === 'needs_changes' ? 'Review feedback saved against this generated test version.' : `Generated test case ${decision}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the test-case review.');
    } finally {
      setBusy(false);
    }
  };

  const saveRequirement = async () => {
    if (!detail?.requirement || !riSessionId) return;
    setBusy(true);
    setError('');
    try {
      const result = await apiRequest<{ drift_detected: number; drift_resolved: number }>(
        `/ri/requirements/${detail.requirement.id}`,
        { method: 'PUT', body: JSON.stringify(requirementDraft) },
      );
      if (!mounted.current) return;
      cardSeeds?.refresh();
      setEditingRequirement(false);
      await refreshDetail(riSessionId);
      await refreshSessions();
      setNotice(`Requirement saved. ${result.drift_detected} generated test(s) became stale; ${result.drift_resolved} drift transition(s) resolved.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update the requirement.');
    } finally {
      setBusy(false);
    }
  };

  const saveCriterion = async (criterionId: string) => {
    if (!riSessionId) return;
    setBusy(true);
    setError('');
    try {
      const result = await apiRequest<{ drift_detected: number; drift_resolved: number }>(
        `/ri/acceptance-criteria/${criterionId}`,
        { method: 'PUT', body: JSON.stringify({ text: criterionDraft }) },
      );
      if (!mounted.current) return;
      cardSeeds?.refresh();
      setEditingCriterionId(null);
      setCriterionDraft('');
      await refreshDetail(riSessionId);
      setNotice(`Criterion saved. ${result.drift_detected} generated test(s) became stale; ${result.drift_resolved} drift transition(s) resolved.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update the acceptance criterion.');
    } finally {
      setBusy(false);
    }
  };

  const resolveConflict = async (conflictId: string) => {
    const resolution = resolutions[conflictId]?.trim();
    if (!resolution) return;
    setBusy(true);
    setError('');
    try {
      await apiRequest(`/ri/conflicts/${conflictId}/resolve`, { method: 'POST', body: JSON.stringify({ resolution }) });
      if (!mounted.current) return;
      cardSeeds?.refresh();
      if (riSessionId) await refreshDetail(riSessionId);
      setNotice('Conflict resolution saved.');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not resolve this conflict.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="ri-workflow card">
      <div className="ri-workflow-head">
        <div>
          <div className="card-title">Persisted RI workspace</div>
          <div className="card-sub">Requirements, chat, analysis, approvals, and resolutions are saved in PostgreSQL.</div>
        </div>
        <div className="ri-workflow-actions">
          <select aria-label="Select RI session" value={riSessionId ?? ''} onChange={event => setRiSessionId(event.target.value || null)}>
            <option value="">Select a session</option>
            {sessions.map(item => <option key={item.id} value={item.id}>{item.project_name} · {item.title}</option>)}
          </select>
          <button className="low-btn" onClick={() => { setCreating(value => !value); setError(''); }}><Plus size={14} /> New requirement</button>
          {riSessionId && <button className="low-btn" aria-label="Refresh RI session" onClick={() => void refreshCurrentSession()}><RefreshCw size={14} /></button>}
        </div>
      </div>

      {creating && (
        <form className="ri-create-form" onSubmit={event => void createSession(event)}>
          <label>Workspace<input value={currentWorkspace} readOnly /></label>
          <label>Project<input value={currentProject} readOnly /></label>
          <label>Requirement title<input value={title} onChange={event => setTitle(event.target.value)} required minLength={3} maxLength={300} autoFocus /></label>
          <label className="ri-form-wide">Description<textarea value={description} onChange={event => setDescription(event.target.value)} required minLength={1} maxLength={12000} rows={3} /></label>
          <button className="wide-btn" disabled={busy || !currentProjectId || !title.trim() || !description.trim()}>{busy ? <LoaderCircle size={14} className="ri-spin" /> : <Plus size={14} />} Create session</button>
        </form>
      )}

      {error && <div className="ri-feedback ri-error"><CircleAlert size={14} />{error}</div>}
      {notice && <div className="ri-feedback"><Check size={14} />{notice}</div>}
      {!busy && !error && detail?.analysis_runs[0]?.status === 'failed' && <div className="ri-feedback ri-error" role="alert"><CircleAlert size={14} />Last analysis failed: {detail.analysis_runs[0].error_message || 'Analysis did not complete. No successful generation is recorded for this run.'}</div>}

      {!riSessionId && !creating && (
        <div className="ri-empty">Create a requirement session to start the persisted RI workflow.</div>
      )}

      {detail && (
        <>
          <div className="ri-current-requirement">
            {editingRequirement ? (
              <div className="ri-source-edit-form">
                <label>Requirement title<input value={requirementDraft.title} onChange={event => setRequirementDraft(current => ({ ...current, title: event.target.value }))} required minLength={1} maxLength={300} /></label>
                <label>Description<textarea value={requirementDraft.description} onChange={event => setRequirementDraft(current => ({ ...current, description: event.target.value }))} required minLength={1} maxLength={12000} rows={3} /></label>
              </div>
            ) : (
              <div className="ri-current-copy"><span className="ri-kicker">{detail.project_name} · {detail.requirement?.status}</span><h3>{detail.requirement?.title}</h3><p>{detail.requirement?.description}</p></div>
            )}
            <div className="ri-current-actions">
              {editingRequirement ? (
                <>
                  <button className="low-btn" onClick={() => void saveRequirement()} disabled={busy || !requirementDraft.title.trim() || !requirementDraft.description.trim()}>{busy ? <LoaderCircle size={14} className="ri-spin" /> : <Check size={14} />} Save source</button>
                  <button className="low-btn" onClick={() => setEditingRequirement(false)} disabled={busy}>Cancel</button>
                </>
              ) : (
                <>
                  <button className="low-btn" onClick={() => { setRequirementDraft({ title: detail.requirement?.title ?? '', description: detail.requirement?.description ?? '' }); setEditingRequirement(true); }} disabled={busy}>Edit source</button>
                  <button className="wide-btn" onClick={() => void analyze()} disabled={busy}><Sparkles size={14} /> Analyze with RI</button>
                </>
              )}
            </div>
          </div>
          <div className="ri-review-grid">
            <div className="ri-review-section">
              <div className="ri-review-title">Acceptance criteria <span>{detail.acceptance_criteria.length}</span></div>
              {detail.acceptance_criteria.length === 0 && <div className="ri-empty compact">Run analysis to draft testable criteria.</div>}
              {detail.acceptance_criteria.map(item => (
                <div className="ri-review-item" key={item.id}>
                  <div className="ri-review-copy">
                    <span className={`ri-status ri-status-${item.status}`}>{item.status}</span>
                    {editingCriterionId === item.id ? (
                      <textarea aria-label="Acceptance criterion text" value={criterionDraft} onChange={event => setCriterionDraft(event.target.value)} required minLength={1} maxLength={4000} rows={3} />
                    ) : <p>{item.text}</p>}
                  </div>
                  <div className="ri-review-actions">
                    {editingCriterionId === item.id ? (
                      <>
                        <button className="low-btn" disabled={busy || !criterionDraft.trim()} onClick={() => void saveCriterion(item.id)}>{busy ? <LoaderCircle size={14} className="ri-spin" /> : <Check size={14} />} Save</button>
                        <button className="low-btn" disabled={busy} onClick={() => { setEditingCriterionId(null); setCriterionDraft(''); }}>Cancel</button>
                      </>
                    ) : (
                      <>
                        <button className="low-btn" disabled={busy} onClick={() => { setEditingCriterionId(item.id); setCriterionDraft(item.text); }}>Edit</button>
                        {item.status !== 'approved' && <button className="low-btn" disabled={busy} onClick={() => void approveCriterion(item.id)}>Approve</button>}
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <div className="ri-review-section">
              <div className="ri-review-title">Conflicts <span>{detail.conflicts.filter(item => item.status !== 'resolved').length} open</span></div>
              {detail.conflicts.length === 0 && <div className="ri-empty compact">{detail.analysis_runs.some(run=>run.status==='completed')
                ? 'No conflicts were saved. An analysis can miss conflicts; review the source requirements.'
                : 'No conflicts were saved. Run a successful analysis and review the source requirements.'}</div>}
              {detail.conflicts.map(item => (
                <div className="ri-conflict-item" key={item.id}>
                  <div><span className={`ri-status ri-status-${item.status}`}>{item.status} · {item.severity}</span><p>{item.summary}</p>{item.recommendation && <><small>{item.recommendation}</small><small>{item.analysis_input_status==='current'?'Analysis inputs match the recorded context; review before acting.':'Analysis inputs changed or were not recorded; review current source material before acting.'}</small></>}</div>
                  {item.status !== 'resolved' ? (
                    <div className="ri-resolve-form"><textarea aria-label="Conflict resolution" placeholder="Record the agreed resolution" value={resolutions[item.id] ?? ''} onChange={event => setResolutions(current => ({ ...current, [item.id]: event.target.value }))} rows={2} /><button className="low-btn" disabled={busy || !(resolutions[item.id] ?? '').trim()} onClick={() => void resolveConflict(item.id)}>Resolve</button></div>
                  ) : <div className="ri-resolution">{item.resolution}</div>}
                </div>
              ))}
            </div>
          </div>
          <div className="ri-generated-review">
            <div className="ri-review-title">Generated test cases <span>{detail.generated_test_cases.length} · persisted RI drafts</span></div>
            {!detail.generated_test_cases.length && <div className="ri-empty compact">Run analysis to generate test cases linked to these acceptance criteria.</div>}
            {detail.generated_test_cases.map(item => {
              const finalReview = item.review?.is_current && ['approved', 'rejected'].includes(item.review.decision);
              const canRequestChanges = detail.can_review_generated_test_cases && !item.stale && item.status === 'draft' && !finalReview && !(item.review?.is_current && item.review.decision === 'needs_changes');
              const canFinalize = detail.can_approve_generated_test_cases && !item.stale && item.status === 'draft' && !finalReview;
              const comment = reviewComments[item.id] ?? '';
              return (
                <article className="ri-generated-case" key={item.id}>
                  <div className="ri-generated-case-head">
                    <div><strong>{item.title}</strong><span>{item.test_type}</span></div>
                    <span className={`ri-status ri-status-${item.stale ? 'stale' : item.review?.is_current ? item.review.decision : 'draft'}`}>
                      {item.stale ? 'stale · regenerate' : item.review?.is_current ? item.review.decision.replace('_', ' ') : item.status}
                    </span>
                  </div>
                  <ol>{item.steps.map((step, index) => <li key={`${item.id}-step-${index}`}>{step}</li>)}</ol>
                  <p className="ri-generated-expected"><b>Expected:</b> {item.expected_result}</p>
                  {item.review && <div className={`ri-review-history${item.review.is_current ? '' : ' is-stale'}`}>
                    {item.review.is_current ? `Latest decision: ${item.review.decision.replace('_', ' ')} by ${item.review.reviewer_name}` : `Previous ${item.review.decision.replace('_', ' ')} decision by ${item.review.reviewer_name} is stale`}
                    {item.review.comment && <p>{item.review.comment}</p>}
                  </div>}
                  {(canRequestChanges || canFinalize) && (
                    <div className="ri-case-review-actions">
                      <textarea
                        aria-label={`Review comment for ${item.title}`}
                        placeholder="Feedback (required for rejection or requested changes)"
                        value={comment}
                        onChange={event => setReviewComments(current => ({ ...current, [item.id]: event.target.value }))}
                        rows={2}
                      />
                      {canRequestChanges && <button className="low-btn" disabled={busy || !comment.trim()} onClick={() => void reviewGeneratedTestCase(item.id, 'needs_changes')}><RefreshCw size={13} /> Request changes</button>}
                      {canFinalize && <>
                        <button className="low-btn" disabled={busy} onClick={() => void reviewGeneratedTestCase(item.id, 'approved')}><CheckCircle size={13} /> Approve</button>
                        <button className="low-btn" disabled={busy || !comment.trim()} onClick={() => void reviewGeneratedTestCase(item.id, 'rejected')}><XCircle size={13} /> Reject</button>
                      </>}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
};

export const RIWorkflowPanel: React.FC = () => {
  const state = useAppStore();
  const [route,query='']=window.location.hash.replace(/^#/,'').split('?'),params=new URLSearchParams(query);
  const projectSlug=state.currentProject?.toLowerCase().replace(/\s+/g,'-');
  const routeMatches=!!state.currentProjectId&&(route===`/intelligence/${encodeURIComponent(state.currentProjectId)}`||route===`/intelligence/${encodeURIComponent(projectSlug||'')}`);
  const requested=params.get('ri_session');
  const initialSessionId=routeMatches&&requested&&/^[a-z0-9_-]{1,36}$/i.test(requested)?requested:null;
  useEffect(()=>{
    if(!routeMatches||!state.riSessionId||state.riSessionId===requested)return;
    params.set('ri_session',state.riSessionId);window.history.replaceState(null,'',`#${route}?${params}`);
  },[routeMatches,route,requested,state.riSessionId]);
  if (!state.currentProjectId || !state.currentWorkspaceId) return <section className="ri-workflow card"><div className="ri-empty">Select an existing project to manage its RI requirements.</div></section>;
  // A pending old-session read or write must never repopulate the new editor.
  const scope = JSON.stringify([state.riSessionId, state.currentWorkspaceId, state.currentProjectId,
    state.authSubject, state.authMode, state.userName, state.userRole, state.isAuthenticated, state.currentEnvironment]);
  return <RIWorkflowPanelContent key={scope} initialSessionId={initialSessionId} />;
};
