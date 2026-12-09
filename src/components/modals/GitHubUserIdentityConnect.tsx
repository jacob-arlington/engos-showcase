import React, { useCallback, useEffect, useRef, useState } from 'react';
import { apiRequest } from '../../api/client';
import { integrationOAuthChannelName, parseIntegrationOAuthCallback, parseIntegrationOAuthMessage, type IntegrationOAuthCallback } from '../../api/integrationOAuthPopup';

type IdentityList = { configured: boolean; connections: Array<{id:string; name:string; verified:boolean; verified_at:string | null}> };

export const GitHubUserIdentityConnect: React.FC<{projectId:string; onChanged:()=>void}> = ({projectId, onChanged}) => {
  const [data, setData] = useState<IdentityList | null>(null);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const active = useRef(true);
  const attempt = useRef<{nonce:string; connectionId:string; popup:Window; state:string | null; channel:BroadcastChannel | null; timer:number | null} | null>(null);
  const load = useCallback(async () => {
    try {
      const result = await apiRequest<IdentityList>(`/projects/${encodeURIComponent(projectId)}/github-user-identities`);
      if (active.current) { setData(result); setError(''); }
    } catch (reason) { if (active.current) setError(reason instanceof Error ? reason.message : 'GitHub account status is unavailable.'); }
  }, [projectId]);
  const clearAttempt = useCallback((cancel:boolean) => {
    const current = attempt.current;
    attempt.current = null;
    busyRef.current = false;
    if (active.current) setBusy(false);
    if (!current) return;
    if (current.timer !== null) window.clearInterval(current.timer);
    current.channel?.close();
    try { if (!current.popup.closed) current.popup.close(); } catch { /* The popup may be cross-origin. */ }
    if (cancel && current.state) void apiRequest(`/projects/${encodeURIComponent(projectId)}/integrations/oauth/cancel`, {
      method:'POST', body:JSON.stringify({state:current.state}),
    }).catch(() => undefined);
  }, [projectId]);
  useEffect(() => {
    active.current = true;
    void load();
    return () => { active.current = false; clearAttempt(true); };
  }, [load, clearAttempt]);
  const finish = useCallback((callback:IntegrationOAuthCallback) => {
    const current = attempt.current;
    if (!current || callback.popupNonce !== current.nonce || callback.provider !== 'github_user_identity') return;
    if (callback.status === 'connected' && (callback.projectId !== projectId || callback.connectionId !== current.connectionId)) return;
    clearAttempt(false);
    if (!active.current) return;
    setStatus(callback.status === 'connected' ? 'GitHub account verified. Refreshing the personal review cards.' : 'GitHub sign-in did not complete. Try again.');
    void load();
    if (callback.status === 'connected') onChanged();
  }, [clearAttempt, load, onChanged, projectId]);
  useEffect(() => {
    const receive = (event:MessageEvent<unknown>) => {
      const current = attempt.current;
      if (!current || event.origin !== window.location.origin || event.source !== current.popup) return;
      const callback = parseIntegrationOAuthMessage(event.data, current.nonce);
      if (callback) finish(callback);
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, [finish]);
  const connect = async (connectionId:string) => {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true);
    const nonce = window.crypto.randomUUID();
    const popup = window.open('about:blank', '_blank');
    const route = window.location.hash.split('?', 1)[0] || '#/dashboard';
    const returnHash = popup ? `${route}?integration_oauth_nonce=${encodeURIComponent(nonce)}` : route;
    if (popup) {
      let channel:BroadcastChannel | null = null;
      try { channel = new BroadcastChannel(integrationOAuthChannelName(nonce)); } catch { /* URL polling remains available. */ }
      attempt.current = {nonce, connectionId, popup, state:null, channel, timer:null};
      if (channel) channel.onmessage = event => { const callback = parseIntegrationOAuthMessage(event.data, nonce); if (callback) finish(callback); };
    }
    setError(''); setStatus('Opening GitHub sign-in...');
    try {
      const result = await apiRequest<{authorization_url:string}>(`/integrations/${encodeURIComponent(connectionId)}/github-user-oauth/start`, {
        method:'POST', body:JSON.stringify({return_hash:returnHash}),
      });
      const url = new URL(result.authorization_url);
      const state = url.searchParams.get('state');
      if (url.origin !== 'https://github.com' || url.pathname !== '/login/oauth/authorize' || !state) throw new Error('GitHub sign-in link could not be verified.');
      if (!active.current) {
        void apiRequest(`/projects/${encodeURIComponent(projectId)}/integrations/oauth/cancel`, {method:'POST',body:JSON.stringify({state})}).catch(() => undefined);
        return;
      }
      if (!popup) { window.location.assign(url.toString()); return; }
      const current = attempt.current;
      if (!current || current.nonce !== nonce || popup.closed) {
        void apiRequest(`/projects/${encodeURIComponent(projectId)}/integrations/oauth/cancel`, {method:'POST',body:JSON.stringify({state})}).catch(() => undefined);
        throw new Error('The GitHub sign-in window was closed. Try again.');
      }
      current.state = state;
      popup.location.href = url.toString();
      popup.focus();
      setStatus('Sign in to GitHub and approve access.');
      const started = Date.now();
      let closedAt:number | null = null;
      current.timer = window.setInterval(() => {
        if (attempt.current !== current) return;
        if (Date.now() - started > 15 * 60 * 1000 || (popup.closed && (closedAt ??= Date.now()) + 1500 < Date.now())) {
          clearAttempt(true); if (active.current) setStatus('GitHub sign-in closed before confirmation. Try again.'); return;
        }
        try {
          if (popup.location.origin !== window.location.origin) return;
          const callback = parseIntegrationOAuthCallback(popup.location.hash);
          if (callback) finish(callback);
        } catch { /* The provider page is cross-origin. */ }
      }, 600);
    } catch (reason) {
      clearAttempt(true);
      if (active.current) { setStatus(''); setError(reason instanceof Error ? reason.message : 'GitHub sign-in could not start.'); }
    }
  };
  const disconnect = async (id:string) => {
    setError('');
    try {
      await apiRequest(`/integrations/${encodeURIComponent(id)}/github-user-identity`, {method:'DELETE'});
      if (active.current) { setStatus('Personal GitHub identity removed.'); await load(); onChanged(); }
    } catch (reason) { if (active.current) setError(reason instanceof Error ? reason.message : 'Could not remove the GitHub identity.'); }
  };
  return <section aria-label="Personal GitHub identity">
    <h4>Personal GitHub account</h4>
    <p>Sign in to match your account to this installation and its accessible repositories. Your GitHub password stays with GitHub. Repository access is checked when you sign in; sign in again after your GitHub access changes.</p>
    {error && <p role="alert">{error}</p>}{status && <p role="status">{status}</p>}
    {!data ? !error && <p>Checking GitHub sign-in availability...</p> : <>
      {!data.configured && <p>GitHub user sign-in is not configured by the EngOS administrator yet.</p>}
      {!data.connections.length ? <p>Connect a GitHub App installation to this project first.</p>
      : <ul>{data.connections.map(connection => <li key={connection.id}>
        {connection.name} · {connection.verified ? 'Account verified' : 'Account not verified'}{' '}
        {connection.verified_at && <span>· Last checked {new Date(connection.verified_at).toLocaleString()} </span>}
        <button className="low-btn" disabled={!data.configured || busy} onClick={() => void connect(connection.id)}>{connection.verified ? 'Switch GitHub account' : 'Sign in to GitHub'}</button>
        {connection.verified && <button className="low-btn" disabled={busy} onClick={() => void disconnect(connection.id)}>Remove personal identity</button>}
      </li>)}</ul>}</>}
  </section>;
};
