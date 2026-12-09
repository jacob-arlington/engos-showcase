import React, { useEffect, useRef } from 'react';
import { TrendingUp } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';

export const TestRunHistoryModal: React.FC<{
  card?: SeedCard;
  scopeName: string;
  loading: boolean;
  error?: string;
  onRefresh: () => void;
  onClose: () => void;
  mode?: 'history' | 'regression';
}> = ({ card, scopeName, loading, error, onRefresh, onClose, mode = 'history' }) => {
  const regression = mode === 'regression';
  const title = regression ? 'Regression suite evidence' : 'Test run history';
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
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={title} icon={<TrendingUp size={18} />} tabs={[]}
      activeTab="history" onTabChange={() => undefined} onClose={onClose}>
      <p>{scopeName} - imported test execution evidence</p>
      <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
      {loading ? <p role="status">Loading current test-run evidence...</p>
        : error ? <p role="alert">{error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current test-run evidence for the selected scope.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3>
          <p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>{regression ? 'Mapped regression evidence' : 'Persisted test-run summary and bounded history'}</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{ overflowWrap: 'anywhere' }}>{detail.value}</td></tr>)}</tbody>
          </table>
          <details><summary>Source and measurement limits</summary>
            <p>Source: {card.provenance?.source ?? 'Not reported'}</p>
            <p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p>
          </details>
        </>}
      <p>{regression
        ? 'Pass rate uses the latest completed runs for explicitly mapped regression suites or pipeline definitions. It does not measure whole-application coverage. Refresh reads saved evidence; it does not schedule or start a test run.'
        : 'Pass rate describes the imported test evidence, not whole-application coverage or an AI quality score. Missing prior runs and incomplete inventories are not treated as zero. Refresh reads saved evidence; it does not trigger a provider test run or an AI judge batch.'}</p>
    </ModalShell>
  </div>;
};
