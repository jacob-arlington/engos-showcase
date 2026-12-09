import React from 'react';
import { SecurityFindingsModal } from './SecurityFindingsModal';

/** Legacy entry points show imported scan evidence, never sample compliance or secrets. */
export const SecurityModal: React.FC<{ onClose: () => void }> = ({ onClose }) => (
  <SecurityFindingsModal cardTitle="Security Scan Results" onClose={onClose} />
);
