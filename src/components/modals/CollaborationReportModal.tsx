import React, { useEffect, useRef } from 'react';
import { Users } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';

export const CollaborationReportModal: React.FC<{
  card?: SeedCard;
  cardTitle: 'Team Collaboration' | 'Channel Monitoring' | 'Collaboration Rate';
  scopeName: string;
  loading: boolean;
  error?: string;
  notice?: string;
  onRefresh: () => void;
  onClose: () => void;
}> = ({ card, cardTitle, scopeName, loading, error, notice, onRefresh, onClose }) => {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); }
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current)) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); if (previous?.isConnected) previous.focus(); };
  }, [onClose]);
  const available = card && !card.metric.value.startsWith('N/A');
  const slack = cardTitle !== 'Collaboration Rate';
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Collaboration Report" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Collaboration Report" icon={<Users size={18} />} tabs={[]}
      activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{scopeName} - {slack ? 'Slack sampled thread activity' : 'Microsoft Teams aggregate participation'}</p>
      {notice && <p>{notice}</p>}
      <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
      {loading ? <p role="status">Loading current collaboration evidence...</p>
        : error ? <p role="alert">{error}</p>
        : !available ? <p role="status">{card?.provenance?.reason || card?.description || 'Select and sync an authorized collaboration source.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3>
          <p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Source-reported aggregate evidence</caption>
            <thead><tr><th scope="col">Measure</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody>
          </table>
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source ?? 'Not reported'}</p>
            <p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p>
          </details>
        </>}
      <p>{slack
        ? 'This is a bounded sample of provider-reported Slack thread activity, not total workspace activity, collaboration quality, or a people-performance score.'
        : 'This is opt-in aggregate Teams participation, not collaboration quality. Privacy suppression and source completeness rules still apply.'}</p>
      <p>No message bodies, participant identities, invitations or team-building changes are exposed by this report.</p>
    </ModalShell>
  </div>;
};
