import React, { useEffect, useRef, useState } from 'react';
import { RefreshCw, ShieldOff } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import type { ReleaseGatePolicy } from '../../api/releaseGovernance';
import { apiRequest } from '../../api/client';
import { useAppStore } from '../../store';
import { GateOverridesModal } from '../release/GateOverridesModal';

type Tab = 'overrides' | 'audit' | 'policy';
type Result = { key: string; card?: SeedCard; policies?: ReleaseGatePolicy[]; error?: string };

export function GateOverrideLogModal({initialTab='overrides',onClose}:{initialTab?:Tab;onClose:()=>void}) {
  const [waivers,setWaivers]=useState(initialTab!=='audit');
  return waivers ? <GateOverridesModal initialTab={initialTab==='policy'?'policy':'requests'} onClose={onClose}/>
    : <GateAuditEvidenceModal onClose={onClose} onWaivers={()=>setWaivers(true)}/>;
}

export const GateAuditEvidenceModal: React.FC<{ onClose: () => void; onWaivers?:()=>void; auditOnly?: boolean }> = ({ onClose,onWaivers,auditOnly = false }) => {
  const { currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName } = useAppStore();
  const scope = JSON.stringify([currentProjectId, currentWorkspaceId, currentProject, currentWorkspace, currentEnvironment, userRole, userName]);
  const [openedScope] = useState(scope);
  const [tab, setTab] = useState<Tab>('audit');
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<Result>();
  const dialog = useRef<HTMLDivElement>(null);
  const key = JSON.stringify([scope, tab, revision]);

  useEffect(() => { if (scope !== openedScope) onClose(); }, [scope, openedScope, onClose]);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); }
      if (event.key !== 'Tab') return;
      const buttons = Array.from(dialog.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? []);
      const first = buttons[0], last = buttons[buttons.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current)) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', handleKey);
    return () => { document.removeEventListener('keydown', handleKey); if (previous?.isConnected) previous.focus(); };
  }, [onClose]);
  useEffect(() => {
    if (scope !== openedScope) return;
    const controller = new AbortController();
    setResult(undefined);
    const load = async () => {
      if (!currentProjectId && !currentWorkspaceId) throw new Error('Select an authorized project or workspace to view persisted evidence.');
      if (tab === 'policy') {
        if (!currentProjectId) throw new Error('Select one project to view its saved release gate policies.');
        const response = await apiRequest<{ project_id: string; policies: ReleaseGatePolicy[] }>(`/projects/${encodeURIComponent(currentProjectId)}/release-gate-policies`, { signal: controller.signal });
        if (response.project_id !== currentProjectId || !Array.isArray(response.policies)) throw new Error('Policy evidence did not match the selected project.');
        if (!controller.signal.aborted) setResult({ key, policies: response.policies });
      } else {
        const title = tab === 'audit' ? 'Audit Trail' : 'Gate Override Log';
        const response = await apiRequest<{ project_id?: string | null; workspace_id?: string | null; cards: SeedCard[] }>('/cards/live', {
          method: 'POST', signal: controller.signal,
          body: JSON.stringify({ project_id: currentProjectId || null, workspace_id: currentWorkspaceId || null, view: 'development', role: userRole, card_titles: [title] }),
        });
        const card = response.cards?.find(candidate => candidate.title === title);
        if ((currentProjectId ? response.project_id !== currentProjectId : !!response.project_id || response.workspace_id !== currentWorkspaceId) || !card
          || (card.provenance?.project_id && card.provenance.project_id !== currentProjectId)
          || (currentWorkspaceId && card.provenance?.workspace_id && card.provenance.workspace_id !== currentWorkspaceId)) {
          throw new Error('Audit evidence did not match the selected scope.');
        }
        if (!controller.signal.aborted) setResult({ key, card });
      }
    };
    void load().catch(error => { if (!controller.signal.aborted) setResult({ key, error: error instanceof Error ? error.message : 'Evidence unavailable.' }); });
    return () => controller.abort();
  }, [key, scope, openedScope, tab, currentProjectId, currentWorkspaceId, userRole]);

  if (scope !== openedScope) return null;
  const current = result?.key === key ? result : undefined;
  const card = current?.card;
  const available = card && !card.metric.value.startsWith('N/A');
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={auditOnly ? 'Audit evidence' : 'Gate Override Log'} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={auditOnly ? 'Audit evidence' : 'Gate Override Log'} icon={<ShieldOff size={18} />} tabs={auditOnly ? [] : [
      { id: 'overrides', label: 'Override history' }, { id: 'audit', label: 'Audit Trail' }, { id: 'policy', label: 'Saved policies' },
    ]} activeTab={tab} onTabChange={value => value==='overrides'?onWaivers?.():setTab(value as Tab)} onClose={onClose}>
      <p>{currentProject || currentWorkspace || 'Selected scope'} - read-only persisted evidence</p>
      <button className="low-btn" disabled={!current} onClick={() => setRevision(value => value + 1)}><RefreshCw size={14} /> Refresh evidence</button>
      {!current ? <p role="status">Loading persisted evidence...</p> : current.error ? <p role="alert">{current.error}</p> : current.policies ? <>
        <h3>{current.policies.length} saved release gate policies</h3>
        {!current.policies.length ? <p role="status">No saved release gate policies in this project.</p> : <table className="dm-table"><thead><tr><th>Gate</th><th>Family</th><th>Source</th><th>Rule</th></tr></thead><tbody>
          {current.policies.map((policy, index) => <tr key={index}><td>{policy.name}</td><td>{policy.family}</td><td>{policy.source}</td><td>{policy.operator === 'at_least' ? 'At least' : 'At most'} {policy.threshold}</td></tr>)}
        </tbody></table>}
        <p>Saved thresholds do not establish override authority, approvals or evidence that a gate passed. This dialog cannot change policies.</p>
      </> : !available ? <p role="status">{card?.provenance?.reason || card?.description || 'Persisted evidence is unavailable.'}</p> : <>
        <h3>{card.metric.value} {card.metric.label}</h3>
        {Number(card.metric.value) === 0 ? <p role="status">No persisted audit events in the selected scope.</p> : <table className="dm-table">
          <caption>Recent persisted event metadata and explicit category counts (bounded API sample)</caption>
          <thead><tr><th>Time or category</th><th>Persisted value</th></tr></thead><tbody>{card.details?.map((detail, index) => <tr key={index}><td>{detail.label}</td><td>{detail.value}</td></tr>)}</tbody>
        </table>}
        <p>Recent scoped audit metadata is a bounded sample, not the complete event history. Actor identities and event payloads are not returned.</p>
      </>}
      {!auditOnly && <p>Audit metadata does not establish gate waiver authority. Open Override history to review saved scoped requests and their independent decisions.</p>}
    </ModalShell>
  </div>;
};
