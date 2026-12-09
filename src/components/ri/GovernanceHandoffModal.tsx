import { useCardSeeds } from '../ui/ApiSeedSurface';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { BranchVersionHealthModal } from '../modals/BranchVersionHealthModal';
import { GateOverrideLogModal } from '../modals/GateOverrideLogModal';
import { HandoffSignalsModal } from '../modals/HandoffSignalsModal';
import './GovernanceHandoffModal.css';

export type GovernanceHandoffTab = 'branches' | 'gates' | 'signals';

function GovernanceEvidence({ tab, onClose }: { tab: 'branches'|'gates'; onClose: () => void }) {
  const {currentProjectId,currentWorkspaceId}=useAppStore();
  const seeds=useCardSeeds();
  const {active,dialogRef}=useScopedDialog(currentProjectId,onClose);
  if(!active)return null;
  const card=(title:string)=>{
    const value=seeds?.status==='ready'?seeds.cardsByTitle[title]:undefined;
    return value&&value.provenance?.project_id===(currentProjectId||null)&&(!currentWorkspaceId||value.provenance?.workspace_id===currentWorkspaceId)?value:undefined;
  };
  return <section className="governance-evidence-dialog" ref={dialogRef} tabIndex={-1} role={tab==='branches'?'dialog':undefined} aria-label={tab==='branches'?'Governance branch evidence':undefined} data-api-live-action="true">
    {tab==='branches'?<BranchVersionHealthModal branchCard={card('Branch & Version Health')} releaseCard={card('Release Timeline')} onClose={onClose}/>:<GateOverrideLogModal initialTab="audit" onClose={onClose}/>}
  </section>;
}

export function GovernanceHandoffModal({initialTab='branches',onClose}: {initialTab?:GovernanceHandoffTab;title?:string;onClose:()=>void}) {
  return initialTab==='signals'?<HandoffSignalsModal onClose={onClose}/>:<GovernanceEvidence tab={initialTab} onClose={onClose}/>;
}
