import { useAppStore } from '../store';
import { browserRequestRevision, browserRequestsCurrent, pauseBrowserRequests } from './browserRequestGate';

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function apiResponse(path: string, init: RequestInit = {}): Promise<Response> {
  const requestRevision = browserRequestRevision();
  if (!browserRequestsCurrent(requestRevision)) throw new ApiError('Sign in again before continuing. This request was not sent.', 401);
  const state = useAppStore.getState();
  const headers = new Headers(init.headers);
  const isFormData = typeof FormData !== 'undefined' && init.body instanceof FormData;
  if (init.body && !isFormData && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (state.isAuthenticated && state.authMode !== 'oidc') {
    headers.set('X-Dev-User', state.userName);
    headers.set('X-Dev-Role', state.userRole);
  }

  const baseUrl = window.ENGOS_CONFIG?.apiBaseUrl || '/api';
  const response = await fetch(`${baseUrl}${path}`, { ...init, headers, credentials: 'same-origin' });
  if (!browserRequestsCurrent(requestRevision)) throw new ApiError('The sign-in session changed. Refresh evidence before continuing; no request was replayed.', 401);
  if (!response.ok) {
    if (response.status === 401 && state.authMode === 'oidc') {
      pauseBrowserRequests();
      window.dispatchEvent(new Event('engos-session-expired'));
    }
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json() as { detail?: unknown };
      if (typeof body.detail === 'string') message = body.detail;
      else if (body.detail && typeof body.detail === 'object' && 'message' in body.detail && typeof body.detail.message === 'string') {
        message = body.detail.message;
      }
    } catch {
      // Keep the generic status message if the server did not return JSON.
    }
    throw new ApiError(message, response.status);
  }
  return response;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const revision = browserRequestRevision();
  const body = await (await apiResponse(path, init)).json() as T;
  if (!browserRequestsCurrent(revision)) throw new ApiError('The sign-in session changed. Refresh evidence before continuing; no request was replayed.', 401);
  return body;
}

export async function apiBlob(path: string, init: RequestInit = {}): Promise<Blob> {
  const revision = browserRequestRevision();
  const body = await (await apiResponse(path, init)).blob();
  if (!browserRequestsCurrent(revision)) throw new ApiError('The sign-in session changed. Refresh evidence before continuing; no request was replayed.', 401);
  return body;
}
