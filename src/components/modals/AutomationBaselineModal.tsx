import { useCallback, useEffect, useId, useState } from 'react';
import { apiRequest } from '../../api/client';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

type Baseline = { project_id: string; workspace_id: string; can_manage: boolean; limitation: string; window_days: number; gaps: string[];
  activities: Array<{ id: string; label: string; successful_runs: number }>;
  baseline: null | { id: string; version: number; rationale: string; definition: { minutes: Record<string, number> }; approved_by: string; created_at: string } };

export function AutomationBaselineModal({ onClose }: { onClose: () => void }) {
  const id = useId(); const { currentProjectId } = useAppStore(); const seeds = useCardSeeds();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<Baseline | null>(null);
  const [minutes, setMinutes] = useState<Record<string, string>>({});
  const [rationale, setRationale] = useState('');
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [error, setError] = useState('');
  const load = useCallback(async () => {
    if (!currentProjectId || !isCurrent()) { setLoading(false); return; }
    const signal = startRead(); setLoading(true); setData(null); setError('');
    try {
      const result = await apiRequest<Baseline>(`/projects/${encodeURIComponent(currentProjectId)}/automation-baseline`, { signal });
      if (!result || result.project_id !== currentProjectId || !Array.isArray(result.activities)) throw new Error('Automation baseline did not match this project.');
      if (signal.aborted || !isCurrent()) return;
      setData(result); setRationale('');
      setMinutes(Object.fromEntries(Object.entries(result.baseline?.definition.minutes ?? {}).map(([key, value]) => [key, String(value)])));
    } catch (reason) { if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Automation baseline is unavailable.'); }
    finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  const busy = loading || saving;
  const chosen = Object.fromEntries(Object.entries(minutes).filter(([, value]) => value.trim() !== '').map(([key, value]) => [key, Number(value)]));
  const save = async () => {
    if (!currentProjectId || !data?.can_manage || !beginMutation()) return;
    setSaving(true); setError('');
    try {
      await apiRequest(`/projects/${encodeURIComponent(currentProjectId)}/automation-baseline`, { method: 'POST',
        body: JSON.stringify({ expected_version: data.baseline?.version ?? 0, rationale: rationale.trim(), definition: { minutes: chosen } }) });
      if (isCurrent()) { seeds?.refresh(); await load(); }
    } catch (reason) { if (isCurrent()) setError((reason instanceof Error ? reason.message : 'Baseline save failed.') + ' Refresh to verify its outcome.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={() => { if (!busy) onClose(); }}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} tabIndex={-1} onClick={event => event.stopPropagation()}>
      <header><h2 id={`${id}-title`}>Automation baseline</h2><button disabled={busy} onClick={onClose} aria-label="Close automation baseline">Close</button></header>
      <p>Declare how many minutes of manual work one successful automated run replaces. Run counts are measured; the minutes are your estimate and the card says so.</p>
      <button disabled={busy} onClick={() => void load()}>Refresh automation runs</button>
      {!currentProjectId && <p>Select a project to declare its baseline.</p>}
      {loading && <p role="status">Loading automation runs...</p>}{error && <p role="alert">{error}</p>}
      {data && <form onSubmit={event => { event.preventDefault(); void save(); }}>
        {data.baseline ? <p>Approved baseline: version {data.baseline.version} / {data.baseline.approved_by}.</p> : <p>No baseline is approved. Automation Impact stays N/A until one is.</p>}
        {data.gaps.map(gap => <p key={gap}>{gap}</p>)}
        {!data.can_manage && <p>Only an authorized workspace governance manager can approve a baseline.</p>}
        <h3>Manual minutes per successful run (last {data.window_days} days)</h3>
        {data.activities.map(row => <div key={row.id}>
          <label htmlFor={`${id}-${row.id}`}>{row.label} ({row.successful_runs} successful runs)</label>
          <input id={`${id}-${row.id}`} type="number" min={0.1} max={10080} step="any" placeholder="Not counted" disabled={busy || !data.can_manage}
            value={minutes[row.id] ?? ''} onChange={event => setMinutes(previous => ({ ...previous, [row.id]: event.target.value }))} />
        </div>)}
        <label htmlFor={`${id}-rationale`}>Approval rationale</label>
        <textarea id={`${id}-rationale`} required minLength={10} maxLength={2000} disabled={busy || !data.can_manage} value={rationale} onChange={event => setRationale(event.target.value)} />
        <button type="submit" disabled={busy || !data.can_manage || !Object.keys(chosen).length}>Approve baseline</button>
      </form>}
    </section>
  </div>;
}
