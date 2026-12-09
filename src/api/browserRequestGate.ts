// A paused/changed session invalidates replies, including responses already parsing.
let paused = false;
let revision = 0;
let recoveryRevision = 0;
const recoveryListeners = new Set<() => void>();
export function pauseBrowserRequests() { if (!paused) { paused = true; revision++; } }
export function resumeBrowserRequests() {
  if (!paused) return;
  paused = false; revision++; recoveryRevision++;
  recoveryListeners.forEach(listener => listener());
}
export function browserRecoveryRevision() { return recoveryRevision; }
export function subscribeBrowserRecovery(listener: () => void) {
  recoveryListeners.add(listener);
  return () => { recoveryListeners.delete(listener); };
}
export function browserRequestRevision() { return revision; }
export function browserRequestsCurrent(captured: number) { return !paused && captured === revision; }
