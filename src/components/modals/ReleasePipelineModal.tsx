import React, { useEffect, useRef } from 'react';
import { ArrowRight } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { trustedPipelineRunUrl } from '../ui/trustedPipelineRunUrl';

export const ReleasePipelineModal: React.FC<{
  card?: SeedCard;
  scopeName: string;
  loading: boolean;
  error?: string;
  onRefresh: () => void;
  onClose: () => void;
  title?: string;
}> = ({ card, scopeName, loading, error, onRefresh, onClose, title = 'Release pipeline evidence' }) => {
  const dialog = useRef<HTMLDivElement>(null);
  const runs = card?.workflow_runs;
  const runTotal = card && /^\d+$/.test(card.metric.value) ? Number(card.metric.value) : null;
  const validRuns = runTotal !== null && Number.isSafeInteger(runTotal) && runs && Array.isArray(runs.items)
    && runs.total === runTotal && runs.truncated === (runTotal > 50) && runs.items.length === Math.min(runTotal, 50)
    && runs.items.every(item => item && typeof item.source_record_id === 'string' && item.source_record_id.length > 0
      && typeof item.id === 'string' && typeof item.title === 'string' && typeof item.project === 'string' && typeof item.provider === 'string'
      && typeof item.resource === 'string' && typeof item.status === 'string' && typeof item.result === 'string'
      && (item.updated_at === null || typeof item.updated_at === 'string') && (item.url === null || typeof item.url === 'string')
      && (item.source_resource === null || typeof item.source_resource === 'string'))
    && new Set(runs.items.map(item => item.source_record_id)).size === runs.items.length;
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); }
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); if (previous?.isConnected) previous.focus(); };
  }, [onClose]);
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}>
    <ModalShell title={title} icon={<ArrowRight size={16} />} tabs={[]} activeTab="evidence" onTabChange={() => undefined} onClose={onClose}>
      <p>{scopeName} - imported pipeline evidence</p>
      <button className="low-btn" disabled={loading} onClick={onRefresh}>Refresh evidence</button>
      {loading ? <p role="status">Loading current pipeline evidence...</p>
        : error ? <p role="alert">{error}</p>
        : !card || card.metric.value.startsWith('N/A') ? <p role="status">{card?.provenance?.reason || card?.description || 'No current pipeline evidence for the selected scope.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p><p>{card.status_line}</p>
          <table className="dm-table"><caption>Selected pipeline evidence</caption>
            <thead><tr><th scope="col">Evidence</th><th scope="col">Observed value</th></tr></thead>
            <tbody>{card.details?.map((detail, index) => <tr key={`${detail.label}:${index}`}><th scope="row">{detail.label}</th><td style={{overflowWrap:'anywhere'}}>{detail.value}</td></tr>)}</tbody>
          </table>
          {(card.workflow_runs || card.title === 'Workflow Execution Telemetry') && (validRuns ? <>
            <h3>Observed runs</h3>
            {runs.truncated && <p>Showing the newest 50 of {runTotal} observed runs.</p>}
            {runs.items.length ? <table className="dm-table"><caption>Runs in the selected imported windows</caption>
              <thead><tr><th scope="col">Run</th><th scope="col">Project / source</th><th scope="col">Status</th><th scope="col">Result</th><th scope="col">Updated</th></tr></thead>
              <tbody>{runs.items.map(item => { const url = trustedPipelineRunUrl(item); return <tr key={item.source_record_id}><td>{item.title} · {item.id}{url && <> · <a href={url} target="_blank" rel="noopener noreferrer" aria-label={`Open ${item.title} run ${item.id} in provider`}>Open in provider</a></>}</td><td>{item.project} · {item.provider} · {item.resource}</td><td>{item.status}</td><td>{item.result}</td><td>{item.updated_at ?? 'N/A'}</td></tr>; })}</tbody>
            </table> : <p>No runs were returned in the complete selected windows.</p>}
          </> : <p role="status">The run list does not match the reported count. Refresh before reviewing.</p>)}
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source ?? 'Not reported'}</p><p>{card.provenance?.formula}</p><p>Calculated at: {card.provenance?.calculated_at ?? 'Not reported'}</p></details>
        </>}
      <p>Pipeline runs are not deployment outcomes or release approvals. Refresh reads saved evidence and does not start a pipeline or deploy. Provider execution logs are not retained here.</p>
    </ModalShell>
  </div>;
};
