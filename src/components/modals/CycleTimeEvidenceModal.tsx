import { useEffect, useRef } from 'react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export function CycleTimeEvidenceModal({card, scopeName, loading, error, onRefresh, onClose}: {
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
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary, [href], [tabindex="0"]') ?? []);
      if (event.shiftKey && (document.activeElement === controls[0] || document.activeElement === dialog.current)) {
        event.preventDefault(); controls.at(-1)?.focus();
      } else if (!event.shiftKey && document.activeElement === controls.at(-1)) {
        event.preventDefault(); controls[0]?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('keydown', onKey); previous?.focus(); };
  }, [onClose]);
  return <div data-api-live-action="true"><ModalShell title="Cycle time evidence" dialogLabel="Cycle time evidence" dialogRef={dialog} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
    <p>{scopeName} · Latest completed cycles from selected work-item history. This is not a historical trend or forecast.</p>
    <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
    {loading ? <p role="status">Loading cycle time evidence...</p> : error ? <p role="alert">{error}</p> : !card ?
      <p role="status">No evidence is available for this scope.</p> : <>
        <p>{card.metric.value} {card.metric.label}</p>
        <p>{card.description}</p>
        {card.details?.length ? <table><caption>Observed phases and sampled completed work items (up to six items)</caption>
          <thead><tr><th scope="col">Evidence</th><th scope="col">Value</th></tr></thead>
          <tbody>{card.details.map((item, index) => <tr key={`${item.label}-${index}`}><th scope="row">{item.label}</th><td>{item.value}</td></tr>)}</tbody>
        </table> : null}
        <details><summary>Calculation and provenance</summary><p>{card.provenance?.formula ?? 'Calculation is unavailable.'}</p>
          <p>Source: {card.provenance?.source ?? 'unavailable'}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'unavailable'}</p></details>
      </>}
  </ModalShell></div>;
}
