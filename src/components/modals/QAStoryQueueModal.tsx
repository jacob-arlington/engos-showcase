import { useEffect, useRef } from 'react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export function QAStoryQueueModal({card, scopeName, loading, error, onRefresh, onClose}: {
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
  const evidence = card?.qa_stories;
  const total = card && /^\d+$/.test(card.metric.value) ? Number(card.metric.value) : null;
  const valid = total !== null && Number.isSafeInteger(total) && evidence && Array.isArray(evidence.items) && evidence.total === total
    && evidence.truncated === (total > 50) && evidence.items.length === Math.min(total, 50);
  return <ModalShell title="Stories in QA" dialogLabel="Stories in QA" dialogRef={dialog} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
    <p>{scopeName} · current stories whose exact source status maps to the QA phase.</p>
    <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
    {loading ? <p role="status">Loading QA stories...</p> : error ? <p role="alert">{error}</p> : !card ?
      <p role="status">No QA story evidence is available for this scope.</p> : total === null ? <p role="status">{card.provenance?.reason || card.description}</p> : !valid ?
      <p role="status">The saved QA story rows do not match the reported total. Refresh the source evidence before reviewing the queue.</p> : <>
        <h3>{total} {total === 1 ? 'story' : 'stories'} in QA</h3>
        {evidence.truncated && <p>Showing the first 50 of {total} stories.</p>}
        {total === 0 ? <p>No stories are currently mapped to QA in the selected complete inventory.</p> :
          <table className="dm-table"><caption>Current mapped QA stories</caption>
            <thead><tr><th scope="col">ID</th><th scope="col">Title</th><th scope="col">Source status</th><th scope="col">Source project</th><th scope="col">EngOS project</th></tr></thead>
            <tbody>{evidence.items.map((item, index) => <tr key={`${item.provider}-${item.source_project}-${item.id}-${index}`}><td>{item.id}</td><td>{item.title}</td><td>{item.status}</td><td>{item.provider} · {item.source_project}</td><td>{item.project}</td></tr>)}</tbody>
          </table>}
        <details><summary>Calculation and provenance</summary><p>{card.provenance?.formula ?? 'Calculation unavailable.'}</p>
          <p>Source: {card.provenance?.source ?? 'unavailable'}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'unavailable'}</p></details>
      </>}
    <p>A mapped QA status does not prove that testing has started, passed, or been approved. Refresh reads saved evidence and does not change provider work items.</p>
  </ModalShell>;
}
