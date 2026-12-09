import React, {useEffect, useState} from 'react';
import {useAppStore} from '../../store';
import {useCardSeeds} from '../ui/ApiSeedSurface';
import {CollaborationReportModal} from './CollaborationReportModal';

export const ChannelMonitoringModal: React.FC<{initialTab?:'feed'|'triage'|'configure';onClose:()=>void}> = ({onClose}) => {
  const {currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,currentEnvironment,userRole,userName,authSubject,authMode,isAuthenticated,activeView} = useAppStore();
  const scope = JSON.stringify([currentProjectId,currentWorkspaceId,currentProject,currentWorkspace,currentEnvironment,userRole,userName,authSubject,authMode,isAuthenticated,activeView]);
  const [openedScope] = useState(scope);
  const seeds = useCardSeeds();
  useEffect(() => { if (scope !== openedScope) onClose(); },[scope,openedScope,onClose]);
  if (scope !== openedScope) return null;
  const candidate = seeds?.status === 'ready' ? seeds.cardsByTitle['Channel Monitoring'] : undefined;
  const card = candidate && (currentProjectId ? candidate.provenance?.project_id === currentProjectId
    : currentWorkspaceId && candidate.provenance?.project_id == null)
    && (!currentWorkspaceId || candidate.provenance?.workspace_id === currentWorkspaceId) ? candidate : undefined;
  return <CollaborationReportModal card={card} cardTitle="Channel Monitoring" scopeName={currentProject || currentWorkspace || 'Selected scope'}
    loading={!seeds || seeds.status === 'loading'} error={seeds?.status === 'error' ? seeds.message : undefined}
    notice="Individual channel signals and story creation are not connected here. This report shows only imported Slack activity aggregates."
    onRefresh={() => seeds?.refresh()} onClose={onClose} />;
};
