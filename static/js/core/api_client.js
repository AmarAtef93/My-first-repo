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

function filenameFromDisposition(header, fallback) {
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(header || '');
  if (!match) return fallback;
  try {
    return decodeURIComponent(match[1]);
  } catch (_) {
    return match[1];
  }
}

/**
 * Downloads an authenticated API file. Plain links cannot send the session
 * header (and tokens must never go in URLs), so every export goes through here.
 * Returns true on success; throws with the server message on failure.
 */
export async function downloadApiFile(url, fallbackName = 'download') {
  const res = await apiFetch(url);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.message || body.error || `Download failed (${res.status})`);
  }
  const blob = await res.blob();
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = objectUrl;
  a.download = filenameFromDisposition(res.headers.get('Content-Disposition'), fallbackName);
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  return true;
}

window.SGHApi = {
  apiFetch,
  downloadApiFile,
  escapeHtml,
  setSessionToken,
  getSessionToken,
};
