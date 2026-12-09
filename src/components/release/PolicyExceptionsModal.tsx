import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useAppStore } from '../../store';
import { getPolicyExceptions, mutatePolicyException } from '../../api/policyExceptions';
import type { ExceptionInventory, ExceptionInput } from '../../api/policyExceptions';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import './ReleaseReviewModal.css';

const futureDate = () => {
  const value = new Date(Date.now() + 7 * 86400000);
  return new Date(value.getTime() - value.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

export function PolicyExceptionsModal({ onClose }: { onClose: () => void }) {
  const field = useId();
  const { currentProjectId, currentWorkspaceId } = useAppStore();
  const seeds = useCardSeeds();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<ExceptionInventory | null>(null);
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false), [error, setError] = useState('');
  const [policy, setPolicy] = useState(''), [owner, setOwner] = useState(''), [reviewer, setReviewer] = useState('');
  const [release, setRelease] = useState(''), [rationale, setRationale] = useState(''), [expiry, setExpiry] = useState(futureDate);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const requestId = useRef(crypto.randomUUID());
  const load = useCallback(async (after?: string) => {
    if (!isCurrent()) return;
    const signal = startRead();
    setData(null); setError(''); setLoading(true); setPolicy(''); setOwner(''); setReviewer(''); setRelease(''); setRationale(''); setNotes({});
    try { const result = await getPolicyExceptions(currentProjectId, currentWorkspaceId, signal, after); if (!signal.aborted && isCurrent()) setData(result); }
    catch (reason) { if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Exception history is unavailable.'); }
    finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  if (!active) return null;
  const displayMember = (id: string | null) => {
    const member = data?.members.find(item => item.id === id);
    return member ? `${member.name} (${member.role})` : id ? `Member ${id}` : 'Unavailable member';
  };
  const mutate = async (operation: string, payload: ExceptionInput | { decision?: 'approved' | 'rejected'; note: string }) => {
    if (!currentProjectId || !data || !beginMutation()) return;
    setSaving(true); setError('');
    try {
      await mutatePolicyException(currentProjectId, data.workspace_id, operation, payload);
      if (!isCurrent()) return;
      requestId.current = crypto.randomUUID(); seeds?.refresh(); await load();
    } catch (reason) { if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Outcome uncertain. Refresh saved history before submitting again.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  return <div className="release-review-backdrop" data-api-live-action="true" onMouseDown={event => { if (event.target === event.currentTarget) onClose(); }}>
    <section className="release-review-dialog" ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label="Policy exceptions">
      <header><h2>Policy exceptions</h2><button onClick={onClose} aria-label="Close policy exceptions">Close</button></header>
      <p>Record independently reviewed exceptions for configured EngOS release-gate policies. These records never bypass gates or authorize deployment. External policy exceptions are not imported.</p>
      <button onClick={() => void load()} disabled={saving || loading}>Refresh exceptions</button>
      {loading && <p role="status">Loading exception history...</p>}{error && <p role="alert">{error}</p>}
      {data && <>
        <p>{data.total} recorded requests; {data.summary.approved} approved, current and unexpired. Changed policies, expired requests and unavailable owners or reviewers are excluded from that count.</p>
        <p>Snapshot as of {data.calculated_at}. Refresh to check current expiry and authority before acting.</p>
        {!currentProjectId && <p>Workspace history is read-only. Select one project to request or review an exception.</p>}
        {currentProjectId && !data.can_request && <p>Your workspace role can read records but cannot request exceptions.</p>}
        {currentProjectId && data.can_request && data.policies.length === 0 && <p>Configure a release-gate policy in Project Settings before requesting an exception.</p>}
        {currentProjectId && data.can_request && data.policies.length > 0 && data.reviewer_ids.length === 0 && <p>An independent authorized workspace reviewer is required. You cannot approve your own request.</p>}
        {currentProjectId && data.can_request && data.policies.length > 0 && data.reviewer_ids.length > 0 && <form onSubmit={event => {
          event.preventDefault(); void mutate('', { request_id: requestId.current, policy_fingerprint: policy, owner_id: owner, approver_id: reviewer, release_reference: release.trim() || null, rationale, expires_at: new Date(expiry).toISOString() });
        }}>
          <h3>Request an exception</h3>
          <label htmlFor={`${field}-policy`}>Configured gate policy</label><select id={`${field}-policy`} value={policy} onChange={event => setPolicy(event.target.value)} required disabled={saving}>
            <option value="">Choose a configured policy</option>{data.policies.map(item => <option key={item.fingerprint} value={item.fingerprint}>{item.policy.name} / {item.policy.source} {item.policy.operator} {item.policy.threshold}</option>)}
          </select>
          <label htmlFor={`${field}-owner`}>Accountable owner</label><select id={`${field}-owner`} value={owner} onChange={event => { setOwner(event.target.value); if (reviewer === event.target.value) setReviewer(''); }} required disabled={saving}>
            <option value="">Choose an active owner</option>{data.members.map(member => <option key={member.id} value={member.id}>{member.name} / {member.role}</option>)}
          </select>
          <label htmlFor={`${field}-reviewer`}>Independent reviewer</label><select id={`${field}-reviewer`} value={reviewer} onChange={event => setReviewer(event.target.value)} required disabled={saving}>
            <option value="">Choose a different authorized reviewer</option>{data.members.filter(member => member.id !== owner && data.reviewer_ids.includes(member.id)).map(member => <option key={member.id} value={member.id}>{member.name} / {member.role}</option>)}
          </select>
          <p>The reviewer must differ from both the requester and the accountable owner.</p>
          <label>Release reference (optional)<input value={release} onChange={event => setRelease(event.target.value)} maxLength={180} disabled={saving} /></label>
          <p>A blank release reference applies the recorded request to this project. A supplied reference is operator-entered scope, not verified provider evidence.</p>
          <label>Expires at<input type="datetime-local" value={expiry} onChange={event => setExpiry(event.target.value)} required disabled={saving} /></label><p>Expiry must be in the future and within 90 days.</p>
          <label htmlFor={`${field}-rationale`}>Exception rationale</label><textarea id={`${field}-rationale`} value={rationale} onChange={event => setRationale(event.target.value)} required maxLength={4000} disabled={saving} />
          <button type="submit" disabled={saving || !policy || !owner || !reviewer || !rationale.trim()}>{saving ? 'Saving...' : 'Request independent review'}</button>
        </form>}
        <h3>Recorded history</h3>{data.exceptions.length === 0 && <p>No policy-exception requests have been recorded in this scope.</p>}
        {data.exceptions.map(row => <article key={row.id}>
          <h4>{row.project_name} / {row.policy.name}</h4>
          <p>Policy snapshot: {row.policy.family} / {row.policy.source.replaceAll('_', ' ')} {row.policy.operator.replaceAll('_', ' ')} {row.policy.threshold}.</p>
          <p>Policy version: {row.policy_fingerprint}.</p>
          <p>Effective state: {row.effective_status.replaceAll('_', ' ')}. Saved decision state: {row.status}.</p>
          <p>{row.release_reference ? `Operator-entered release scope: ${row.release_reference}` : 'Project-wide recorded scope'}; expires {row.expires_at}.</p>
          <p className="review-notes">{row.rationale}</p>
          <p>Owner: {displayMember(row.owner_id)}; assigned reviewer: {displayMember(row.approver_id)}; requester: {displayMember(row.requested_by)}.</p>
          {row.decided_at && <p className="review-notes">Decision {row.decided_at}: {row.decision_note}</p>}
          {row.revoked_at && <p className="review-notes">Withdrawn/revoked {row.revoked_at} by {row.revoked_by || 'unavailable'}: {row.revocation_note}</p>}
          {currentProjectId && (row.can_decide || row.can_revoke) && <>
            <label>Decision or withdrawal note for {row.id}<textarea value={notes[row.id] || ''} onChange={event => setNotes(current => ({ ...current, [row.id]: event.target.value }))} maxLength={2000} disabled={saving} /></label>
            {row.can_decide && <>{(['approved', 'rejected'] as const).map(decision => <button key={decision} disabled={saving || !notes[row.id]?.trim()} onClick={() => void mutate(`/${encodeURIComponent(row.id)}/decision`, { decision, note: notes[row.id] })}>{decision === 'approved' ? 'Record approval' : 'Reject request'}</button>)}</>}
            {row.can_revoke && <button disabled={saving || !notes[row.id]?.trim()} onClick={() => void mutate(`/${encodeURIComponent(row.id)}/revocation`, { note: notes[row.id] })}>Withdraw or revoke</button>}
          </>}
          <small>Recorded {row.created_at}; exception {row.id}.</small>
        </article>)}
        {data.next_cursor && <button disabled={saving || loading} onClick={() => void load(data.next_cursor!)}>Next exceptions page</button>}
      </>}
    </section>
  </div>;
}
