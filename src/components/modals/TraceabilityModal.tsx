import React from 'react';
import { FreshnessCoverageModal } from './FreshnessCoverageModal';

export const TraceabilityModal: React.FC<{onClose: () => void; initialTab?: 'matrix' | 'gaps'}> = ({onClose,initialTab}) => (
  <FreshnessCoverageModal onClose={onClose} initialTab={initialTab === 'gaps' ? 'scan' : 'coverage'}
    notice="Requirement-to-test execution coverage is not established by these records. This review shows saved requirement-to-criterion links only." />
);
