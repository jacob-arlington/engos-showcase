import { useEffect, useRef, useState } from 'react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export function AIModelEvidenceModal({initialTab, route, usage, scopeName, loading, error, onRefresh, onClose}: {
  initialTab: 'route' | 'usage'; route?: SeedCard; usage?: SeedCard; scopeName: string;
  loading: boolean; error?: string; onRefresh: () => void; onClose: () => void;
}) {
  const [tab, setTab] = useState<'route' | 'usage'>(initialTab);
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
  const card = tab === 'route' ? route : usage;
  return <div data-api-live-action="true"><ModalShell title="AI route and usage" dialogLabel="AI route and usage" dialogRef={dialog}
    tabs={[{id:'route',label:'Route'}, {id:'usage',label:'Usage'}]} activeTab={tab}
    onTabChange={value => setTab(value as 'route' | 'usage')} onClose={onClose}>
    <p>{scopeName} · {tab === 'route' ? 'Server-managed route configuration.' : 'Saved provider usage records for this scope since tracking was enabled; records may include failed attempts.'}</p>
    <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
    {loading ? <p role="status">Loading AI evidence...</p> : error ? <p role="alert">{error}</p> : !card
      ? <p role="status">AI evidence is unavailable for this scope.</p> : <>
        <p>{card.metric.value} {card.metric.label}</p><p>{card.description}</p>
        {card.details?.length ? <dl>{card.details.map((detail, index) => <div key={`${detail.label}-${index}`}>
          <dt>{detail.label}</dt><dd>{detail.value}</dd>
        </div>)}</dl> : null}
        {tab === 'route' && <p>Configuration does not establish provider availability or cost.</p>}
        {tab === 'usage' && <p>Token counts and cost are shown only when reported; this is not a budget or a provider invoice.</p>}
        <details><summary>Calculation and provenance</summary><p>{card.provenance?.formula ?? 'Calculation is unavailable.'}</p>
          <p>Source: {card.provenance?.source ?? 'unavailable'}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'unavailable'}</p></details>
      </>}
  </ModalShell></div>;
}
