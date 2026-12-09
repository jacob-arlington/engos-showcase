import React, { useCallback, useEffect, useState } from 'react';
import { Briefcase } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export const PortfolioModal: React.FC<{onClose: () => void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,activeView,userRole} = useAppStore();
  const {active,isCurrent,startRead,dialogRef} = useScopedDialog(currentProjectId,onClose);
  const [card,setCard] = useState<SeedCard>();
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const load = useCallback(async () => {
    if (!isCurrent()) return;
    const signal = startRead(); setCard(undefined); setLoading(true); setError('');
    try {
      if (!currentWorkspaceId) throw new Error('Select an authorized workspace or project to view portfolio evidence.');
      const response = await apiRequest<{project_id:string|null;workspace_id:string;cards:SeedCard[]}>('/cards/live', {
        method:'POST', signal,
        body:JSON.stringify({project_id:currentProjectId || null,workspace_id:currentWorkspaceId,view:activeView,role:userRole,card_titles:['Portfolio Health']}),
      });
      const found = response.cards?.find(item => item.title === 'Portfolio Health');
      if (response.project_id !== (currentProjectId || null) || response.workspace_id !== currentWorkspaceId
        || !found || found.provenance?.project_id !== response.project_id || found.provenance?.workspace_id !== currentWorkspaceId) {
        throw new Error('Portfolio evidence did not match the selected scope.');
      }
      if (!signal.aborted && isCurrent()) setCard(found);
    } catch (cause) {
      if (!signal.aborted && isCurrent()) setError(cause instanceof Error ? cause.message : 'Portfolio evidence unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  },[currentProjectId,currentWorkspaceId,activeView,userRole,isCurrent,startRead]);
  useEffect(() => { void load(); },[load]);
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Portfolio health evidence" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Portfolio health evidence" icon={<Briefcase size={16}/>} tabs={[]} activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProjectId ? currentProject : currentWorkspace || 'Selected workspace'} - saved portfolio evidence</p>
      <button className="low-btn" disabled={loading} onClick={() => void load()}>Refresh evidence</button>
      {loading ? <p role="status">Loading current portfolio evidence...</p> : error ? <p role="alert">{error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No portfolio health evidence is configured for this scope.'}</p>
        : <><h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Selected portfolio evidence</caption><thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail,index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody></table>
          <p>Source: {card.provenance?.source ?? 'Not reported'}. {card.provenance?.formula}</p></>}
      <p>Only configured, scope-matched portfolio evidence is shown. Refresh reads saved data; it does not generate a board report or assess unconnected projects.</p>
    </ModalShell>
  </section>;
};
