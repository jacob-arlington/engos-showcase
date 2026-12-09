import React from 'react';
import { FreshnessCoverageModal } from './FreshnessCoverageModal';

export const ACCoverageModal: React.FC<{onClose: () => void; initialTab?: 'coverage' | 'details' | 'generate'}> = ({onClose}) => (
  <FreshnessCoverageModal onClose={onClose} initialTab="coverage"
    notice="Criterion-to-test coverage is not established by these records. This review shows saved requirement-to-criterion links and does not generate tests." />
);
