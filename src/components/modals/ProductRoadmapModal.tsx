import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { getRoadmap, getRoadmapHistory, saveRoadmap, type RoadmapHistory, type RoadmapInitiative, type RoadmapInput, type RoadmapInventory } from '../../api/roadmap';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

const emptyDraft = (): RoadmapInput => ({ title: '', owner_id: '', strategic_outcome: '', outcome_reference: '', priority: 'medium',
  position: 0, target_start: '', target_end: '', status: 'planned', kind: 'product', outcome_metric: null, outcome_unit: null,
  baseline_value: null, target_value: null, actual_value: null });

export function ProductRoadmapModal({ onClose }: { onClose: () => void }) {
  const fieldId = useId();
  const { currentProjectId, currentWorkspaceId } = useAppStore();
  const seeds = useCardSeeds();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<RoadmapInventory | null>(null);
  const [draft, setDraft] = useState<RoadmapInput>(emptyDraft);
  const [target, setTarget] = useState<{ id: string; version: number } | null>(null);
  const [history, setHistory] = useState<RoadmapHistory | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const requestId = useRef(crypto.randomUUID());
  const load = useCallback(async (after?: string) => {
    if (!isCurrent()) return;
    const signal = startRead();
    setLoading(true); setData(null); setHistory(null); setTarget(null); setDraft(emptyDraft()); setError('');
    try {
      const response = await getRoadmap(currentProjectId, currentWorkspaceId, signal, after);
      if (!signal.aborted && isCurrent()) setData(response);
    } catch (reason) {
      if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Roadmap unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  const edit = (row: RoadmapInitiative) => {
    setTarget({ id: row.id, version: row.version }); setError('');
    setDraft({ title: row.title, owner_id: row.owner_id ?? '', strategic_outcome: row.strategic_outcome,
      outcome_reference: row.outcome_reference, priority: row.priority, position: row.position,
      target_start: row.target_start, target_end: row.target_end, status: row.status, kind: row.kind ?? 'product',
      outcome_metric: row.outcome_metric ?? null, outcome_unit: row.outcome_unit ?? null, baseline_value: row.baseline_value ?? null,
      target_value: row.target_value ?? null, actual_value: row.actual_value ?? null });
  };
  const showHistory = async (row: { project_id: string; id: string }, before?: number) => {
    if (!isCurrent()) return;
    const signal = startRead(); setHistory(null); setError(''); setLoading(true);
    try {
      const response = await getRoadmapHistory(row.project_id, row.id, signal, before);
      if (!signal.aborted && isCurrent()) setHistory(response);
    } catch (reason) {
      if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Roadmap history unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  };
  const save = async () => {
    if (!currentProjectId || !data?.can_manage || !beginMutation()) return;
    setSaving(true); setError('');
    try {
      const response = await saveRoadmap(currentProjectId, draft, target, requestId.current);
      if (!isCurrent()) return;
      if (response.project_id !== currentProjectId || response.workspace_id !== data.workspace_id || typeof response.id !== 'string'
          || !Number.isInteger(response.version) || target && (response.id !== target.id || response.version !== target.version + 1)) {
        throw new Error('The save response did not match this project or version. Refresh to verify the outcome.');
      }
      requestId.current = crypto.randomUUID(); seeds?.refresh(); await load();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'The save outcome is uncertain. Refresh before retrying.');
    } finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  const busy = loading || saving;
  return <div data-api-live-action="true" className="release-review-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <section ref={dialogRef} tabIndex={-1} className="release-review-dialog" role="dialog" aria-modal="true" aria-label="Product roadmap" onClick={event => event.stopPropagation()}>
      <header><h2>Product roadmap</h2><button onClick={onClose} aria-label="Close product roadmap">Close</button></header>
      <p>Record product initiatives, owners, priority/order, planned dates and strategic outcomes. References are operator-entered and are not fetched or verified. Completion is manually recorded; this register does not measure business impact or generate a strategy.</p>
      <button onClick={() => void load()} disabled={busy}>Refresh roadmap</button>
      {loading && <p role="status">Loading roadmap...</p>}
      {error && <p role="alert">{error}</p>}
      {data && <>
        <p>{data.total} recorded initiatives, including cancelled records. Changes retain version history. This is a current inventory; refresh after concurrent planning changes.</p>
        <p>{data.total - (data.summary.cancelled ?? 0)} non-cancelled recorded initiatives; {data.summary.cancelled ?? 0} cancelled.</p>
        {!currentProjectId && <p>Workspace roadmap is read-only. Select one project to add or edit initiatives.</p>}
        {currentProjectId && !data.can_manage && <p>Your actual workspace role can read this roadmap but cannot change it.</p>}
        {data.can_manage && <form onSubmit={event => { event.preventDefault(); void save(); }}>
          <h3>{target ? `Edit initiative (version ${target.version})` : 'Add initiative'}</h3>
          <label htmlFor={`${fieldId}-kind`}>Initiative type</label><select id={`${fieldId}-kind`} value={draft.kind} disabled={busy} onChange={event => setDraft(event.target.value === 'product'
            ? { ...draft, kind: 'product', outcome_metric: null, outcome_unit: null, baseline_value: null, target_value: null, actual_value: null }
            : { ...draft, kind: 'digital_transformation' })}>
            <option value="product">Product initiative</option><option value="digital_transformation">Digital transformation (measured outcome)</option>
          </select>
          {draft.kind === 'digital_transformation' && <fieldset><legend>Measured outcome</legend>
            <label htmlFor={`${fieldId}-metric`}>Outcome measure</label><input id={`${fieldId}-metric`} maxLength={120} required value={draft.outcome_metric ?? ''} disabled={busy} onChange={event => setDraft({ ...draft, outcome_metric: event.target.value })}/>
            <label htmlFor={`${fieldId}-unit`}>Unit</label><input id={`${fieldId}-unit`} maxLength={24} required value={draft.outcome_unit ?? ''} disabled={busy} onChange={event => setDraft({ ...draft, outcome_unit: event.target.value })}/>
            <label htmlFor={`${fieldId}-baseline_value`}>Baseline</label><input id={`${fieldId}-baseline_value`} type="number" step="any" required={true} value={draft.baseline_value ?? ''} disabled={busy} onChange={event => setDraft({ ...draft, baseline_value: event.target.value === '' ? null : event.target.valueAsNumber })}/>
            <label htmlFor={`${fieldId}-target_value`}>Target</label><input id={`${fieldId}-target_value`} type="number" step="any" required={true} value={draft.target_value ?? ''} disabled={busy} onChange={event => setDraft({ ...draft, target_value: event.target.value === '' ? null : event.target.valueAsNumber })}/>
            <label htmlFor={`${fieldId}-actual_value`}>Actual (leave blank until measured)</label><input id={`${fieldId}-actual_value`} type="number" step="any" required={false} value={draft.actual_value ?? ''} disabled={busy} onChange={event => setDraft({ ...draft, actual_value: event.target.value === '' ? null : event.target.valueAsNumber })}/>
          </fieldset>}
          <label htmlFor={`${fieldId}-title`}>Initiative title</label><input id={`${fieldId}-title`} value={draft.title} maxLength={180} required disabled={busy} onChange={event => setDraft({ ...draft, title: event.target.value })}/>
          <label htmlFor={`${fieldId}-owner`}>Owner</label><select id={`${fieldId}-owner`} value={draft.owner_id} required disabled={busy} onChange={event => setDraft({ ...draft, owner_id: event.target.value })}>
            <option value="">Choose an active workspace member</option>
            {draft.owner_id && !data.members.some(member => member.id === draft.owner_id) && <option value={draft.owner_id} disabled>Unavailable owner - choose a replacement</option>}
            {data.members.map(member => <option key={member.id} value={member.id}>{member.name} / {member.role}</option>)}
          </select>
          <label htmlFor={`${fieldId}-outcome`}>Strategic outcome</label><textarea id={`${fieldId}-outcome`} value={draft.strategic_outcome} maxLength={2000} required disabled={busy} onChange={event => setDraft({ ...draft, strategic_outcome: event.target.value })}/>
          <label htmlFor={`${fieldId}-reference`}>Strategy or outcome reference (HTTPS)</label><input id={`${fieldId}-reference`} type="url" value={draft.outcome_reference} maxLength={2000} required disabled={busy} onChange={event => setDraft({ ...draft, outcome_reference: event.target.value })}/>
          <label htmlFor={`${fieldId}-priority`}>Priority</label><select id={`${fieldId}-priority`} value={draft.priority} disabled={busy} onChange={event => setDraft({ ...draft, priority: event.target.value as RoadmapInput['priority'] })}>
            {(['critical','high','medium','low'] as const).map(priority => <option key={priority}>{priority}</option>)}
          </select>
          <label htmlFor={`${fieldId}-position`}>Planning order (lower first)</label><input id={`${fieldId}-position`} type="number" min={0} max={100000} step={1} required value={draft.position} disabled={busy} onChange={event => setDraft({ ...draft, position: event.target.valueAsNumber })}/>
          <label htmlFor={`${fieldId}-start`}>Target start</label><input id={`${fieldId}-start`} type="date" value={draft.target_start} required disabled={busy} onChange={event => setDraft({ ...draft, target_start: event.target.value })}/>
          <label htmlFor={`${fieldId}-end`}>Target end</label><input id={`${fieldId}-end`} type="date" min={draft.target_start} value={draft.target_end} required disabled={busy} onChange={event => setDraft({ ...draft, target_end: event.target.value })}/>
          <label htmlFor={`${fieldId}-status`}>Recorded status</label><select id={`${fieldId}-status`} value={draft.status} disabled={busy} onChange={event => setDraft({ ...draft, status: event.target.value as RoadmapInput['status'] })}>
            {(['planned','active','completed','cancelled'] as const).map(status => <option key={status}>{status}</option>)}
          </select>
          <p>Cancel an initiative to remove it from the headline count; edit it back to planned or active to restore it. History is retained.</p>
          <button disabled={busy || !draft.title.trim() || !draft.owner_id || !draft.strategic_outcome.trim() || !draft.outcome_reference || !draft.target_start || !draft.target_end || !Number.isInteger(draft.position)
            || draft.kind === 'digital_transformation' && (!draft.outcome_metric?.trim() || !draft.outcome_unit?.trim() || draft.baseline_value === null || draft.target_value === null || draft.baseline_value === draft.target_value)}>Save initiative</button>
          {target && <button type="button" disabled={busy} onClick={() => { setTarget(null); setDraft(emptyDraft()); }}>Cancel edit</button>}
        </form>}
        <h3>Recorded initiatives</h3>
        {data.initiatives.length === 0 && <p>No initiatives have been recorded in this scope.</p>}
        {data.initiatives.map(row => <article key={row.id}>
          <h4>{row.project_name} / {row.title}</h4>
          <p>Version {row.version} / {row.status} / {row.priority} / order {row.position}. Owner: {row.owner_name}{!row.owner_available && ' (requires reassignment)'}. Target: {row.target_start} to {row.target_end}.</p>
          <p>{row.strategic_outcome}</p><p>Operator-entered reference: {row.outcome_reference}</p>
          {row.kind === 'digital_transformation' && <p>Digital transformation / {row.outcome_metric}: baseline {row.baseline_value} to target {row.target_value} {row.outcome_unit}; actual {row.actual_value ?? 'not recorded'}.</p>}
          {data.can_manage && <button disabled={busy} onClick={() => edit(row)} aria-label={`Edit initiative ${row.title}`}>Edit initiative</button>}
          <button disabled={busy} onClick={() => void showHistory(row)} aria-label={`Version history for ${row.title}`}>Version history</button>
        </article>)}
        {data.next_cursor && <button disabled={busy} onClick={() => void load(data.next_cursor!)}>Next initiatives</button>}
      </>}
      {history && <div><h3>Initiative version history</h3>
        {history.revisions.map(row => <article key={row.version}><h4>Version {row.version} / {row.snapshot.status}</h4>
          <p>{row.created_at}. {row.snapshot.title}; {row.snapshot.priority}; order {row.snapshot.position}; targets {row.snapshot.target_start} to {row.snapshot.target_end}.</p>
          <p>{row.snapshot.strategic_outcome}</p><p>Operator-entered reference: {row.snapshot.outcome_reference}</p>
        </article>)}
        {history.next_before_version && <button disabled={busy} onClick={() => void showHistory({ project_id: history.project_id, id: history.initiative_id }, history.next_before_version!)}>Older versions</button>}
      </div>}
    </section>
  </div>;
}
