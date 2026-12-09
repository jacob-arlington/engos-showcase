import React from 'react';
import { FreshnessCoverageModal } from './FreshnessCoverageModal';

/** Show persisted requirements rather than a sample inbox or local-only assignments. */
export const BAStoryModal: React.FC<{initialTab?:'inbox'|'assigned'|'ready';onClose:()=>void}> = ({onClose}) => (
  <FreshnessCoverageModal onClose={onClose} notice="This is a read-only inventory of saved requirements and criteria. It does not assign, triage, approve or publish stories." />
);
