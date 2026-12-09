import { useCallback, useEffect, useRef, useState } from 'react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';
import { apiRequest } from '../../api/client';

type ArchivedTests = {project_id: string | null; workspace_id: string; can_manage: boolean; truncated: boolean;
  items: Array<{id: string; title: string; requirement: string; project: string; archived_by: string; archived_at: string | null}>};

export function StaleTestEvidenceModal({card, scopeName, projectId, workspaceId, loading, error, onRefresh, onClose}: {
  card?: SeedCard; scopeName: string; loading: boolean; error?: string;
  projectId: string | null; workspaceId: string | null;
  onRefresh: () => void; onClose: () => void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  const mounted = useRef(true);
  const [busySession, setBusySession] = useState<string | null>(null);
  const [analysisNotice, setAnalysisNotice] = useState('');
  const [analysisError, setAnalysisError] = useState('');
  const [tab, setTab] = useState('current');
  const [archived, setArchived] = useState<ArchivedTests | null>(null);
  const [archiveError, setArchiveError] = useState('');
  const [archiveNotice, setArchiveNotice] = useState('');
  const [busyCase, setBusyCase] = useState<string | null>(null);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const loadArchived = useCallback(async () => {
    const path = projectId ? `/projects/${encodeURIComponent(projectId)}/ri/archived-stale-tests`
      : workspaceId ? `/workspaces/${encodeURIComponent(workspaceId)}/ri/archived-stale-tests` : null;
    if (!path) { setArchived(null); setArchiveError('Select a project or workspace to manage archived tests.'); return; }
    try {
      const response = await apiRequest<ArchivedTests>(path);
      if (!mounted.current) return;
      if (response.project_id !== projectId || (workspaceId && response.workspace_id !== workspaceId)
        || !Array.isArray(response.items) || typeof response.can_manage !== 'boolean') throw new Error('Archived tests did not match the selected scope.');
      setArchived(response); setArchiveError('');
    } catch (reason) {
      if (mounted.current) { setArchived(null); setArchiveError(reason instanceof Error ? reason.message : 'Could not load archived tests.'); }
    }
  }, [projectId, workspaceId]);
  useEffect(() => { void loadArchived(); }, [loadArchived]);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      if (event.shiftKey && (document.activeElement === controls[0] || document.activeElement === dialog.current)) {
        event.preventDefault(); controls.at(-1)?.focus();
      } else if (!event.shiftKey && document.activeElement === controls.at(-1)) {
        event.preventDefault(); controls[0]?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); if (previous?.isConnected) previous.focus(); };
  }, [onClose]);
  const evidence = card?.stale_case_evidence;
  const total = card && /^\d+$/.test(card.metric.value) ? Number(card.metric.value) : null;
  const valid = total !== null && Number.isSafeInteger(total) && evidence && Array.isArray(evidence.items) && evidence.total === total
    && evidence.truncated === (total > 50) && evidence.items.length === Math.min(total, 50);
  const changeArchive = async (id: string, action: 'archive-stale' | 'restore-stale', fingerprint?: string) => {
    if (busyCase || !archived?.can_manage) return;
    setBusyCase(id); setArchiveNotice(''); setArchiveError('');
    try {
      await apiRequest(`/ri/test-cases/${encodeURIComponent(id)}/${action}`, {
        method:'POST', ...(action === 'archive-stale' ? {body:JSON.stringify({source_fingerprint:fingerprint})} : {}),
      });
      if (!mounted.current) return;
      setArchiveNotice(action === 'archive-stale' ? 'Stale test archived; its history is preserved and it can be restored.' : 'Test restored; its current source determines whether it is stale.');
      onRefresh(); await loadArchived();
    } catch (reason) {
      if (mounted.current) setArchiveError(reason instanceof Error ? reason.message : 'Could not update this test.');
    } finally { if (mounted.current) setBusyCase(null); }
  };
  const analyzeSource = async (sessionId: string) => {
    if (busySession) return;
    setBusySession(sessionId); setAnalysisNotice('Starting RI analysis for this requirement...'); setAnalysisError('');
    try {
      const run = await apiRequest<{id: string}>(`/ri/sessions/${encodeURIComponent(sessionId)}/analysis`, {method:'POST'});
      if (!run.id) throw new Error('The analysis response did not include a run identifier.');
      for (let attempt = 0; attempt < 60 && mounted.current; attempt += 1) {
        await new Promise(resolve => window.setTimeout(resolve, 1500));
        if (!mounted.current) return;
        const status = await apiRequest<{status: string; error_message?: string | null}>(`/ri/analysis/${encodeURIComponent(run.id)}`);
        if (!mounted.current) return;
        if (status.status === 'completed') {
          setAnalysisNotice('RI analysis completed. Review its new drafts; existing stale tests remain in the register.');
          onRefresh(); return;
        }
        if (status.status === 'failed') throw new Error(status.error_message || 'RI analysis failed.');
      }
      if (mounted.current) setAnalysisNotice('RI analysis is still running. Check the requirement session for its result.');
    } catch (reason) {
      if (mounted.current) { setAnalysisNotice(''); setAnalysisError(reason instanceof Error ? reason.message : 'Could not start RI analysis.'); }
    } finally { if (mounted.current) setBusySession(null); }
  };
  return <ModalShell title="Stale test evidence" dialogLabel="Stale test evidence" dialogRef={dialog} tabs={[{id:'current',label:'Current stale tests'},{id:'archived',label:'Archived tests'}]} activeTab={tab} onTabChange={setTab} onClose={onClose}>
    <p>{scopeName} · generated tests whose requirement or acceptance criterion has changed.</p>
    <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
    {analysisNotice && <p role="status">{analysisNotice}</p>}
    {analysisError && <p role="alert">{analysisError}</p>}
    {archiveNotice && <p role="status">{archiveNotice}</p>}
    {archiveError && <p role="alert">{archiveError}</p>}
    {tab === 'current' ? <>
    {loading ? <p role="status">Loading stale test evidence...</p> : error ? <p role="alert">{error}</p> : !card ?
      <p role="status">No stale test evidence is available for this scope.</p> : total === null ? <p role="status">{card.provenance?.reason || card.description}</p> : !valid ?
      <p role="status">The saved stale-test rows do not match the reported total. Refresh evidence before reviewing the register.</p> : <>
        <h3>{total} stale generated {total === 1 ? 'test' : 'tests'}</h3>
        {evidence.truncated && <p>Showing the first 50 of {total} stale tests.</p>}
        {total === 0 ? <p>No stale generated tests were found in the complete saved inventory.</p> :
          <table className="dm-table"><caption>Stale generated tests and their current sources</caption>
            <thead><tr><th scope="col">Test</th><th scope="col">Requirement</th><th scope="col">Current criterion</th><th scope="col">Project</th><th scope="col">Actions</th></tr></thead>
            <tbody>{evidence.items.map(item => <tr key={item.id}><td>{item.title}</td><td>{item.requirement}</td><td>{item.criterion}</td><td>{item.project}</td><td>
              <button className="low-btn" disabled={!item.source_session_id || !!busySession} onClick={() => item.source_session_id && void analyzeSource(item.source_session_id)}>Analyze source with RI</button>
              <button className="low-btn" aria-label={`Archive ${item.title}`} disabled={!archived?.can_manage || !!busyCase || !/^[0-9a-f]{64}$/.test(item.source_fingerprint)} onClick={() => void changeArchive(item.id, 'archive-stale', item.source_fingerprint)}>Archive stale test</button>
            </td></tr>)}</tbody>
          </table>}
        {total > 0 && <p>Criterion excerpts are limited to 500 characters.</p>}
        <details><summary>Calculation and provenance</summary><p>{card.provenance?.formula ?? 'Calculation unavailable.'}</p>
          <p>Source: {card.provenance?.source ?? 'unavailable'}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'unavailable'}</p></details>
      </>}
    </> : <>
      <p>Archived tests retain their history. Restoring a test returns it to its previous status.</p>
      {!archived && !archiveError && <p role="status">Loading archived tests...</p>}
      {archived && !archived.items.length && <p>No tests were archived from this register in the selected scope.</p>}
      {archived?.items.length ? <table className="dm-table"><caption>Archived stale tests</caption><thead><tr><th scope="col">Test</th><th scope="col">Requirement</th><th scope="col">Project</th><th scope="col">Archived by</th><th scope="col">Action</th></tr></thead>
        <tbody>{archived.items.map(item => <tr key={item.id}><td>{item.title}</td><td>{item.requirement}</td><td>{item.project}</td><td>{item.archived_by}</td><td><button className="low-btn" aria-label={`Restore ${item.title}`} disabled={!archived.can_manage || !!busyCase} onClick={() => void changeArchive(item.id, 'restore-stale')}>Restore</button></td></tr>)}</tbody></table> : null}
      {archived?.truncated && <p>Only the newest 500 archived cases were checked; narrow the project scope.</p>}
    </>}
    <p>Analyzing a source runs Requirements Intelligence for that requirement and can create new draft criteria, tests, and conflicts. Existing stale tests remain; analysis does not approve or execute tests. Closing this dialog does not cancel a queued analysis. This register does not measure implementation or code drift.</p>
  </ModalShell>;
}
