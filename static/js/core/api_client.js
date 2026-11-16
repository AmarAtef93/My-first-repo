/**
 * Shared API Client & HTML Escaping Helper
 */
let _sessionToken = '';

export function setSessionToken(token) {
  _sessionToken = String(token || '');
  try {
    window.__SGH_SESSION_TOKEN = _sessionToken;
    if (_sessionToken) sessionStorage.setItem('sgh_session_token', _sessionToken);
    else sessionStorage.removeItem('sgh_session_token');
  } catch (_) {}
}

export function getSessionToken() {
  if (_sessionToken) return _sessionToken;
  try {
    return window.__SGH_SESSION_TOKEN || sessionStorage.getItem('sgh_session_token') || '';
  } catch (_) {
    return '';
  }
}

export function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const tok = getSessionToken();
  if (tok && !headers.has('X-SGH-Session-Token')) {
    headers.set('X-SGH-Session-Token', tok);
  }
  return fetch(url, { ...options, headers, credentials: 'same-origin' });
}

window.SGHApi = {
  apiFetch,
  escapeHtml,
  setSessionToken,
  getSessionToken,
};
