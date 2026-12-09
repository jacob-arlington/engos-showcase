import React, { useState } from 'react';
import { Briefcase, Link2, RotateCw, Users } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import { useCardSeeds, type SeedCard } from '../ui/ApiSeedSurface';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';

export const PlatformModal: React.FC<{ onClose: () => void }> = ({ onClose }) => {
  const [tab, setTab] = useState('platform');
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace}=useAppStore();
  const {active,dialogRef}=useScopedDialog(currentProjectId,onClose);
  const seeds=useCardSeeds();
  const scoped=(title:string):SeedCard|undefined=>{
    const card=seeds?.status==='ready'?seeds.cardsByTitle[title]:undefined;
    return card && (currentProjectId ? card.provenance?.project_id===currentProjectId : !!currentWorkspaceId && card.provenance?.project_id==null)
      && (!currentWorkspaceId || card.provenance?.workspace_id===currentWorkspaceId) ? card : undefined;
  };
  const evidence=(title:string)=>{
    const card=scoped(title);
    return <section key={title} className="dm-card" aria-label={`${title} evidence`}>
      <div className="dm-card-head"><h3 className="dm-card-title">{title}</h3><span>{card?.metric.value ?? 'N/A'} · {card?.metric.label ?? 'evidence unavailable'}</span></div>
      <p>{card?.description ?? (seeds?.status==='loading'?'Loading current evidence...':seeds?.status==='error'?'Live evidence is unavailable.':'Select an authorized project or workspace and refresh.')}</p>
      {card?.status_line && <p>{card.status_line}</p>}
      {card?.details?.map((detail,index)=><div className="dm-line-item" key={`${detail.label}:${index}`}><span>{detail.label}</span><span>{detail.value}</span></div>)}
    </section>;
  };
  if(!active)return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Platform health evidence" tabIndex={-1} style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Platform health evidence" icon={<RotateCw size={16}/>} tabs={[
      {id:'platform',label:'Platform',icon:<Briefcase size={13}/>},
      {id:'users',label:'Users',icon:<Users size={13}/>},
      {id:'integrations',label:'Integrations',icon:<Link2 size={13}/>},
    ]} activeTab={tab} onTabChange={setTab} onClose={onClose}>
      <p>{currentWorkspaceId ? `${currentWorkspace} / ${currentProjectId ? currentProject : 'All workspace projects'}` : 'No workspace selected'} · current authorized scope.</p>
      <p>Read-only evidence. API and database reachability does not establish uptime, incidents, security, or overall platform health.</p>
      <button className="low-btn" disabled={!seeds || seeds.status==='loading'} onClick={()=>seeds?.refresh()}>Refresh evidence</button>
      <div className="dm-card-list" style={{marginTop:12}}>
        {tab==='platform' && <>{evidence('Platform Health')}{evidence('Workspace Overview')}</>}
        {tab==='users' && evidence('Workspace Members')}
        {tab==='integrations' && evidence('Integrations')}
      </div>
    </ModalShell>
  </section>;
};
