import React from 'react';
import { FreshnessCoverageModal } from './FreshnessCoverageModal';

export const ACGeneratorModal: React.FC<{initialTab?:'pending'|'batch'|'history';onClose:()=>void}> = ({onClose}) => (
  <FreshnessCoverageModal onClose={onClose} notice="This review shows saved requirement-to-criterion links. It does not generate or batch-approve criteria; open a saved requirement in RI to review its criteria." />
);
