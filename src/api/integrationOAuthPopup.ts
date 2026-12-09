export type IntegrationOAuthStatus = 'connected' | 'cancelled' | 'error';

export interface IntegrationOAuthCallback {
  status: IntegrationOAuthStatus;
  provider: string;
  projectId: string;
  connectionId: string;
  reason: string;
  popupNonce: string;
}

export const integrationOAuthChannelName = (nonce: string) => `engos:integration-oauth:${nonce}`;

export function completeGitHubAppPopup(target: Window = window): boolean {
  const query = target.location.hash.indexOf('?');
  if (query < 0) return false;
  const params = new URLSearchParams(target.location.hash.slice(query + 1));
  const status = params.get('github_app_status');
  const popupNonce = params.get('github_app_popup_nonce') || '';
  if (!status || !['connected', 'cancelled', 'pending', 'error'].includes(status)
    || !/^[A-Za-z0-9-]{16,80}$/.test(popupNonce)) return false;
  const message = {
    type: 'engos:github-app-install', status, popupNonce,
    projectId: params.get('github_app_project_id') || '',
    connectionId: params.get('github_app_connection_id') || '',
    reason: params.get('github_app_reason') || '',
  };
  try { target.opener?.postMessage(message, target.location.origin); } catch { /* Use the nonce channel below. */ }
  try {
    const channel = new BroadcastChannel(`engos:github-app-install:${popupNonce}`);
    channel.postMessage(message);
    channel.close();
  } catch { /* Callback polling remains available in older browsers. */ }
  // A severed opener cannot close this window; the script-opened popup must close itself.
  target.setTimeout(() => { try { target.close(); } catch { /* Return instructions remain visible. */ } }, 1200);
  return true;
}

export function parseIntegrationOAuthCallback(hash: string): IntegrationOAuthCallback | null {
  const queryIndex = hash.indexOf('?');
  if (queryIndex < 0) return null;
  const params = new URLSearchParams(hash.slice(queryIndex + 1));
  const status = params.get('integration_oauth_status');
  if (!status || !['connected', 'cancelled', 'error'].includes(status)) return null;
  return {
    status: status as IntegrationOAuthStatus,
    provider: params.get('integration_oauth_provider') || '',
    projectId: params.get('integration_oauth_project_id') || '',
    connectionId: params.get('integration_oauth_connection_id') || '',
    reason: params.get('integration_oauth_reason') || '',
    popupNonce: params.get('integration_oauth_nonce') || '',
  };
}

export function parseIntegrationOAuthMessage(data: unknown, nonce: string | null): IntegrationOAuthCallback | null {
  if (!nonce || !data || typeof data !== 'object') return null;
  const message = data as Record<string, unknown>;
  if (message.type !== 'engos:integration-oauth' || message.popupNonce !== nonce) return null;
  if (typeof message.status !== 'string' || !['connected', 'cancelled', 'error'].includes(message.status)) return null;
  if (['provider', 'projectId', 'connectionId', 'reason'].some(key => typeof message[key] !== 'string')) return null;
  return {
    status: message.status as IntegrationOAuthStatus,
    provider: message.provider as string,
    projectId: message.projectId as string,
    connectionId: message.connectionId as string,
    reason: message.reason as string,
    popupNonce: nonce,
  };
}
