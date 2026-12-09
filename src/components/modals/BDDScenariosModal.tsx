import React, { useCallback, useEffect, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { getBDDReview, type BDDReview } from '../../api/bddReview';
import { EnhancementQueueModal } from './EnhancementQueueModal';

const SavedScenarios: React.FC<{ onClose: () => void; onGenerate: () => void }> = ({ onClose, onGenerate }) => {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace } = useAppStore();
  const { active, isCurrent, startRead, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [review, setReview] = useState<BDDReview>();
  const [cursor, setCursor] = useState<string>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    if (!isCurrent()) return;
    const signal = startRead();
    setReview(undefined); setLoading(true); setError('');
    try {
      if (!currentWorkspaceId) throw new Error('Select an authorized workspace or project first.');
      const value = await getBDDReview(currentProjectId, currentWorkspaceId, cursor, signal);
      if (!signal.aborted && isCurrent()) setReview(value);
    } catch (cause) {
      if (!signal.aborted && isCurrent()) setError(cause instanceof Error ? cause.message : 'Saved BDD scenarios unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, cursor, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Saved BDD scenarios" data-api-live-action="true" style={{ position: 'fixed', inset: 0, zIndex: 1000 }}>
    <ModalShell title="BDD Scenarios - saved specifications" tabs={[]} activeTab="scenarios" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId ? currentProject : 'All workspace projects'}</p>
      <p>Generated specifications are not test executions. Pass rate and last-run results are unavailable here. Source edits can make a saved scenario stale; archived and stale scenarios are excluded from the card count.</p>
      <button className="low-btn" disabled={loading} onClick={() => void load()}>Refresh saved scenarios</button>
      <button className="low-btn" onClick={onGenerate}>Review generation source</button>
      {loading && <p role="status">Reading saved BDD scenarios...</p>}
      {error && <p role="alert">{error}</p>}
      {review && <>
        <p>Current scenarios: {review.card.metric.value}. Saved inventory: {review.total ?? 'N/A'}.</p>
        <p>{review.card.description}</p>
        <table className="dm-table"><caption>Full-scope analysis evidence</caption><thead><tr><th scope="col">Measure</th><th scope="col">Value</th></tr></thead><tbody>
          {review.card.details.map(row => <tr key={row.label}><th scope="row">{row.label}</th><td>{row.value}</td></tr>)}
        </tbody></table>
        {!review.scenarios.length && <p>No validated saved scenarios on this page. This does not mean tests passed or that generation completed.</p>}
        {review.scenarios.map(row => <article key={row.id} className="dm-card" style={{ overflowWrap: 'anywhere' }}>
          <h3>{row.title}</h3><p>{row.requirement_title} / {row.project_id}</p>
          <p>Saved status: {row.status}{row.stale ? ' - stale source, excluded from current count' : ''}</p>
          <dl><dt>Given</dt><dd style={{ whiteSpace: 'pre-wrap' }}>{row.given}</dd><dt>When</dt><dd style={{ whiteSpace: 'pre-wrap' }}>{row.when}</dd><dt>Then</dt><dd style={{ whiteSpace: 'pre-wrap' }}>{row.then}</dd></dl>
          <p>Requirement: {row.requirement_id}. Criterion: {row.acceptance_criterion_id}. Analysis: {row.analysis_run_id}.</p>
          <p>Saved at: {new Date(row.created_at).toLocaleString()}</p>
        </article>)}
        {cursor && <button className="low-btn" disabled={loading} onClick={() => setCursor(undefined)}>First page</button>}
        {review.next_cursor && <button className="low-btn" disabled={loading} onClick={() => setCursor(review.next_cursor!)}>Next page</button>}
        <p>Source: {review.card.provenance.source}. Observed at: {new Date(review.calculated_at).toLocaleString()}. Up to 50 saved records per page.</p>
      </>}
      <p>Review generation source opens saved requirements. Choose a requirement and explicitly run Analyze with RI; it can fail and does not approve scenarios, run tests or publish to a provider.</p>
    </ModalShell>
  </section>;
};

export const BDDScenariosModal: React.FC<{ initialTab?: 'scenarios' | 'generate' | 'health'; onClose: () => void }> = ({ initialTab = 'scenarios', onClose }) => {
  const [sourceReview, setSourceReview] = useState(initialTab === 'generate');
  return sourceReview ? <EnhancementQueueModal onClose={onClose} /> : <SavedScenarios onClose={onClose} onGenerate={() => setSourceReview(true)} />;
};
