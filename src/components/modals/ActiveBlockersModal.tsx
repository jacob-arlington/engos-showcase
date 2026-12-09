import React, { useEffect, useRef } from 'react';
import { AlertTriangle } from 'lucide-react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export const ActiveBlockersModal: React.FC<{
  card?: SeedCard; scopeName: string; loading: boolean; error?: string;
  onRefresh: () => void; onClose: () => void;
}> = ({ card, scopeName, loading, error, onRefresh, onClose }) => {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); previous?.focus(); };
  }, [onClose]);
  const items = card?.details?.filter(item => item.label === 'Blocked work item') ?? [];
  const additional = card?.details?.find(item => item.label === 'Additional blocked items');
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Active blocker evidence" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Active blocker evidence" icon={<AlertTriangle size={16} />} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
      <p>{scopeName} · selected Jira and Azure DevOps work-item inventories</p>
      <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
      {loading ? <p role="status">Loading current blocker evidence...</p> : error ? <p role="alert">{error}</p>
        : !card || String(card.metric.value).startsWith('N/A') ? <p>{card?.description ?? 'Blocker evidence is unavailable for this scope.'}</p>
        : <>
          <p>{card.metric.value} {card.metric.label}</p><p>{card.description}</p>
          {items.length ? <ul>{items.map((item, index) => <li key={`${item.value}-${index}`}>{item.value}</li>)}</ul>
            : <p>No current blocked work items in the selected inventories.</p>}
          {additional && <p>{additional.value} additional blocked items are not shown.</p>}
          <p>Calculated at: {card.provenance?.calculated_at ?? 'unavailable'}. This is a read-only snapshot; it does not change or escalate provider work.</p>
        </>}
    </ModalShell>
  </div>;
};
