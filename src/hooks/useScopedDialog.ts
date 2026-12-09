import { useCallback, useEffect, useRef, useState } from 'react';
import { useAppStore } from '../store';

const scopeKey = (projectId: string | null) => {
  const state = useAppStore.getState();
  return JSON.stringify([projectId, state.currentProjectId, state.currentWorkspaceId, state.currentProject, state.currentWorkspace,
    state.currentEnvironment, state.userRole, state.userName, state.authSubject, state.authMode, state.isAuthenticated, state.activeView]);
};

/** Keep a submitted write bound to its original context, even if its reply arrives after closing. */
export function useScopedDialog(projectId: string | null, onClose: () => void) {
  useAppStore();
  const scope = scopeKey(projectId);
  const [openedScope] = useState(scope);
  const target = useRef(projectId);
  target.current = projectId;
  const mounted = useRef(true);
  const close = useRef(onClose);
  close.current = onClose;
  const reader = useRef<AbortController | null>(null);
  const writing = useRef(false);
  const dialogRef = useRef<HTMLElement>(null);
  const isCurrent = useCallback(() => mounted.current && scopeKey(target.current) === openedScope, [openedScope]);
  const startRead = useCallback(() => {
    reader.current?.abort();
    reader.current = new AbortController();
    return reader.current.signal;
  }, []);
  const beginMutation = useCallback(() => {
    if (!isCurrent() || writing.current) return false;
    writing.current = true;
    return true;
  }, [isCurrent]);
  const endMutation = useCallback(() => { writing.current = false; }, []);
  useEffect(() => {
    mounted.current = true;
    const previous = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); close.current(); }
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)') ?? [])
        .filter(control => control.getClientRects().length > 0);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialogRef.current)) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialogRef.current)) { event.preventDefault(); first?.focus(); }
    };
    document.addEventListener('keydown', keydown);
    return () => {
      mounted.current = false;
      reader.current?.abort();
      document.removeEventListener('keydown', keydown);
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  useEffect(() => { if (scope !== openedScope) { reader.current?.abort(); close.current(); } }, [scope, openedScope]);
  return { active: scope === openedScope, isCurrent, startRead, beginMutation, endMutation, dialogRef };
}
