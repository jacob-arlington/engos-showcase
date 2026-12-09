import React from 'react';
import { Code } from 'lucide-react';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';
import { CodeReviewQueueModal } from '../modals/CodeReviewQueueModal';
import { FreshnessCoverageModal } from '../modals/FreshnessCoverageModal';

export type CodeDeliveryTab = 'prs' | 'health' | 'trace';

const CodeHealthEvidence: React.FC<{onClose: () => void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace} = useAppStore();
  const {active,dialogRef} = useScopedDialog(currentProjectId,onClose);
  const seeds = useCardSeeds();
  const candidate = seeds?.status === 'ready' ? seeds.cardsByTitle['Code Health'] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Code health evidence" tabIndex={-1} data-api-live-action="true" style={{position:'fixed',inset:0,zIndex:1000}}>
    <ModalShell title="Code health evidence" icon={<Code size={16}/>} tabs={[]} activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{currentProjectId ? currentProject : currentWorkspace || 'Selected workspace'} - provider-reported evidence</p>
      <button className="low-btn" disabled={!seeds || seeds.status === 'loading'} onClick={() => seeds?.refresh()}>Refresh evidence</button>
      {!seeds || seeds.status === 'loading' ? <p role="status">Loading current evidence...</p>
        : seeds.status === 'error' ? <p role="alert">{seeds.message}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current code-health evidence for this scope.'}</p>
        : <><h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Provider-reported code health</caption><thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail,index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody></table>
          <p>{card.provenance?.formula}</p></>}
      <p>Refresh reads saved evidence; it does not change code, fix findings or establish a release decision.</p>
    </ModalShell>
  </section>;
};

export const CodeDeliveryModal: React.FC<{initialTab?:CodeDeliveryTab;title?:string;onClose:()=>void}> = ({initialTab='prs',onClose}) => {
  if (initialTab === 'prs') return <CodeReviewQueueModal onClose={onClose} />;
  if (initialTab === 'trace') return <FreshnessCoverageModal onClose={onClose} notice="This review shows saved requirement-to-criterion links only; it does not establish commit, pull-request or deployment traceability." />;
  return <CodeHealthEvidence onClose={onClose} />;
};
