import React, {useEffect, useState} from 'react';
import {useAppStore} from '../../store';
import {useCardSeeds} from '../ui/ApiSeedSurface';
import {CoverageReportModal} from './CoverageReportModal';
import {CodeReviewQueueModal} from './CodeReviewQueueModal';
import {FreshnessCoverageModal} from './FreshnessCoverageModal';

const CoverageEvidence: React.FC<{onClose:()=>void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,currentEnvironment,userRole,userName,authSubject,authMode,isAuthenticated,activeView} = useAppStore();
  const scope = JSON.stringify([currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,currentEnvironment,userRole,userName,authSubject,authMode,isAuthenticated,activeView]);
  const [openedScope] = useState(scope);
  const seeds = useCardSeeds();
  useEffect(() => { if (scope !== openedScope) onClose(); },[scope,openedScope,onClose]);
  if (scope !== openedScope) return null;
  const candidate = seeds?.status === 'ready' ? seeds.cardsByTitle['Test Coverage'] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  return <CoverageReportModal card={card} scopeName={currentProject || currentWorkspace || 'Selected scope'}
    loading={!seeds || seeds.status === 'loading'} error={seeds?.status === 'error' ? seeds.message : undefined}
    onRefresh={() => seeds?.refresh()} onClose={onClose} />;
};

export const ArtifactTraceabilityModal: React.FC<{initialTab?:'trace'|'prs'|'coverage';onClose:()=>void}> = ({initialTab='trace',onClose}) => {
  if (initialTab === 'prs') return <CodeReviewQueueModal onClose={onClose} />;
  if (initialTab === 'coverage') return <CoverageEvidence onClose={onClose} />;
  return <FreshnessCoverageModal onClose={onClose} notice="These saved requirement-to-criterion links do not establish a commit, pull-request, test-execution or deployment chain." />;
};
