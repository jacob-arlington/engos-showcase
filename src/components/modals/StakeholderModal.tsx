import { useCallback, useEffect, useState } from 'react';
import { Users } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export function StakeholderModal({onClose,onOpenApprovals}:{onClose:()=>void;onOpenApprovals:()=>void}) {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,activeView,userRole}=useAppStore();
  const {active,isCurrent,startRead,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const [card,setCard]=useState<SeedCard>();
  const [loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async()=>{
    if(!isCurrent())return;
    const signal=startRead();setCard(undefined);setLoading(true);setError('');
    try {
      if(!currentWorkspaceId)throw new Error('Select an authorized workspace or project to review sign-offs.');
      const response=await apiRequest<{project_id:string|null;workspace_id:string;cards:SeedCard[]}>('/cards/live',{
        method:'POST',signal,body:JSON.stringify({project_id:currentProjectId||null,workspace_id:currentWorkspaceId,view:activeView,role:userRole,card_titles:['Business Sign-off']})});
      const found=response.cards?.find(item=>item.title==='Business Sign-off');
      if(response.project_id!==(currentProjectId||null)||response.workspace_id!==currentWorkspaceId||!found||found.provenance?.project_id!==response.project_id||found.provenance?.workspace_id!==currentWorkspaceId)
        throw new Error('Sign-off evidence did not match the selected scope.');
      if(!signal.aborted&&isCurrent())setCard(found);
    }catch(cause){if(!signal.aborted&&isCurrent())setError(cause instanceof Error?cause.message:'Sign-off evidence unavailable.');}
    finally{if(!signal.aborted&&isCurrent())setLoading(false);}
  },[currentProjectId,currentWorkspaceId,activeView,userRole,isCurrent,startRead]);
  useEffect(()=>{void load();},[load]);
  if(!active)return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Stakeholder alignment evidence" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Stakeholder alignment evidence" icon={<Users size={16}/>} tabs={[]} activeTab="" onTabChange={()=>{}} onClose={onClose}>
      <p>{currentProjectId?currentProject:currentWorkspace||'No workspace selected'} · separate release sign-off evidence.</p>
      <p>Stakeholder alignment is unavailable until a stakeholder roster and requirement or release review mapping are configured. Release approvals do not establish that alignment.</p>
      <button className="low-btn" disabled={loading} onClick={()=>void load()}>Refresh sign-off evidence</button>
      {currentProjectId && <button className="low-btn" onClick={onOpenApprovals}>Open release approvals</button>}
      {loading?<p role="status">Loading saved sign-off evidence...</p>:error?<p role="alert">{error}</p>:!card||card.metric.value.startsWith('N/A')?<p role="status">{card?.description||'No Business Sign-off evidence is available.'}</p>:<>
        <h3>{card.metric.value} · {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
        {card.details?.length ? <table className="dm-table"><caption>Saved Business Sign-off evidence</caption><thead><tr><th scope="col">Evidence</th><th scope="col">Value</th></tr></thead><tbody>{card.details.map((detail,index)=><tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody></table> : null}
      </>}
      <p>Sending reminders and scheduling stakeholder reviews are not connected. This view does not send messages, create meetings, or approve a release.</p>
    </ModalShell>
  </section>;
}
