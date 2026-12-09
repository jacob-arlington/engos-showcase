import React, { useEffect, useRef, useState } from 'react';
import { BarChart3 } from 'lucide-react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';
import { SprintReleaseLinks } from './SprintReleaseLinks';

export const SprintEvidenceModal: React.FC<{
  mode: 'velocity' | 'sprint' | 'current'; card?: SeedCard; scopeName: string; projectId?: string | null;
  loading: boolean; error?: string; onRefresh: () => void; onClose: () => void;
}> = ({ mode, card, scopeName, projectId, loading, error, onRefresh, onClose }) => {
  const dialog = useRef<HTMLDivElement>(null);
  const [linkRefresh, setLinkRefresh] = useState(0);
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), select:not(:disabled), summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); previous?.focus(); };
  }, [onClose]);
  const title = mode === 'velocity' ? 'Velocity Chart' : mode === 'current' ? 'Current Sprints' : 'Sprint Report';
  const evidence = card?.velocity_analysis;
  const maximum = Math.max(1, ...evidence?.history.map(sample => sample.completed_points) ?? []);
  return <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} data-api-live-action="true">
    <ModalShell title={title} icon={<BarChart3 size={16} />} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
      <p>{scopeName} - {mode === 'current' ? 'current selected sprint and iteration evidence' : 'latest eligible closed sprints / past iterations'}</p>
      <button className="low-btn" onClick={() => { setLinkRefresh(value => value + 1); onRefresh(); }} disabled={loading}>Refresh evidence</button>
      {loading ? <p role="status">Loading current sprint evidence...</p>
        : error ? <p role="alert">{error}</p>
        : mode === 'current' ? !card || card.metric.value === 'N/A'
          ? <p role="status">{card?.provenance?.reason || card?.description || 'No current sprint evidence is available.'}</p>
          : <><h3>{card.metric.value} {card.metric.label}</h3><p>{card.description}</p>
            <table><caption>Current sprint evidence</caption><tbody>{card.details?.map((detail, index) =>
              <tr key={`${detail.label}-${index}`}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody></table>
            <details><summary>Calculation and provenance</summary><p>{card.provenance?.formula}</p><p>Source: {card.provenance?.source}</p></details></>
        : !evidence ? <p role="status">{card?.provenance?.reason || card?.description || 'No current sprint evidence is available.'}</p>
        : <>
          <h3>Mean completed velocity: {card?.metric.value}</h3>
          <p>This Sprint: {evidence.current.summary}</p>
          <p>Last Sprint: {card?.details?.find(detail => detail.label === 'Last Sprint')?.value ?? 'N/A'}</p>
          {mode === 'sprint' && <>
            <p>Active sprint scopes: {evidence.current.sprint_count ?? 'N/A'}; completed current items: {evidence.current.completed_items ?? 'N/A'}</p>
            <p>Carry-over: {evidence.current.carryover_count ?? 'N/A'} current {evidence.current.carryover_count === 1 ? 'item' : 'items'} from a prior sprint. This does not mean they are still unfinished.</p>
          </>}
          <p>{card?.description}</p>
          {mode === 'velocity' && <figure style={{ margin: '16px 0' }}>
            <figcaption>Completed {evidence.unit} per eligible sprint / iteration (oldest to newest)</figcaption>
            {[...evidence.history].reverse().map(sample => <div key={`${sample.resource_id}:${sample.sprint_id}`} style={{ marginTop: 12 }}>
              <div>{sample.source === 'jira' ? 'Jira' : 'Azure DevOps'} - {sample.team} / {sample.name}: {sample.completed_points} {evidence.unit}</div>
              <meter min={0} max={maximum} value={sample.completed_points} style={{ width: '100%' }} aria-label={`${sample.team} / ${sample.name}: ${sample.completed_points} ${evidence.unit}`} />
            </div>)}
          </figure>}
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', textAlign: 'left', borderSpacing: 10 }}>
            <caption>Eligible historical sprint evidence</caption>
            <thead><tr><th scope="col">Provider / board or team</th><th scope="col">Sprint / iteration</th><th scope="col">Completed {evidence.unit}</th><th scope="col">Boundary (UTC)</th></tr></thead>
            <tbody>{evidence.history.map(sample => <tr key={`${sample.resource_id}:${sample.sprint_id}`}>
              <td>{sample.source === 'jira' ? 'Jira' : 'Azure DevOps'} / {sample.team}</td><th scope="row">{sample.name}</th>
              <td>{sample.completed_points}</td><td>{sample.completed_at.replace('T', ' ')} ({sample.boundary_basis})</td>
            </tr>)}</tbody>
          </table></div>
          {evidence.history_truncated && <p>Showing the latest 100 samples; the mean includes all eligible samples.</p>}
          <details><summary>Calculation and provenance</summary><p>{card?.provenance?.formula}</p>
            <p>Source: {card?.provenance?.source}</p><p>Calculated at: {card?.provenance?.calculated_at}</p>
            <p>Latest 12 eligible closed sprints per selected board/team. Different estimate units are never combined. Missing estimates are not zero; live current points are not historical close-boundary points.</p>
          </details>
        </>}
      {mode === 'current' && projectId && <SprintReleaseLinks projectId={projectId} refreshSignal={linkRefresh} onChanged={onRefresh} />}
      </ModalShell>
  </div>;
};
