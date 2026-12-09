import React, { useEffect, useRef } from 'react';
import { BarChart3 } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';

export const CoverageReportModal: React.FC<{
  card?: SeedCard; scopeName: string; loading: boolean; error?: string;
  onRefresh: () => void; onClose: () => void;
}> = ({ card, scopeName, loading, error, onRefresh, onClose }) => {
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
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Coverage Report" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Coverage Report" icon={<BarChart3 size={18} />} tabs={[]} activeTab="coverage" onTabChange={() => undefined} onClose={onClose}>
      <p>{scopeName} - imported code coverage evidence</p>
      <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
      {loading ? <p role="status">Loading current coverage evidence...</p> : error ? <p role="alert">{error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current coverage evidence for the selected scope.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3>
          <p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Imported coverage totals and report metadata</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{ overflowWrap: 'anywhere' }}>{detail.value}</td></tr>)}</tbody>
          </table>
          <details><summary>Source and measurement limits</summary>
            <p>Source: {card.provenance?.source ?? 'Not reported'}</p><p>{card.provenance?.formula}</p>
            <p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p>
          </details>
        </>}
      <p>Coverage describes only the measured files in imported reports, not whole-application coverage, test pass rate, requirement coverage or a quality score. Workspace percentages are weighted by measured line totals, not averaged percentages. Missing reports are not treated as zero. File-level uncovered lines are unavailable in the saved summary; they are not inferred.</p>
      <p>Refresh reads saved evidence; it does not run tests, add tests, change thresholds or start a provider workflow.</p>
    </ModalShell>
  </div>;
};
