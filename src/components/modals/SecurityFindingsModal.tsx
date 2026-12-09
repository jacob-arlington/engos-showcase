import React, { useEffect, useRef, useState } from 'react';
import { ShieldAlert } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { apiRequest } from '../../api/client';
import { useAppStore } from '../../store';

type SecurityCardTitle = 'Security Findings' | 'Security Scan Results' | 'Static Analysis' | 'Policy Violations';
type Result = { key: string; card?: SeedCard; error?: string };

export const SecurityFindingsModal: React.FC<{ cardTitle?: SecurityCardTitle; onClose: () => void }> = ({ cardTitle = 'Security Findings', onClose }) => {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated, activeView } = useAppStore();
  const scope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName, authSubject, authMode, isAuthenticated, activeView]);
  const [openedScope] = useState(scope);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<Result>();
  const key = JSON.stringify([scope, cardTitle, revision]);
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
    setResult(undefined);
    const load = async () => {
      if (!currentProjectId && !currentWorkspaceId) throw new Error('Select an authorized project or workspace to view security evidence.');
      const response = await apiRequest<{ project_id: string | null; workspace_id: string; cards: SeedCard[] }>('/cards/live', {
        method: 'POST', signal: controller.signal,
        body: JSON.stringify({ project_id: currentProjectId || null, workspace_id: currentWorkspaceId || null, view: activeView, role: userRole, card_titles: [cardTitle] }),
      });
      const card = Array.isArray(response.cards) ? response.cards.find(item => item.title === cardTitle) : undefined;
      if (response.project_id !== (currentProjectId || null) || !response.workspace_id
        || (currentWorkspaceId && response.workspace_id !== currentWorkspaceId)
        || !card || card.provenance?.project_id !== response.project_id || card.provenance?.workspace_id !== response.workspace_id) {
        throw new Error('Security evidence did not match the selected scope.');
      }
      if (!controller.signal.aborted) setResult({ key, card });
    };
    void load().catch(error => { if (!controller.signal.aborted) setResult({ key, error: error instanceof Error ? error.message : 'Security evidence unavailable.' }); });
    return () => controller.abort();
  }, [key, scope, openedScope, cardTitle, currentProjectId, currentWorkspaceId, activeView, userRole]);
  if (scope !== openedScope) return null;
  const current = result?.key === key ? result : undefined;
  const card = current?.card;
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={cardTitle} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={cardTitle} icon={<ShieldAlert size={18} />} tabs={[]} activeTab="report" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProject || currentWorkspace || 'Selected scope'} - imported security evidence</p>
      {cardTitle === 'Policy Violations' && <>
        <p>This card counts imported security findings. It does not evaluate custom policy compliance.</p>
        <p>Automatic remediation is unavailable. EngOS has no connected fix workflow for this report; no fix suggestions, confidence scores or CVE inventory are generated here.</p>
      </>}
      <button className="low-btn" disabled={!current} onClick={() => setRevision(value => value + 1)}>Refresh evidence</button>
      {!current ? <p role="status">Loading current security evidence...</p> : current.error ? <p role="alert">{current.error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current imported security evidence.'}</p> : <>
          <h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          {card.metric.value === '0' && <p>Zero reported findings is not proof of clean code or absence of exploitable vulnerabilities.</p>}
          <table className="dm-table"><caption>Imported finding summary and scan metadata</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{ overflowWrap: 'anywhere' }}>{detail.value}</td></tr>)}</tbody>
          </table>
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source}</p><p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p></details>
        </>}
      <p>This is the imported source-reported summary, not a live scan, a security grade, a release authorization or proof of deployed exploitability. Scanner warnings and source boundaries may limit coverage. Suppression and severity semantics are those of the reported source.</p>
      <p>Refresh reads saved evidence. No scan, automatic fix, alert dismissal, policy change or provider write is performed.</p>
    </ModalShell>
  </div>;
};
