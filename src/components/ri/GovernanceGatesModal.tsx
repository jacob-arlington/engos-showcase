import React from 'react';
import {useAppStore} from '../../store';
import {useCardSeeds} from '../ui/ApiSeedSurface';
import {ReleaseGovernanceModal} from '../release/ReleaseGovernanceModal';
import {PolicyViolationsModal} from '../modals/PolicyViolationsModal';
import {EvidenceReportsModal} from '../modals/EvidenceReportsModal';

export type GovernanceTab = 'gates' | 'violations' | 'reports';

export const GovernanceGatesModal: React.FC<{initialTab?:GovernanceTab;onClose:()=>void}> = ({initialTab='gates',onClose}) => {
  const {currentProjectId} = useAppStore();
  const seeds = useCardSeeds();
  if (initialTab === 'violations') return <PolicyViolationsModal onClose={onClose} />;
  if (initialTab === 'reports') return <EvidenceReportsModal initialMode="reports" onClose={onClose} />;
  return <ReleaseGovernanceModal projectId={currentProjectId} onClose={onClose} onChanged={() => seeds?.refresh()} />;
};
