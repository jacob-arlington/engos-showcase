import { useCallback, useEffect, useId, useState } from 'react';
import { decideSignoff, getSignoffs, requestSignoff, withdrawSignoff, type SignoffInventory, type StakeholderSignoff } from '../../api/stakeholderSignoffs';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

export function StakeholderSignoffModal({ onClose }: { onClose: () => void }) {
  const id = useId(); const { currentProjectId } = useAppStore(); const seeds = useCardSeeds();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<SignoffInventory | null>(null);
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [error, setError] = useState('');
  const [requirement, setRequirement] = useState(''), [person, setPerson] = useState(''), [due, setDue] = useState('');
  const [notes, setNotes] = useState<Record<string, string>>({});
  const load = useCallback(async () => {
    if (!currentProjectId || !isCurrent()) { setLoading(false); return; }
    const signal = startRead(); setLoading(true); setData(null); setError('');
    try { const result = await getSignoffs(currentProjectId, signal); if (!signal.aborted && isCurrent()) setData(result); }
    catch (reason) { if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Sign-offs are unavailable.'); }
    finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  const run = async (action: () => Promise<unknown>) => {
    if (!currentProjectId || !beginMutation()) return;
    setSaving(true); setError('');
    try { await action(); if (isCurrent()) { seeds?.refresh(); await load(); } }
    catch (reason) { if (isCurrent()) setError((reason instanceof Error ? reason.message : 'The change failed.') + ' Refresh to verify its outcome.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  if (!active) return null;
  const busy = loading || saving;
  const mine = (row: StakeholderSignoff) => row.status === 'pending' && row.stakeholder_user_id === data?.current_user_id;
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={() => { if (!busy) onClose(); }}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-title`} tabIndex={-1} onClick={event => event.stopPropagation()}>
      <header><h2 id={`${id}-title`}>Stakeholder sign-offs</h2><button disabled={busy} onClick={onClose} aria-label="Close stakeholder sign-offs">Close</button></header>
      <p>Ask named workspace members to sign off saved requirements. Only the named stakeholder can approve or reject; a rejection needs a note. Sign-off is a recorded decision on the requirement as written, not proof of delivery.</p>
      <button disabled={busy} onClick={() => void load()}>Refresh sign-offs</button>
      {!currentProjectId && <p>Select a project to request or record sign-offs.</p>}
      {loading && <p role="status">Loading sign-offs...</p>}{error && <p role="alert">{error}</p>}
      {data && <>
        <p>{data.summary.approved} approved · {data.summary.pending} pending ({data.summary.overdue} overdue) · {data.summary.rejected} rejected.</p>
        {data.can_manage ? (data.requirements.length ? <form onSubmit={event => { event.preventDefault(); void run(() => requestSignoff(currentProjectId!, requirement, person, due)); }}>
          <h3>Request a sign-off</h3>
          <label htmlFor={`${id}-req`}>Requirement</label><select id={`${id}-req`} required value={requirement} disabled={busy} onChange={event => setRequirement(event.target.value)}>
            <option value="">Choose a saved requirement</option>{data.requirements.map(row => <option key={row.id} value={row.id}>{row.title}</option>)}</select>
          <label htmlFor={`${id}-person`}>Stakeholder</label><select id={`${id}-person`} required value={person} disabled={busy} onChange={event => setPerson(event.target.value)}>
            <option value="">Choose an active workspace member</option>{data.members.map(row => <option key={row.id} value={row.id}>{row.name} / {row.role}</option>)}</select>
          <label htmlFor={`${id}-due`}>Due date</label><input id={`${id}-due`} type="date" required value={due} disabled={busy} onChange={event => setDue(event.target.value)} />
          <button type="submit" disabled={busy || !requirement || !person || !due}>Request sign-off</button>
        </form> : <p>No requirements are saved in this project yet. Save requirements before requesting sign-offs.</p>)
          : <p>Your workspace role can record your own sign-offs but cannot request new ones.</p>}
        <h3>Sign-offs</h3>
        {!data.signoffs.length && <p>No sign-offs have been requested.</p>}
        {data.signoffs.map(row => <article key={row.id}>
          <h4>{row.requirement_title}</h4>
          <p>{row.stakeholder_name}{!row.stakeholder_available && ' (no longer active)'} · {row.status} · due {row.due_on}{row.decided_at && ` · decided ${row.decided_at}`}</p>
          {row.decision_note && <p>Note: {row.decision_note}</p>}
          {mine(row) && <>
            <label htmlFor={`${id}-${row.id}-note`}>Decision note</label>
            <textarea id={`${id}-${row.id}-note`} maxLength={2000} value={notes[row.id] ?? ''} disabled={busy} onChange={event => setNotes(previous => ({ ...previous, [row.id]: event.target.value }))} />
            <button disabled={busy} onClick={() => void run(() => decideSignoff(currentProjectId!, row, 'approved', notes[row.id] ?? ''))}>Approve</button>
            <button disabled={busy || !(notes[row.id] ?? '').trim()} onClick={() => void run(() => decideSignoff(currentProjectId!, row, 'rejected', notes[row.id] ?? ''))}>Reject</button>
          </>}
          {data.can_manage && row.status === 'pending' && <button disabled={busy} onClick={() => void run(() => withdrawSignoff(currentProjectId!, row))} aria-label={`Withdraw sign-off for ${row.requirement_title}`}>Withdraw</button>}
        </article>)}
      </>}
    </section>
  </div>;
}
