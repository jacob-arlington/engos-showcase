import React, { useCallback, useEffect, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { getDomainPatternReview, type DomainPatternReview } from '../../api/domainPatternReview';
import { EnhancementQueueModal } from './EnhancementQueueModal';

const SavedPatterns: React.FC<{ onClose: () => void; onSources: () => void }> = ({ onClose, onSources }) => {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace } = useAppStore();
  const { active, isCurrent, startRead, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [review, setReview] = useState<DomainPatternReview>();
  const [cursor, setCursor] = useState<string>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const load = useCallback(async () => {
    if (!isCurrent()) return;
    const signal = startRead(); setReview(undefined); setLoading(true); setError('');
    try {
      if (!currentWorkspaceId) throw new Error('Select an authorized workspace or project first.');
      const value = await getDomainPatternReview(currentProjectId, currentWorkspaceId, cursor, signal);
      if (!signal.aborted && isCurrent()) setReview(value);
    } catch (cause) {
      if (!signal.aborted && isCurrent()) setError(cause instanceof Error ? cause.message : 'Saved domain patterns unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, cursor, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Saved domain patterns" data-api-live-action="true" style={{ position: 'fixed', inset: 0, zIndex: 1000 }}>
    <ModalShell title="Domain Patterns - saved rule proposals" tabs={[]} activeTab="patterns" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId ? currentProject : 'All workspace projects'}</p>
      <p>These are saved model-extracted rule proposals, not trained models, enforced policies or compliance findings. Validation status is displayed as stored. This report does not validate or approve rules, invent confidence scores or count reuse.</p>
      <button className="low-btn" disabled={loading} onClick={() => void load()}>Refresh saved patterns</button>
      <button className="low-btn" onClick={onSources}>Review extraction sources</button>
      {loading && <p role="status">Reading saved domain patterns...</p>}{error && <p role="alert">{error}</p>}
      {review && <>
        <p>Current patterns: {review.card.metric.value}. Saved inventory: {review.total ?? 'N/A'}.</p><p>{review.card.description}</p>
        <table className="dm-table"><caption>Full-scope saved analysis evidence</caption><thead><tr><th scope="col">Measure</th><th scope="col">Value</th></tr></thead><tbody>
          {review.card.details.map(row => <tr key={row.label}><th scope="row">{row.label}</th><td>{row.value}</td></tr>)}
        </tbody></table>
        {!review.patterns.length && <p>No validated saved pattern inventory on this page. An unavailable analysis is not a measured zero or successful training.</p>}
        {review.patterns.map(row => <article key={row.id} className="dm-card" style={{ overflowWrap: 'anywhere' }}>
          <h3>{row.title}</h3><p>{row.requirement_title} / {row.project_id}</p>
          <p>Category: {row.category}. Saved status: {row.status}{row.stale ? ' - stale source, excluded from current count' : ''}.</p>
          <p style={{ whiteSpace: 'pre-wrap' }}>{row.rule}</p>
          <p>Requirement: {row.requirement_id}. Criterion: {row.acceptance_criterion_id}. Analysis: {row.analysis_run_id}.</p>
          <p>Saved at: {new Date(row.created_at).toLocaleString()}</p>
        </article>)}
        {cursor && <button className="low-btn" disabled={loading} onClick={() => setCursor(undefined)}>First page</button>}
        {review.next_cursor && <button className="low-btn" disabled={loading} onClick={() => setCursor(review.next_cursor!)}>Next page</button>}
        <p>Source: {review.card.provenance.source}. Observed at: {new Date(review.calculated_at).toLocaleString()}. Up to 50 saved records per page.</p>
      </>}
      <p>To extract proposals, review a saved requirement and explicitly run its configured RI analysis. No background model training, automatic validation or provider write is performed by this report.</p>
    </ModalShell>
  </section>;
};

export const DomainPatternsModal: React.FC<{ initialTab?: 'patterns' | 'train' | 'validate'; onClose: () => void }> = ({ initialTab = 'patterns', onClose }) => {
  const [sources, setSources] = useState(initialTab === 'train');
  return sources ? <EnhancementQueueModal onClose={onClose} /> : <SavedPatterns onClose={onClose} onSources={() => setSources(true)} />;
};
