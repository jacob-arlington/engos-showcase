import React, { useEffect, useRef } from 'react';
import { Calendar } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';

export const UpcomingEvidenceModal: React.FC<{
  card?:SeedCard; scopeName:string; loading:boolean; error?:string; onRefresh:()=>void; onClose:()=>void;
}> = ({card, scopeName, loading, error, onRefresh, onClose}) => {
  const dialog=useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous=document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown=(event:KeyboardEvent) => {
      if(event.key==='Escape') { event.preventDefault(); onClose(); }
      if(event.key!=='Tab') return;
      const controls=Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary') ?? []);
      const first=controls[0], last=controls[controls.length-1];
      if(event.shiftKey && (document.activeElement===first || document.activeElement===dialog.current)) { event.preventDefault(); last?.focus(); }
      else if(!event.shiftKey && document.activeElement===last) { event.preventDefault(); first?.focus(); }
    };
    document.addEventListener('keydown',keydown);
    return () => { document.removeEventListener('keydown',keydown); if(previous?.isConnected) previous.focus(); };
  },[onClose]);
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label="Upcoming items" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Upcoming items" icon={<Calendar size={16} />} tabs={[]} activeTab="" onTabChange={() => undefined} onClose={onClose}>
      <p>{scopeName} - work-item due dates and meeting starts in the next 30 days</p>
      <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
      {loading ? <p role="status">Loading upcoming items...</p> : error ? <p role="alert">{error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current upcoming evidence is available.'}</p>
        : <><h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Upcoming evidence - up to eight items</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail,index)=><tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{overflowWrap:'anywhere'}}>{detail.value}</td></tr>)}</tbody>
          </table>
          {Number(card.metric.value)>8 && <p>Showing up to eight items from the complete count.</p>}
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source ?? 'Not reported'}</p><p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p></details>
        </>}
      <p>Only provider-reported due dates and scheduled meeting starts are included; these are not a delivery forecast.</p>
    </ModalShell>
  </div>;
};
