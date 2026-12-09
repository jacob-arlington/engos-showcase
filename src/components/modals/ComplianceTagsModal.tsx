import React from 'react';
import {ShieldCheck} from 'lucide-react';
import {useAppStore} from '../../store';
import {useScopedDialog} from '../../hooks/useScopedDialog';
import {useCardSeeds} from '../ui/ApiSeedSurface';
import {ModalShell} from '../ui/ModalShell';

export const ComplianceTagsModal: React.FC<{initialTab?:'overview'|'audit'|'manage';onClose:()=>void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace} = useAppStore();
  const {active,dialogRef} = useScopedDialog(currentProjectId,onClose);
  const seeds = useCardSeeds();
  const candidate = seeds?.status === 'ready' ? seeds.cardsByTitle['Compliance Tags'] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Configured compliance frameworks" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Configured compliance frameworks" icon={<ShieldCheck size={16}/>} tabs={[]} activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProjectId ? currentProject : currentWorkspace || 'Selected workspace'} - saved configuration</p>
      <button className="low-btn" disabled={!seeds || seeds.status === 'loading'} onClick={() => seeds?.refresh()}>Refresh evidence</button>
      {!seeds || seeds.status === 'loading' ? <p role="status">Loading configured frameworks...</p>
        : seeds.status === 'error' ? <p role="alert">{seeds.message}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No configured framework evidence for this scope.'}</p>
        : <><h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Saved framework configuration</caption><thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail,index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody></table>
          <p>{card.provenance?.formula}</p></>}
      <p>Configured framework names are not evidence of compliance or control effectiveness. This view does not assign tags or change requirements.</p>
    </ModalShell>
  </section>;
};
