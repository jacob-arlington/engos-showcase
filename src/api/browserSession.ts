import type { RoleId } from '../types';
import { ROLE_ALLOWED_VIEWS } from '../data/views';

export interface BrowserSession {
  authenticated: boolean;
  development_enabled: boolean;
  session_expired?: boolean;
  authorization_revision?: string;
  user?: { subject: string; name: string; role: RoleId; email_verified: boolean };
}

export async function getBrowserSession(signal?: AbortSignal): Promise<BrowserSession> {
  const response = await fetch('/api/auth/session', { credentials: 'same-origin', cache: 'no-store', signal });
  if (!response.ok) throw new Error('Could not verify your sign-in session. Retry before continuing.');
  const result = await response.json() as BrowserSession;
  if (typeof result.authenticated !== 'boolean' || typeof result.development_enabled !== 'boolean'
    || (result.authenticated && (typeof result.authorization_revision !== 'string' || !/^[a-f0-9]{64}$/.test(result.authorization_revision)
      || !result.user || typeof result.user.subject !== 'string' || !result.user.subject
      || typeof result.user.name !== 'string' || typeof result.user.email_verified !== 'boolean' || !Object.hasOwn(ROLE_ALLOWED_VIEWS, result.user.role)))) {
    throw new Error('Sign-in returned an invalid identity response.');
  }
  return result;
}

export function browserSignInUrl() {
  const hash = location.hash.startsWith('#/') ? location.hash : '#/';
  return '/api/auth/login?return_to=' + encodeURIComponent(hash === '#/signin-failed' ? '#/' : hash);
}

export async function signOutBrowserSession() {
  const response = await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
  if (!response.ok) throw new Error('Sign-out could not be confirmed. Retry; the server session may still be active.');
}
