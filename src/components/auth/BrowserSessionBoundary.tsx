import { Fragment, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { browserSignInUrl, getBrowserSession, signOutBrowserSession } from '../../api/browserSession';
import { browserRequestRevision, browserRequestsCurrent, pauseBrowserRequests, resumeBrowserRequests } from '../../api/browserRequestGate';
import { useAppStore } from '../../store';

export function BrowserSessionBoundary({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [identity, setIdentity] = useState('');
  const [initialized, setInitialized] = useState(false);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  const [renewalError, setRenewalError] = useState('');
  const [renewing, setRenewing] = useState(false);
  const verifiedIdentity = useRef<string | null>(null);
  const reloadSession = useRef<() => Promise<void>>(async () => {});
  const renewal = useRef<{ popup: Window; nonce: string; started: number } | null>(null);
  const controller = useRef<AbortController | null>(null);
  const recheck = useRef(false);
  const application = useRef<HTMLDivElement>(null);
  const previousFocus = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (ready) {
      if (previousFocus.current?.isConnected) previousFocus.current.focus();
      previousFocus.current = null;
    }
  }, [ready, identity]);
  useEffect(() => {
    let mounted = true;
    const load = async () => {
      if (controller.current) { recheck.current = true; return; }
      const reader = new AbortController();
      controller.current = reader;
      if (document.activeElement instanceof HTMLElement && application.current?.contains(document.activeElement)) previousFocus.current = document.activeElement;
      setReady(false); setError('');
      try {
        const session = await getBrowserSession(reader.signal);
        if (!mounted || reader.signal.aborted || recheck.current) return;
        const store = useAppStore.getState();
        if (session.authenticated && session.user) {
          const signature = JSON.stringify([session.user.subject, session.user.name, session.user.role,
            session.user.email_verified, session.authorization_revision]);
          if (verifiedIdentity.current && verifiedIdentity.current !== signature) {
            pauseBrowserRequests();
            store.logout();
          }
          store.setServerIdentity(session.user);
          verifiedIdentity.current = signature;
          setIdentity(signature);
        } else if (verifiedIdentity.current && store.authMode === 'oidc' && store.isAuthenticated) {
          pauseBrowserRequests();
          setNeedsSignIn(true);
          return;
        } else {
          if (!session.development_enabled || session.session_expired || store.authMode === 'oidc' || store.authSubject) store.logout();
          setIdentity(`dev:${useAppStore.getState().userName}`);
        }
        resumeBrowserRequests();
        setNeedsSignIn(false); setRenewalError('');
        useAppStore.setState({ developmentSignInEnabled: session.development_enabled });
        setInitialized(true);
        setReady(true);
      } catch (cause) {
        if (mounted && !reader.signal.aborted) {
          if (useAppStore.getState().authMode === 'oidc') pauseBrowserRequests();
          setError(cause instanceof Error ? cause.message : 'Sign-in unavailable.');
        }
      } finally {
        if (controller.current === reader) controller.current = null;
        if (mounted && recheck.current) { recheck.current = false; void load(); }
      }
    };
    reloadSession.current = load;
    void load();
    window.addEventListener('focus', load);
    window.addEventListener('engos-session-expired', load);
    return () => { mounted = false; recheck.current = false; controller.current?.abort(); controller.current = null;
      window.removeEventListener('focus', load); window.removeEventListener('engos-session-expired', load); };
  }, [revision]);
  useEffect(() => {
    const finish = (status: string) => {
      const attempt = renewal.current;
      if (!attempt) return;
      renewal.current = null; setRenewing(false);
      try { attempt.popup.close(); } catch { /* Only our own popup is closed. */ }
      if (status === 'error') setRenewalError('Sign-in was not completed. Your form remains hidden; try again or discard it.');
      else void reloadSession.current();
    };
    const message = (event: MessageEvent) => {
      const attempt = renewal.current;
      if (attempt && event.origin === location.origin && event.source === attempt.popup
        && event.data?.type === 'engos:session-complete' && event.data.nonce === attempt.nonce
        && ['complete', 'error'].includes(event.data.status)) finish(event.data.status);
    };
    const timer = window.setInterval(() => {
      const attempt = renewal.current;
      if (!attempt) return;
      if (attempt.popup.closed) { finish('closed'); return; }
      if (Date.now() - attempt.started > 300_000) { finish('error'); return; }
      try {
        const url = new URL(attempt.popup.location.href);
        const params = new URLSearchParams(url.hash.slice(1));
        if (url.origin === location.origin && url.pathname === '/api/auth/complete'
          && params.get('nonce') === attempt.nonce && ['complete', 'error'].includes(params.get('status') || '')) finish(params.get('status')!);
      } catch { /* Provider pages are cross-origin until the normal callback. */ }
    }, 500);
    const guardKeys = (event: KeyboardEvent) => {
      if (!browserRequestsCurrent(browserRequestRevision())) event.stopPropagation();
    };
    window.addEventListener('message', message);
    window.addEventListener('keydown', guardKeys, true);
    return () => {
      window.clearInterval(timer); window.removeEventListener('message', message); window.removeEventListener('keydown', guardKeys, true);
      renewal.current?.popup.close(); renewal.current = null;
    };
  }, []);
  const renew = () => {
    if (renewal.current && !renewal.current.popup.closed) { renewal.current.popup.focus(); return; }
    const nonce = crypto.randomUUID();
    const popup = window.open('about:blank', '_blank', 'popup,width=620,height=760');
    if (!popup) { setRenewalError('The sign-in window was blocked. Allow popups, or use the same-tab sign-in link below.'); return; }
    renewal.current = { popup, nonce, started: Date.now() }; setRenewing(true); setRenewalError('');
    popup.location.href = browserSignInUrl() + '&popup_nonce=' + encodeURIComponent(nonce);
  };
  const discard = async () => {
    renewal.current?.popup.close(); renewal.current = null; setRenewing(false);
    try {
      await signOutBrowserSession();
      verifiedIdentity.current = null; useAppStore.getState().logout(); resumeBrowserRequests();
      setNeedsSignIn(false); setRevision(value => value + 1);
    } catch { setError('Sign-out could not be confirmed. Retry the session check.'); }
  };
  return <>
    {error ? <main className="login-wrapper"><div role="alert"><p>{error}</p><button onClick={() => setRevision(value => value + 1)}>Retry sign-in check</button>
      <button onClick={() => void discard()}>Sign out this browser session</button></div></main>
      : needsSignIn ? <main className="login-wrapper"><section aria-label="Resume verified session">
        <h1>Sign in to resume</h1><p>Your session expired. Your unsaved form is kept in memory and hidden until the same account and permissions are verified. Requests are paused; submitted writes are not replayed.</p>
        {renewalError && <p role="alert">{renewalError}</p>}
        <button autoFocus onClick={renew}>{renewing ? 'Return to sign-in window' : 'Sign in to resume'}</button>
        <a href={browserSignInUrl()}>Sign in in this tab (unsaved changes will be lost)</a>
        <button onClick={() => void discard()}>Discard form and sign out</button>
      </section></main>
      : !ready && <main className="login-wrapper"><p role="status">Checking sign-in session...</p></main>}
    {!ready && <style>{'.cs-dropdown { display: none !important; }'}</style>}
    <div ref={application} aria-hidden={!ready} style={{display:ready ? 'contents' : 'none'}}><Fragment key={identity}>
    {location.hash === '#/signin-failed' && <p role="alert">Sign-in was canceled or could not be verified. <a href={browserSignInUrl()}>Sign in again</a>.</p>}
    {initialized && children}
    </Fragment></div>
  </>;
}
