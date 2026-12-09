import React, { useState, useRef, useEffect } from 'react';
import { ChevronDown } from 'lucide-react';
import { useAppStore } from '../../store';
import { useScrollbar } from '../../hooks/useScrollbar';
import { ROLES, ROLE_COLORS } from '../../data/views';
import type { RoleId } from '../../types';
import './RoleDropdown.css';

type RoleDropdownProps = {
  disabled?: boolean;
  onSelect?: (role: RoleId) => void;
};

export const RoleDropdown: React.FC<RoleDropdownProps> = ({ disabled = false, onSelect }) => {
  const { chatRole, setChatRole } = useAppStore();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const dropdownRef = useScrollbar<HTMLDivElement>();

  useEffect(() => {
    const h = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, []);

  return (
    <div className="role-wrap" ref={ref}>
      <button type="button" className="composer-model" onClick={() => setOpen(!open)}
        disabled={disabled} aria-label={`Chat role: ${chatRole}`} aria-haspopup="menu" aria-expanded={open}>
        <span>{chatRole}</span>
        <ChevronDown size={11} />
      </button>
      {open && (
        <div className="role-dropdown open scrollable" ref={dropdownRef} role="menu" aria-label="Chat roles">
          {ROLES.map(r => (
            <button
              key={r}
              type="button"
              className={`role-item ${chatRole === r ? 'selected' : ''}`}
              role="menuitemradio" aria-checked={chatRole === r}
              onClick={() => { (onSelect ?? setChatRole)(r as RoleId); setOpen(false); }}
            >
              <span className="role-dot" style={{ background: ROLE_COLORS[r] }} />
              {r}
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
