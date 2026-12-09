import { useEffect, useRef } from 'react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

const csvCell = (value: string) => {
  const safe = /^[\s]*[=+\-@]/.test(value) ? `'${value}` : value;
  return `"${safe.replace(/"/g, '""')}"`;
};

export function DefectTrendModal({card, scopeName, loading, error, onRefresh, onClose}: {
  card?: SeedCard; scopeName: string; loading: boolean; error?: string;
  onRefresh: () => void; onClose: () => void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      if (event.shiftKey && (document.activeElement === controls[0] || document.activeElement === dialog.current)) {
        event.preventDefault(); controls.at(-1)?.focus();
      } else if (!event.shiftKey && document.activeElement === controls.at(-1)) {
        event.preventDefault(); controls[0]?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); if (previous?.isConnected) previous.focus(); };
  }, [onClose]);
  const exportCsv = () => {
    if (!card || loading || error) return;
    const rows = [
      ['Scope', scopeName], ['Metric', `${card.metric.value} ${card.metric.label}`],
      ['Description', card.description], ...(card.details ?? []).map(detail => [detail.label, detail.value]),
      ['Source', card.provenance?.source ?? 'Unavailable'], ['Calculation', card.provenance?.formula ?? 'Unavailable'],
      ['Calculated at', card.provenance?.calculated_at ?? 'Unavailable'],
    ];
    const url = URL.createObjectURL(new Blob([rows.map(row => row.map(csvCell).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a'); link.href = url; link.download = 'defect-trend.csv'; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <ModalShell title="Defect trend evidence" dialogLabel="Defect trend evidence" dialogRef={dialog} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
    <p>{scopeName} · changes between complete selected-source sync snapshots, not sprint-over-sprint results.</p>
    <div className="btn-row"><button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
      <button className="low-btn" disabled={loading || !!error || !card} onClick={exportCsv}>Export CSV</button></div>
    {loading ? <p role="status">Loading defect trend evidence...</p> : error ? <p role="alert">{error}</p> : !card ?
      <p role="status">No defect trend evidence is available for this scope.</p> : <>
        <h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p>
        {card.details?.length ? <table className="dm-table"><caption>Selected source snapshot comparisons</caption>
          <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
          <tbody>{card.details.map((detail, index) => <tr key={`${detail.label}-${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody>
        </table> : null}
        <details><summary>Calculation and provenance</summary><p>{card.provenance?.formula ?? 'Calculation unavailable.'}</p>
          <p>Source: {card.provenance?.source ?? 'unavailable'}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'unavailable'}</p></details>
      </>}
    <p>Changes in open defects are not a measure of severity, quality, or release readiness. Refresh reads saved evidence; it does not start a provider sync.</p>
  </ModalShell>;
}
