import React, {useEffect, useState} from 'react';
import {useAppStore} from '../../store';
import {useCardSeeds} from '../ui/ApiSeedSurface';
import {ScheduleEvidenceModal} from '../modals/ScheduleEvidenceModal';
import {GovernanceHandoffModal} from './GovernanceHandoffModal';

export type HandoffTab = 'signals' | 'branches' | 'milestones';

const TimelineEvidence: React.FC<{onClose:()=>void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,currentEnvironment,userRole,userName,authSubject,authMode,isAuthenticated,activeView} = useAppStore();
  const scope = JSON.stringify([currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,currentEnvironment,userRole,userName,authSubject,authMode,isAuthenticated,activeView]);
  const [openedScope] = useState(scope);
  const seeds = useCardSeeds();
  useEffect(() => { if (scope !== openedScope) onClose(); },[scope,openedScope,onClose]);
  if (scope !== openedScope) return null;
  const candidate = seeds?.status === 'ready' ? seeds.cardsByTitle['Delivery Timeline'] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  return <ScheduleEvidenceModal card={card} scopeName={currentProject || currentWorkspace || 'Selected scope'}
    loading={!seeds || seeds.status === 'loading'} error={seeds?.status === 'error' ? seeds.message : undefined}
    onRefresh={() => seeds?.refresh()} onClose={onClose} />;
};

export const HandoffDeliveryModal: React.FC<{initialTab?:HandoffTab;title?:string;onClose:()=>void}> = ({initialTab='signals',onClose}) => {
  if (initialTab === 'milestones') return <TimelineEvidence onClose={onClose} />;
  return <GovernanceHandoffModal initialTab={initialTab} onClose={onClose} />;
};
