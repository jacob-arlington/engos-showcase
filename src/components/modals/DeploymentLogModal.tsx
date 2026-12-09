import React, { useEffect, useRef, useState } from 'react';
import { Package } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { apiRequest } from '../../api/client';
import { useAppStore } from '../../store';

export const DeploymentLogModal: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, isAuthenticated, activeView } = useAppStore();
  const scope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, isAuthenticated, activeView]);
  const [openedScope] = useState(scope);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ key: string; card?: SeedCard; error?: string }>();
  const key = JSON.stringify([scope, revision]);
  const dialog = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => { if (scope !== openedScope) close.current(); }, [scope, openedScope]);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); close.current(); }
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current)) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); if (previous?.isConnected) previous.focus(); };
  }, []);
  useEffect(() => {
    if (scope !== openedScope) return;
    const controller = new AbortController();
    const load = async () => {
      if (!isAuthenticated || (!currentProjectId && !currentWorkspaceId)) throw new Error('Select an authorized project or workspace to view deployment history.');
      const response = await apiRequest<{ project_id: string | null; workspace_id: string; cards: SeedCard[] }>('/cards/live', {
        method: 'POST', signal: controller.signal,
        body: JSON.stringify({ project_id: currentProjectId || null, workspace_id: currentWorkspaceId || null, view: activeView, role: userRole, card_titles: ['Recent Deployments'] }),
      });
      const card = Array.isArray(response.cards) ? response.cards.find(item => item.title === 'Recent Deployments') : undefined;
      if (response.project_id !== (currentProjectId || null) || !response.workspace_id
        || (currentWorkspaceId && response.workspace_id !== currentWorkspaceId)
        || !card || card.provenance?.project_id !== response.project_id || card.provenance?.workspace_id !== response.workspace_id) {
        throw new Error('Deployment history did not match the selected scope.');
      }
      if (!card.metric.value.startsWith('N/A')) {
        const history = card.deployment_history;
        if (!history || !Number.isInteger(history.total) || history.total < 0 || Number(card.metric.value) !== history.total
          || !Array.isArray(history.entries) || history.entries.length !== Math.min(history.total, 50)
          || history.truncated !== (history.total > 50) || history.entries.some(entry =>
            !entry || !entry.project_id || (currentProjectId && entry.project_id !== currentProjectId)
            || !entry.resource_id || !['github', 'gitlab', 'argocd'].includes(entry.source)
            || !entry.deployment_id || !entry.target || !Number.isFinite(Date.parse(entry.observed_at)))) {
          throw new Error('Deployment history is incomplete or has invalid scope metadata. Refresh after syncing the selected sources.');
        }
      }
      if (!controller.signal.aborted) setResult({ key, card });
    };
    void load().catch(error => { if (!controller.signal.aborted) setResult({ key, error: error instanceof Error ? error.message : 'Deployment history unavailable.' }); });
    return () => controller.abort();
  }, [key, scope, openedScope, currentProjectId, currentWorkspaceId, activeView, userRole, isAuthenticated]);
  if (scope !== openedScope) return null;
  const current = result?.key === key ? result : undefined;
  const card = current?.card;
  const history = card?.deployment_history;
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Deployment Log" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Deployment Log" icon={<Package size={18} />} tabs={[]} activeTab="history" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProject || currentWorkspace || 'Selected scope'} - imported deployment history</p>
      <button className="low-btn" disabled={!current} onClick={() => setRevision(value => value + 1)}>Refresh evidence</button>
      {!current ? <p role="status">Loading current deployment history...</p> : current.error ? <p role="alert">{current.error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current deployment history for the selected scope.'}</p> : <>
          <h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p>
          {history?.total === 0 ? <p>No deployment records are retained in the complete selected inventories.</p> : <>
            <p>Showing {history?.entries.length} of {history?.total} retained records, newest first.{history?.truncated ? ' Only the newest 50 records are shown.' : ''}</p>
            <div style={{ overflowX: 'auto' }}><table className="dm-table"><caption>Selected provider deployment records</caption>
              <thead><tr><th scope="col">Deployment / project</th><th scope="col">Source / target</th><th scope="col">Provider timestamp</th><th scope="col">Reported outcome</th><th scope="col">Revision</th></tr></thead>
              <tbody>{history?.entries.map(entry => <tr key={JSON.stringify([entry.project_id, entry.resource_id, entry.source, entry.deployment_id])}>
                <th scope="row" style={{ overflowWrap: 'anywhere' }}>{entry.deployment_id}<br /><small>Project {entry.project_id}</small></th>
                <td style={{ overflowWrap: 'anywhere' }}>{entry.source}<br />{entry.target}</td><td>{entry.observed_at}</td>
                <td>{entry.status || 'Not reported'}</td><td style={{ overflowWrap: 'anywhere' }}>{entry.revision || 'Not reported'}</td>
              </tr>)}</tbody>
            </table></div>
          </>}
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source}</p><p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p></details>
        </>}
      <p>This is bounded imported history, not all-time history or authorization to release. Timestamps come from the provider's deployment or source-update metadata; missing outcomes are not success. Pipeline conclusions are not deployment outcomes.</p>
      <p>Refresh reads saved evidence. It does not deploy, roll back, retry a workflow or change provider state.</p>
    </ModalShell>
  </div>;
};
