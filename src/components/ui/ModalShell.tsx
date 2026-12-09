import React from 'react';
import { X } from 'lucide-react';
import './ModalShell.css';

export interface ModalTab {
  id: string;
  label: string;
  icon?: React.ReactNode;
}

interface ModalShellProps {
  title: string;
  icon?: React.ReactNode;
  tabs: ModalTab[];
  activeTab: string;
  onTabChange: (tab: string) => void;
  onClose: () => void;
  children: React.ReactNode;
  dialogLabel?: string;
  dialogRef?: React.Ref<HTMLDivElement>;
}

export const ModalShell: React.FC<ModalShellProps> = ({
  title,
  icon,
  tabs,
  activeTab,
  onTabChange,
  onClose,
  children,
  dialogLabel,
  dialogRef,
}) => {
  return (
    <div className="dm-overlay" onClick={onClose}>
      <div className="dm-shell" onClick={(e) => e.stopPropagation()} ref={dialogRef}
        role={dialogLabel ? 'dialog' : undefined} aria-modal={dialogLabel ? true : undefined}
        aria-label={dialogLabel} tabIndex={dialogLabel ? -1 : undefined}>
        <div className="dm-head">
          <div className="dm-head-left">
            {icon && <span className="dm-head-icon">{icon}</span>}
            <span>{title}</span>
          </div>
          <button className="dm-close" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>
        <div className="dm-tabs">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              className={activeTab === tab.id ? 'active' : ''}
              onClick={() => onTabChange(tab.id)}
            >
              {tab.icon}
              <span>{tab.label}</span>
            </button>
          ))}
        </div>
        <div className="dm-body">{children}</div>
      </div>
    </div>
  );
};
