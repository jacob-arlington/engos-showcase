import React, { useEffect, useRef } from 'react';
import { BarChart3 } from 'lucide-react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export const FlowAnalysisModal: React.FC<{
  mode?: 'flow' | 'bottleneck';
  card?: SeedCard;
  scopeName: string;
  loading: boolean;
  error?: string;
  onRefresh: () => void;
  onClose: () => void;
}> = ({ mode = 'flow', card, scopeName, loading, error, onRefresh, onClose }) => {
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), summary, [href], [tabindex="0"]') ?? []);
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); previous?.focus(); };
  }, [onClose]);
  const analysis = card?.flow_analysis;
  const bottleneck = card?.bottleneck_analysis;
  const title = mode === 'bottleneck' ? 'Bottleneck Report' : 'Flow Analysis';
  const available = mode === 'bottleneck' ? bottleneck : analysis;
  const details = mode === 'bottleneck'
    ? card?.details?.filter(detail => ['Current mapped stories', 'Completed mapped story cycles', 'Status transitions observed'].includes(detail.label))
    : card?.details;
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={title} icon={<BarChart3 size={16} />} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
      <p>{scopeName} — {mode === 'bottleneck' ? 'latest completed mapped story phases from complete imported history' : 'completed story cycles, rolling 30 days'}</p>
      <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
      {loading ? <p role="status">Loading current flow evidence…</p>
        : error ? <p role="alert">{error}</p>
        : !available ? <p role="status">{card?.provenance?.reason || card?.description || 'No current story-history evidence is available.'}</p>
        : <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">{mode === 'bottleneck' ? 'Longest observed phase' : 'Flow Efficiency'}</div><div className="dm-stat-val">{card?.metric.value}</div></div>
            {details?.map(detail => <div className="dm-stat" key={detail.label}>
              <div className="dm-stat-label">{detail.label}</div><div className="dm-stat-val">{detail.value}</div>
            </div>)}
          </div>
          {mode === 'bottleneck' && bottleneck && <table style={{ width: '100%', textAlign: 'left', borderSpacing: '10px' }}>
            <caption>Observed phase averages</caption>
            <thead><tr><th scope="col">Phase</th><th scope="col">Mean elapsed time</th><th scope="col">Evidence</th></tr></thead>
            <tbody>{bottleneck.phases.map(phase => <tr key={phase.phase}>
              <th scope="row">{phase.label}</th><td>{phase.duration}</td>
              <td>{phase.longest ? 'Longest observed (including ties)' : phase.mean_seconds === null ? 'No positive observed interval' : 'Observed'}</td>
            </tr>)}</tbody>
          </table>}
          {mode === 'bottleneck' && <p>Risk classification: {card?.details?.find(detail => detail.label === 'Risk classification')?.value ?? 'N/A'}</p>}
          {mode === 'flow' && analysis && <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', textAlign: 'left', borderSpacing: '10px' }}>
              <caption>Observed completed stories</caption>
              <thead><tr><th scope="col">Provider</th><th scope="col">Work item</th><th scope="col">Active</th><th scope="col">Waiting</th><th scope="col">Completed (UTC)</th></tr></thead>
              <tbody>{analysis.cycles.map(cycle => <tr key={`${cycle.resource_id}:${cycle.work_item_id}`}>
                <td>{cycle.source === 'azure_devops' ? 'Azure DevOps' : 'Jira'}</td>
                <th scope="row">{cycle.work_item_id}</th><td>{cycle.active_time}</td><td>{cycle.waiting_time}</td>
                <td>{cycle.completed_at.replace('T', ' ').replace('+00:00', ' UTC')}</td>
              </tr>)}</tbody>
            </table>
          </div>}
          {mode === 'flow' && analysis?.cycles_truncated && <p>Showing the latest 100 completed stories. Totals include all eligible stories.</p>}
          {mode === 'bottleneck' && <p>Only mapped phase intervals in observed completed cycles contribute. Direct To Do-to-Done stories do not provide an active-phase sample. Missing phases are not assumed to take zero time.</p>}
          <p>{card?.description}</p>
          <details><summary>Calculation and provenance</summary><p>{card?.provenance?.formula}</p>
            <p>Source: {card?.provenance?.source}</p><p>Calculated at: {card?.provenance?.calculated_at}</p>
            <p>Post-completion idle time is excluded. No target or productivity judgment is inferred.</p>
          </details>
        </>}
    </ModalShell>
  </div>;
};
