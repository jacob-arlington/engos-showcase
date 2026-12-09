import React, { useCallback, useEffect, useState } from 'react';
import { UserPlus } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import { useAppStore } from '../../store';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { createWorkspaceInvitation, getWorkspaceInvitations, INVITATION_ROLES, revokeWorkspaceInvitation } from '../../api/workspaceInvitations';
import type { InvitationPage, InvitationRole } from '../../api/workspaceInvitations';
import './WorkspaceInvitations.css';

export function WorkspaceInvitationsDialog({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const { currentWorkspaceId, currentWorkspace } = useAppStore();
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(null, onClose);
  const [page, setPage] = useState<InvitationPage>();
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<InvitationRole>('Stakeholder');
  // One-time bearer code lives only in this dialog, never in the app store or a URL.
  const [created, setCreated] = useState<{ id: string; email: string; role: InvitationRole; token: string; expires_at: string }>();
  const [copied, setCopied] = useState(false);
  const load = useCallback(async (cursor?: string, keepCode = false) => {
    if (!isCurrent()) return;
    const signal = startRead();
    setLoading(true); setPage(undefined); setError('');
    if (!keepCode) { setCreated(undefined); setCopied(false); }
    try {
      if (!currentWorkspaceId) throw new Error('Select an authorized workspace to manage invitations.');
      const result = await getWorkspaceInvitations(currentWorkspaceId, signal, cursor);
      if (signal.aborted || !isCurrent()) return;
      if (result.workspace_id !== currentWorkspaceId || !Array.isArray(result.invitations)) throw new Error('Invitation history did not match the selected workspace.');
      setPage(result);
    } catch (cause) {
      if (!signal.aborted && isCurrent()) { setCreated(undefined); setError(cause instanceof Error ? cause.message : 'Invitation history unavailable.'); }
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentWorkspaceId, isCurrent, startRead]);
  useEffect(() => { void load(); }, [load]);
  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!currentWorkspaceId || !page || loading || !beginMutation()) return;
    setBusy(true); setError(''); setCreated(undefined); setCopied(false);
    try {
      const result = await createWorkspaceInvitation(currentWorkspaceId, email.trim(), role);
      if (!isCurrent()) return;
      setCreated(result);
      setEmail('');
      await load(undefined, true);
      if (isCurrent()) onChanged();
    } catch (cause) { if (isCurrent()) setError(cause instanceof Error ? cause.message : 'Invitation could not be created.'); }
    finally { endMutation(); if (isCurrent()) setBusy(false); }
  };
  const revoke = async (id: string) => {
    if (!currentWorkspaceId || !page?.invitations.some(item => item.id === id && item.can_revoke) || !beginMutation()) return;
    setBusy(true); setError('');
    try {
      await revokeWorkspaceInvitation(currentWorkspaceId, id);
      if (!isCurrent()) return;
      setCreated(undefined); setCopied(false);
      await load();
      if (isCurrent()) onChanged();
    } catch (cause) { if (isCurrent()) setError(cause instanceof Error ? cause.message : 'Invitation could not be revoked.'); }
    finally { endMutation(); if (isCurrent()) setBusy(false); }
  };
  const copy = async () => {
    if (!created || !isCurrent()) return;
    try { await navigator.clipboard.writeText(created.token); if (isCurrent()) setCopied(true); }
    catch { if (isCurrent()) setError('The browser did not allow copying. Allow clipboard access and try again before closing.'); }
  };
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Workspace invitations" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Workspace invitations" icon={<UserPlus size={18} />} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
      <p>{currentWorkspace || 'Selected workspace'} - workspace Admins only. A persona selection does not grant permission.</p>
      <button className="low-btn" disabled={loading || busy} onClick={() => void load()}>Refresh invitations</button>
      {error && <p role="alert">{error}</p>}
      {created && <div className="push-box">
        <h3>Invitation created</h3><p>{created.email} - {created.role}. Expires {created.expires_at}.</p>
        <p>The code is shown only during this session. Closing or switching context discards it. No email was sent.</p>
        <input className="workspace-invitation-code" type="password" autoComplete="off" aria-label="One-time invitation code" value={created.token} readOnly />
        <button className="low-btn" onClick={() => void copy()}>Copy invitation code</button>
        {copied && <p role="status">Code copied. Share it privately only with the intended recipient.</p>}
        <p>Recipient: sign in with the invited verified email, open the workspace menu, choose Join workspace, then review and accept the code.</p>
      </div>}
      {loading ? <p role="status">Loading workspace invitation history...</p> : page && <>
        <form onSubmit={create} className="workspace-invitation-form">
          <fieldset disabled={busy}><legend>Create an invitation</legend>
            <label>Recipient email<input type="email" required maxLength={320} autoComplete="off" value={email} onChange={event => setEmail(event.target.value)} /></label>
            <label>Workspace role<select value={role} onChange={event => setRole(event.target.value as InvitationRole)}>{INVITATION_ROLES.map(value => <option key={value}>{value}</option>)}</select></label>
            <p>Acceptance grants this role in the selected workspace. Review the recipient and role before creating a code. Codes expire after seven days and work once. This does not grant platform-admin access.</p>
            <button className="low-btn" type="submit">Create invitation</button>
          </fieldset>
        </form>
        <h3>Invitation history</h3><p>Up to 50 records per page. Refresh returns to the newest page. Revoking an invitation does not remove an existing workspace member.</p>
        {!page.invitations.length ? <p>No invitations in this page.</p> : <table className="dm-table"><caption>Private workspace invitation metadata</caption>
          <thead><tr><th scope="col">Recipient / role</th><th scope="col">Status / expiry</th><th scope="col">Action</th></tr></thead>
          <tbody>{page.invitations.map(item => <tr key={item.id}><th scope="row">{item.email}<br />{item.role}</th><td>{item.status}<br />{item.expires_at}</td>
            <td>{item.can_revoke && <button className="low-btn" disabled={busy} onClick={() => void revoke(item.id)} aria-label={`Revoke invitation for ${item.email}`}>Revoke</button>}</td></tr>)}</tbody>
        </table>}
        {page.next_cursor && <button className="low-btn" disabled={busy} onClick={() => void load(page.next_cursor || undefined)}>Load older invitations</button>}
      </>}
      <p>Pending writes may finish in their original workspace after closing. No automatic email, provider permission or membership grant occurs when a code is merely created.</p>
    </ModalShell>
  </section>;
}
