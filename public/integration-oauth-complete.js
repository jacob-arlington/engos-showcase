(() => {
  const queryIndex = window.location.hash.indexOf('?');
  const params = new URLSearchParams(queryIndex < 0 ? '' : window.location.hash.slice(queryIndex + 1));
  const status = params.get('integration_oauth_status');
  const popupNonce = params.get('integration_oauth_nonce') || '';
  const resultText = document.getElementById('oauth-result');
  if (!['connected', 'cancelled', 'error'].includes(status) || !/^[A-Za-z0-9-]{16,80}$/.test(popupNonce)) {
    if (resultText) resultText.textContent = 'This sign-in could not be matched to EngOS. Close this window and start again from EngOS.';
    return;
  }

  // Only completion metadata is relayed. Tokens and the provider code never leave the server.
  const message = {
    type: 'engos:integration-oauth',
    status,
    provider: params.get('integration_oauth_provider') || '',
    projectId: params.get('integration_oauth_project_id') || '',
    connectionId: params.get('integration_oauth_connection_id') || '',
    reason: params.get('integration_oauth_reason') || '',
    popupNonce,
  };
  try {
    if (window.opener && !window.opener.closed) {
      window.opener.postMessage(message, window.location.origin);
    }
  } catch {
    // A provider may have severed the opener; use the same-origin completion channel below.
  }
  try {
    const channel = new BroadcastChannel(`engos:integration-oauth:${popupNonce}`);
    channel.postMessage(message);
    channel.close();
  } catch {
    // Older browsers still support the parent dialog's callback-URL polling fallback.
  }
  if (resultText) resultText.textContent = 'Sign-in finished. Returning to your original EngOS window...';
  // Leave time for the parent's polling fallback as well as message/channel delivery.
  window.setTimeout(() => {
    try { window.close(); } catch { /* The fallback instruction below remains visible. */ }
    if (resultText) resultText.textContent = 'You can close this window and return to your original EngOS window.';
  }, 1200);
})();
