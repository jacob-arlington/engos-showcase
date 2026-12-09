import React, { useState } from 'react';
import { UserPlus } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { acceptWorkspaceInvitation, previewWorkspaceInvitation } from '../../api/workspaceInvitations';
import type { InvitationPreview } from '../../api/workspaceInvitations';
import './WorkspaceInvitations.css';

export function WorkspaceJoinDialog({ onClose }: { onClose: () => void }) {
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(null, onClose);
  const [code, setCode] = useState('');
  const [preview, setPreview] = useState<InvitationPreview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const review = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!beginMutation()) return;
    const signal = startRead();
    setBusy(true); setPreview(undefined); setError('');
    try {
      const result = await previewWorkspaceInvitation(code.trim(), signal);
      if (!signal.aborted && isCurrent()) setPreview(result);
    } catch (cause) { if (!signal.aborted && isCurrent()) setError(cause instanceof Error ? cause.message : 'Invitation could not be reviewed.'); }
    finally { endMutation(); if (isCurrent()) setBusy(false); }
  };
  const accept = async () => {
    if (!preview || !beginMutation()) return;
    setBusy(true); setError('');
    try {
      const result = await acceptWorkspaceInvitation(code.trim());
      if (!isCurrent()) return;
      if (result.workspace.id !== preview.workspace.id || result.membership.role !== preview.role) throw new Error('Acceptance did not match the reviewed invitation. Refresh your workspace list before retrying.');
      setCode(''); setPreview(undefined);
      const store = useAppStore.getState();
      store.selectApiWorkspace(result.workspace.id, result.workspace.name);
      store.setOnboardingDone(true);
      onClose();
      if (store.authMode === 'oidc') {
        window.dispatchEvent(new Event('engos-session-expired'));
      }
    } catch (cause) { if (isCurrent()) { setPreview(undefined); setError(cause instanceof Error ? cause.message : 'Invitation could not be accepted.'); } }
    finally { endMutation(); if (isCurrent()) setBusy(false); }
  };
  if (!active) return null;
  return <section ref={dialogRef} role="dialog" aria-modal="true" aria-label="Join workspace" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Join workspace" icon={<UserPlus size={18} />} tabs={[]} activeTab="" onTabChange={() => {}} onClose={onClose}>
      <p>Sign in with the verified email the workspace Admin invited. A local name/persona sign-in has no verified email and cannot accept an invitation.</p>
      <form onSubmit={review} className="workspace-invitation-form">
        <label>Invitation code<input type="password" autoComplete="off" required minLength={20} maxLength={256} disabled={busy} value={code} onChange={event => { setCode(event.target.value); setPreview(undefined); setError(''); }} /></label>
        <button type="submit" className="low-btn" disabled={busy}>{busy ? 'Checking invitation...' : 'Review invitation'}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {preview && <div><h3>Review workspace access</h3><p>Workspace: {preview.workspace.name}</p><p>Role: {preview.role}</p><p>Expires: {preview.expires_at}</p>
        <p>Accepting joins this workspace with the stated role and selects it. It does not connect third-party accounts or grant platform-admin access.</p>
        <button className="low-btn" disabled={busy} onClick={() => void accept()}>Accept invitation</button>
      </div>}
      <p>Codes are one-time, discarded when this dialog closes, and never stored in browser storage or URLs. A submitted acceptance can finish after closing; reopen your authorized workspace list to check rather than resubmitting.</p>
    </ModalShell>
  </section>;
}
