import React, { useCallback, useEffect, useState } from 'react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { apiRequest } from '../../api/client';

export const BACompletenessModal: React.FC<{ initialTab?: 'overview' | 'by-project' | 'gaps'; onClose: () => void }> = ({ initialTab = 'overview', onClose }) => {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, activeView, userRole } = useAppStore();
  const { active, isCurrent, startRead, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [tab, setTab] = useState<string>(initialTab);
  const [cards, setCards] = useState<SeedCard[]>();
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    if (!isCurrent()) return;
    const signal = startRead();
    setCards(undefined); setError(''); setLoading(true);
    try {
      if (!currentWorkspaceId) throw new Error('Select an authorized workspace or project first.');
      const response = await apiRequest<{ project_id: string | null; workspace_id: string; cards: SeedCard[] }>('/cards/live', {
        method: 'POST', signal, cache: 'no-store',
        body: JSON.stringify({ project_id: currentProjectId, workspace_id: currentWorkspaceId, view: activeView, role: userRole, card_titles: ['Completeness Score', 'Enhancement Queue'] }),
      });
      if (response.project_id !== currentProjectId || response.workspace_id !== currentWorkspaceId || !Array.isArray(response.cards)) throw new Error('Readiness evidence did not match the selected scope.');
      for (const title of ['Completeness Score', 'Enhancement Queue']) {
        const card = response.cards.find(item => item.title === title);
        if (!card || card.provenance?.project_id !== currentProjectId || card.provenance?.workspace_id !== currentWorkspaceId) throw new Error('Readiness evidence did not match the selected scope.');
      }
      if (!signal.aborted && isCurrent()) setCards(response.cards);
    } catch (cause) {
      if (!signal.aborted && isCurrent()) setError(cause instanceof Error ? cause.message : 'Saved readiness evidence unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, activeView, userRole, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  const card = cards?.find(item => item.title === (tab === 'gaps' ? 'Enhancement Queue' : 'Completeness Score'));
  return <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Requirements readiness review" data-api-live-action="true" style={{ position: 'fixed', inset: 0, zIndex: 1000 }}>
    <ModalShell title="Requirements readiness review" tabs={[{ id: 'overview', label: 'Readiness' }, { id: 'by-project', label: 'Selected scope' }, { id: 'gaps', label: 'Saved refinement gaps' }]} activeTab={tab} onTabChange={setTab} onClose={onClose}>
      <p>{currentWorkspace} / {currentProjectId ? currentProject : 'All workspace projects'}</p>
      <p>RI Readiness v1 measures saved title/narrative, non-empty criteria, completed analysis and absence of open conflicts. It does not certify approval, criterion quality, UAT or release readiness.</p>
      <button className="low-btn" disabled={loading} onClick={() => void load()}>Refresh saved evidence</button>
      {loading && <p role="status">Reading saved readiness evidence...</p>}
      {error && <p role="alert">{error}</p>}
      {card && <>
        <h3>{card.metric.value} {card.metric.label}</h3>
        <p>{card.description}</p><p>{card.status_line}</p>
        {card.provenance?.reason && <p>{card.provenance.reason}</p>}
        <table className="dm-table"><caption>{tab === 'gaps' ? 'Saved refinement summary and bounded examples' : 'Current selected-scope readiness evidence'}</caption>
          <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
          <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{ overflowWrap: 'anywhere' }}>{detail.value}</td></tr>)}</tbody>
        </table>
        <p>Source: {card.provenance?.source}. Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}.</p>
        <p>{card.provenance?.formula}</p>
      </>}
      {tab === 'by-project' && <p>This is the selected project or weighted workspace inventory, not an average of invented per-project scores. Select a project in the workspace selector for its own result.</p>}
      {tab === 'gaps' && <p>Examples are bounded by the API; they are not the complete requirement list. Missing analysis is a saved workflow gap, not proof of a defective requirement.</p>}
      <p>Read-only review. Refresh does not generate or approve criteria, fix requirements, invoke a model or write to providers. No historical trend or missing-criterion quantity is inferred.</p>
    </ModalShell>
  </section>;
};
