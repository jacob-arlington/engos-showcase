(() => {
  const params = new URLSearchParams(location.hash.slice(1));
  const nonce = params.get('nonce') || '';
  const status = params.get('status');
  const result = document.getElementById('session-result');
  if (!/^[A-Za-z0-9-]{16,80}$/.test(nonce) || !['complete', 'error'].includes(status)) {
    if (result) result.textContent = 'Close this window and start sign-in again from EngOS.';
    return;
  }
  // This is a notification only; the parent must verify the actual server session.
  try { window.opener?.postMessage({ type: 'engos:session-complete', nonce, status }, location.origin); } catch { /* Parent polling remains available. */ }
  if (result) result.textContent = status === 'complete' ? 'Sign-in finished. Returning to EngOS...' : 'Sign-in could not be verified. Return to EngOS to try again.';
  setTimeout(() => { try { window.close(); } catch { /* The return instruction remains visible. */ } }, 1200);
})();
