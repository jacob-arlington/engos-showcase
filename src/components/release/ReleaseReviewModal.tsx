import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useAppStore } from '../../store';
import { getReleaseReviews, recordReleaseReview } from '../../api/releaseReviews';
import type { ReleaseReviewInventory, ReviewOutcome } from '../../api/releaseReviews';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import './ReleaseReviewModal.css';

const localTime = (milliseconds: number) => {
  const value = new Date(milliseconds);
  return new Date(milliseconds - value.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

export function ReleaseReviewModal({ onClose }: { onClose: () => void }) {
  const fieldId = useId();
  const { currentProjectId, currentWorkspaceId } = useAppStore();
  const seeds = useCardSeeds();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<ReleaseReviewInventory | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [releaseId, setReleaseId] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [outcome, setOutcome] = useState<ReviewOutcome>('follow_up');
  const [summary, setSummary] = useState('');
  const [followUp, setFollowUp] = useState('');
  const requestId = useRef(crypto.randomUUID());
  const load = useCallback(async (after?: string) => {
    if (!isCurrent()) return;
    const signal = startRead();
    setData(null); setReleaseId(''); setStart(''); setEnd(''); setSummary(''); setFollowUp(''); setError(''); setLoading(true);
    try {
      const result = await getReleaseReviews(currentProjectId, currentWorkspaceId, signal, after);
      if (!signal.aborted && isCurrent()) setData(result);
    } catch (reason) {
      if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Release reviews are unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  const selected = data?.releases.find(row => row.id === releaseId);
  const chooseRelease = (id: string) => {
    setReleaseId(id);
    const release = data?.releases.find(row => row.id === id);
    setStart(release ? localTime(Math.ceil(Math.max(Date.parse(release.published_at), Date.now() - 30 * 86400000) / 60000) * 60000) : '');
    setEnd(localTime(Math.floor((Date.now() - 60000) / 60000) * 60000));
  };
  const save = async () => {
    if (!selected || !currentProjectId || !data?.can_record || !start || !end || !beginMutation()) return;
    setSaving(true); setError('');
    try {
      const response = await recordReleaseReview(currentProjectId, {
        source_record_id: selected.id, source_fingerprint: selected.fingerprint, request_id: requestId.current,
        window_start: new Date(start).toISOString(), window_end: new Date(end).toISOString(), outcome,
        summary, follow_up: followUp,
      });
      if (!isCurrent()) return;
      if (response.project_id !== currentProjectId || response.workspace_id !== data.workspace_id || typeof response.id !== 'string') throw new Error('The saved review response did not match the original project. Refresh to verify its outcome.');
      requestId.current = crypto.randomUUID();
      seeds?.refresh(); await load();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Review outcome is uncertain. Refresh saved reviews before trying again.');
    } finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  return <div data-api-live-action="true" className="release-review-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <section ref={dialogRef} tabIndex={-1} className="release-review-dialog" role="dialog" aria-modal="true" aria-label="Post-release reviews" onClick={event => event.stopPropagation()}>
      <header><h2>Post-release reviews</h2><button onClick={onClose} aria-label="Close post-release reviews">Close</button></header>
      <p>Record manual observations about an imported published release. These notes do not approve a release, execute a deployment or measure production quality. Follow-up notes are not tracked tasks.</p>
      <button onClick={() => void load()} disabled={loading || saving}>Refresh reviews</button>
      {loading && <p role="status">Loading saved reviews...</p>}
      {error && <p role="alert">{error}</p>}
      {data && <>
        <p>{data.total} saved review records. History is append-only; a later review does not erase an earlier observation.</p>
        {data.source_reason && <p>{data.source_reason}</p>}
        {currentProjectId && data.releases.length === 0 && !data.source_reason && <p>No eligible published releases are available in the completed selected inventory. Drafts and future publications cannot be reviewed.</p>}
        {!currentProjectId && <p>Select one project to record a review; workspace history is read-only.</p>}
        {currentProjectId && !data.can_record && <p>Your workspace role can read reviews but cannot record one.</p>}
        {data.releases_truncated && <p>Showing the latest 100 of {data.release_total} eligible published releases.</p>}
        {currentProjectId && data.can_record && data.releases.length > 0 && <form onSubmit={event => { event.preventDefault(); void save(); }}>
          <h3>Record a review</h3>
          <label htmlFor={`${fieldId}-release`}>Published release</label><select id={`${fieldId}-release`} value={releaseId} onChange={event => chooseRelease(event.target.value)} required disabled={saving}>
            <option value="">Choose an imported release</option>{data.releases.map(row => <option key={row.id} value={row.id}>{row.provider} / {row.title} / {row.published_at}</option>)}
          </select>
          <p>Choose the interval you actually observed. The default is the last 30 days after publication.</p>
          <label>Observation start<input type="datetime-local" value={start} onChange={event => setStart(event.target.value)} required disabled={saving} /></label>
          <label>Observation end<input type="datetime-local" value={end} onChange={event => setEnd(event.target.value)} required disabled={saving} /></label>
          <label htmlFor={`${fieldId}-outcome`}>Recorded outcome</label><select id={`${fieldId}-outcome`} value={outcome} onChange={event => setOutcome(event.target.value as ReviewOutcome)} disabled={saving}>
            <option value="follow_up">Follow-up recorded</option><option value="no_follow_up">No follow-up recorded</option>
          </select>
          <label htmlFor={`${fieldId}-summary`}>Review summary</label><textarea id={`${fieldId}-summary`} value={summary} onChange={event => setSummary(event.target.value)} required maxLength={4000} disabled={saving} />
          <label htmlFor={`${fieldId}-follow-up`}>Follow-up notes</label><textarea id={`${fieldId}-follow-up`} value={followUp} onChange={event => setFollowUp(event.target.value)} required={outcome === 'follow_up'} maxLength={4000} disabled={saving} />
          <button type="submit" disabled={saving || !selected || !summary.trim() || outcome === 'follow_up' && !followUp.trim()}>{saving ? 'Saving review...' : 'Save review'}</button>
        </form>}
        <h3>Saved reviews</h3>
        {data.reviews.length === 0 && <p>No post-release reviews have been recorded in this scope.</p>}
        {data.reviews.map(row => <article key={row.id}>
          <h4>{row.project_name} / {row.release.title}</h4>
          <p>{row.outcome === 'follow_up' ? 'Follow-up recorded' : 'No follow-up recorded'} / {row.created_at}</p>
          <p>Observation: {row.window_start} to {row.window_end}</p>
          <p>{row.source_current ? 'The selected release snapshot still matches. Source freshness is not asserted.' : 'Historical snapshot: the release is disconnected, deselected, missing or changed.'}</p>
          <p className="review-notes">{row.summary}</p><p className="review-notes">{row.follow_up}</p>
          <small>Recorded by user {row.created_by || 'no longer available'}; review {row.id}.</small>
        </article>)}
        {data.next_cursor && <button disabled={saving || loading} onClick={() => void load(data.next_cursor!)}>Next reviews page</button>}
      </>}
    </section>
  </div>;
}
