import React, { useEffect, useRef } from 'react';
import { Calendar } from 'lucide-react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export const ScheduleEvidenceModal: React.FC<{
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
  const tasks = [...(card?.tasks ?? [])].sort((a, b) => a.start.localeCompare(b.start) || a.end.localeCompare(b.end) || a.id.localeCompare(b.id));
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Timeline Analysis" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Timeline Analysis" icon={<Calendar size={16} />} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
      <p>{scopeName} - explicit planned work-item dates</p>
      <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
      {loading ? <p role="status">Loading current schedule evidence...</p>
        : error ? <p role="alert">{error}</p>
        : !card || card.metric.value === 'N/A' ? <p role="status">{card?.provenance?.reason || card?.description || 'No current schedule evidence is available.'}</p>
        : tasks.length === 0 ? <p role="status">No work items with valid planned start and end dates were returned.</p>
        : <>
          <h3>{card.metric.value} scheduled work items</h3>
          <p>{card.status_line}</p>
          <p>{card.description}</p>
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', textAlign: 'left', borderSpacing: 10 }}>
            <caption>Synced planned schedule</caption>
            <thead><tr><th scope="col">Work item</th><th scope="col">Planned start</th><th scope="col">Planned end</th></tr></thead>
            <tbody>{tasks.map(task => <tr key={task.id}>
              <th scope="row" style={{ overflowWrap: 'anywhere' }}>{task.name}</th><td>{task.start}</td><td>{task.end}</td>
            </tr>)}</tbody>
          </table></div>
          {Number(card.metric.value) > tasks.length && <p>Showing {tasks.length} returned items of {card.metric.value}; this is a bounded schedule sample.</p>}
          <details><summary>Source and limitations</summary>
            <p>{card.provenance?.formula}</p><p>Source: {card.provenance?.source}</p><p>Calculated at: {card.provenance?.calculated_at}</p>
            <p>Only explicit planned dates are shown. These are not actual completion dates, dependency or critical-path evidence, a delivery forecast, or a resource-allocation recommendation.</p>
          </details>
        </>}
    </ModalShell>
  </div>;
};
