import React from 'react';
import {BAConflictModal} from './BAConflictModal';

/** Legacy conflict graph entries show saved conflicts, not invented dependency edges. */
export const DependencyGraphModal: React.FC<{initialTab?:'graph'|'conflicts'|'monitor';onClose:()=>void}> = ({onClose}) => (
  <BAConflictModal onClose={onClose} />
);
