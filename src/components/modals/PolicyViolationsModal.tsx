import React from 'react';
import { SecurityFindingsModal } from './SecurityFindingsModal';

/** Legacy entry points review imported evidence; none applies a fix. */
export const PolicyViolationsModal: React.FC<{
  initialTab?: 'violations' | 'auto-fix' | 'cves';
  onClose: () => void;
}> = ({ onClose }) => <SecurityFindingsModal cardTitle="Policy Violations" onClose={onClose} />;
