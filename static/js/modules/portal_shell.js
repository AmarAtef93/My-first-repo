/**
 * Portal Shell Module — initializes shared API client, state store, fetch token injection, and login gate.
 */
import { apiFetch, escapeHtml, getSessionToken, setSessionToken } from '../core/api_client.js?v=3.2';
import { getState, setState, subscribe } from '../core/state_store.js?v=3.2';

if (!window.__sghFetchWrapped) {
  window.__sghFetchWrapped = true;
  const origFetch = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (url.startsWith('/api/')) {
      const headers = new Headers(init.headers || {});
      const tok = getSessionToken();
      if (tok && !headers.has('X-SGH-Session-Token')) {
        headers.set('X-SGH-Session-Token', tok);
      }
      const res = await origFetch(input, { ...init, headers, credentials: 'same-origin' });
      if (res.status === 401 && !url.startsWith('/api/auth/')) {
        // Only an actual token that stopped working is an "expired session";
        // never replace the first-run setup or password-change panels.
        if (tok) {
          setSessionToken('');
          showLoginOverlay('Session expired. Please sign in again.');
        } else if (activeAuthPanel === null) {
          showLoginOverlay('');
        }
      } else if (res.status === 403 && !url.startsWith('/api/auth/')) {
        const body = await res.clone().json().catch(() => ({}));
        if (body && body.must_change_password) showAuthPanel('change');
      }
      return res;
    }
    return origFetch(input, init);
  };
}

let loginRequired = true;

function updateUserBadge(user) {
  // With sign-in switched off there is nothing to sign out of: hide the dead button.
  const signOutBtn = document.getElementById('signOutBtn');
  if (signOutBtn) signOutBtn.style.display = loginRequired ? '' : 'none';
  const badge = document.getElementById('sidebarUserBadge');
  const auditCard = document.getElementById('adminAuditLogCard');
  if (auditCard) {
    auditCard.style.display = (user && user.role === 'Admin') ? 'flex' : 'none';
  }
  if (!badge) return;
  if (!user) {
    badge.style.display = 'none';
    return;
  }
  badge.style.display = 'flex';
  const nameEl = document.getElementById('sidebarUserName');
  const roleEl = document.getElementById('sidebarUserRole');
  if (nameEl) nameEl.textContent = user.full_name || user.username || '';
  if (roleEl) roleEl.textContent = user.role || '';
}

function buildAuditQueryParams() {
  const p = new URLSearchParams();
  const u = (document.getElementById('auditFilterUser')?.value || '').trim();
  const df = (document.getElementById('auditFilterFrom')?.value || '').trim();
  const dt = (document.getElementById('auditFilterTo')?.value || '').trim();
  const rt = (document.getElementById('auditFilterType')?.value || '').trim();
  const ac = (document.getElementById('auditFilterAction')?.value || '').trim();
  const q = (document.getElementById('auditFilterSearch')?.value || '').trim();
  if (u) p.set('user_id', u);
  if (df) p.set('date_from', df);
  if (dt) p.set('date_to', dt);
  if (rt) p.set('record_type', rt);
  if (ac) p.set('action', ac);
  if (q) p.set('q', q);
  return p.toString();
}

window.loadAuditLog = async () => {
  const tbody = document.getElementById('auditLogTableBody');
  if (!tbody) return;
  tbody.innerHTML = '<tr><td colspan="5" style="padding:16px;">Loading audit trail...</td></tr>';
  const qs = buildAuditQueryParams();
  const res = await apiFetch(`/api/audit-log?${qs}`);
  if (!res.ok) {
    tbody.innerHTML = `<tr><td colspan="5" style="padding:16px; color:var(--danger);">Access denied or failed (${res.status}).</td></tr>`;
    return;
  }
  const data = await res.json();
  const rows = data.events || [];
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="padding:16px; color:var(--text-muted);">No audit records match the current filters.</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map((r) => `
    <tr>
      <td style="padding:8px; border-bottom:1px solid var(--border); white-space:nowrap;">${escapeHtml(r.created_str)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border); font-weight:600;">${escapeHtml(r.user_id || 'system')}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border);">${escapeHtml(r.record_type)} #${escapeHtml(r.record_id || r.request_id)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border);">${escapeHtml(r.action || r.event_type)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border); max-width:440px; word-break:break-word;">
        ${escapeHtml(r.user_note || '')}
        ${r.old_value_json ? `<div style="font-size:11px; color:var(--text-muted);">Old: ${escapeHtml(r.old_value_json)}</div>` : ''}
        ${r.new_value_json ? `<div style="font-size:11px; color:var(--primary);">New: ${escapeHtml(r.new_value_json)}</div>` : ''}
      </td>
    </tr>
  `).join('');
};

window.openAuditLogModal = () => {
  const modal = document.getElementById('auditLogModal');
  if (modal) {
    modal.style.display = 'flex';
    window.loadAuditLog();
  }
};

window.exportAuditLogCsv = async () => {
  const qs = buildAuditQueryParams();
  const res = await apiFetch(`/api/audit-log/export?${qs}`);
  if (!res.ok) return;
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'sgh_audit_log.csv';
  a.click();
  URL.revokeObjectURL(url);
};

window.openReceiptCleanupModal = async () => {
  const modal = document.getElementById('receiptCleanupModal');
  const tbody = document.getElementById('receiptCleanupTableBody');
  const summary = document.getElementById('receiptCleanupSummary');
  if (!modal || !tbody) return;
  modal.style.display = 'flex';
  tbody.innerHTML = '<tr><td colspan="5" style="padding:16px;">Loading...</td></tr>';
  const res = await apiFetch('/api/receipts/cleanup-list');
  const data = await res.json();
  if (summary) {
    summary.textContent = `Blank receipts: ${data.blank_count || 0} visits | Duplicate receipt groups: ${data.duplicate_group_count || 0}`;
  }
  const rows = [
    ...(data.duplicates || []).map((r) => ({ ...r, _issue: `Duplicate (${r.receipt_number})` })),
    ...(data.blanks || []).map((r) => ({ ...r, _issue: 'Blank receipt' })),
  ];
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="5" style="padding:16px; color:var(--success);">All receipts are present and unique.</td></tr>';
    return;
  }
  tbody.innerHTML = rows.slice(0, 150).map((r) => `
    <tr>
      <td style="padding:8px; border-bottom:1px solid var(--border);">#${escapeHtml(r.id)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border);">${escapeHtml(r.patient_name || r.patient_pin)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border);">${escapeHtml(r.visit_date)} • ${escapeHtml(r.service_code || r.service_type)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border); color:var(--warning); font-weight:600;">${escapeHtml(r._issue)}</td>
      <td style="padding:8px; border-bottom:1px solid var(--border); display:flex; gap:6px;">
        <input id="rcptFix-${escapeHtml(r.id)}" type="text" value="${escapeHtml(r.receipt_number || '')}" placeholder="WCS-..." style="padding:5px 8px; border:1px solid var(--border); border-radius:4px; width:150px;" />
        <button type="button" class="ds-btn ds-btn-primary" onclick="saveReceiptCleanupFix(${Number(r.id)})">Save</button>
      </td>
    </tr>
  `).join('');
};

window.saveReceiptCleanupFix = async (visitId) => {
  const inp = document.getElementById(`rcptFix-${visitId}`);
  const val = (inp?.value || '').trim();
  const res = await apiFetch('/api/receipts/cleanup-fix', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ visit_id: visitId, receipt_number: val }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.ok) {
    alert(data.error || 'Failed to save receipt');
    return;
  }
  window.openReceiptCleanupModal();
};

window.loadOperationalReportsPanel = async () => {
  const out = document.getElementById('operationalReportsOutput');
  if (!out) return;
  out.style.display = 'block';
  out.innerHTML = '<div class="ds-skeleton" style="height:80px;"></div>';
  const res = await apiFetch('/api/reports/summary');
  const data = await res.json();
  const totals = data.revenue?.totals || {};
  const unpaid = data.unpaid_balances || [];
  const sched = data.daily_schedule || [];
  out.innerHTML = `
    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
      <h3 style="margin:0;">Operational Summary</h3>
      <button type="button" class="ds-btn" onclick="window.print()">Print Schedule</button>
    </div>
    <p style="margin:0 0 12px;">Total Visits: <strong>${escapeHtml(totals.total_visits)}</strong> | Revenue: <strong>${escapeHtml(totals.total_amount)} EGP</strong> | Paid: <strong>${escapeHtml(totals.total_paid)} EGP</strong> | Remaining: <strong>${escapeHtml(totals.total_remaining)} EGP</strong></p>
    <h4 style="margin:12px 0 6px;">Daily Arrangement Schedule (${sched.length})</h4>
    <div style="overflow:auto; max-height:220px; margin-bottom:12px;">
      <table style="width:100%; border-collapse:collapse; font-size:13px;">
        <thead><tr><th>Request</th><th>Patient</th><th>Scheduled</th><th>Staff</th><th>Amount</th></tr></thead>
        <tbody>${sched.map((s) => `<tr><td>${escapeHtml(s.request_id)}</td><td>${escapeHtml(s.patient_name || s.patient_pin)}</td><td>${escapeHtml(s.scheduled_at)}</td><td>${escapeHtml(s.staff_name || s.assigned_staff_id)}</td><td>${escapeHtml(s.total_amount)}</td></tr>`).join('') || '<tr><td colspan="5">No pending arrangements.</td></tr>'}</tbody>
      </table>
    </div>
    <h4 style="margin:12px 0 6px;">Unpaid Balances (${unpaid.length})</h4>
    <div style="overflow:auto; max-height:220px;">
      <table style="width:100%; border-collapse:collapse; font-size:13px;">
        <thead><tr><th>Visit</th><th>Patient</th><th>Date</th><th>Remaining</th></tr></thead>
        <tbody>${unpaid.map((u) => `<tr><td>#${escapeHtml(u.visit_id)}</td><td>${escapeHtml(u.patient_name || u.patient_pin)}</td><td>${escapeHtml(u.visit_date)}</td><td>${escapeHtml(u.remaining_amount)} EGP</td></tr>`).join('') || '<tr><td colspan="4">All balances settled.</td></tr>'}</tbody>
      </table>
    </div>
  `;
};

window.loadStaffWorkloadPanel = async (groupBy = 'day') => {
  const out = document.getElementById('operationalReportsOutput');
  if (!out) return;
  out.style.display = 'block';
  out.innerHTML = '<div class="ds-skeleton" style="height:80px;"></div>';
  const res = await apiFetch(`/api/workload/staff?group_by=${encodeURIComponent(groupBy)}`);
  const data = await res.json();
  const rows = data.rows || [];
  out.innerHTML = `
    <h3 style="margin:0 0 12px;">Staff Workload (${escapeHtml(groupBy.toUpperCase())})</h3>
    <div style="overflow:auto; max-height:360px;">
      <table style="width:100%; border-collapse:collapse; font-size:13px;">
        <thead><tr><th>Period</th><th>Clinician</th><th>Service</th><th>Visits</th></tr></thead>
        <tbody>${rows.map((r) => `<tr><td>${escapeHtml(r.period)}</td><td>${escapeHtml(r.staff_name)}</td><td>${escapeHtml(r.service_type)}</td><td><strong>${escapeHtml(r.visit_count)}</strong></td></tr>`).join('') || '<tr><td colspan="4">No workload records.</td></tr>'}</tbody>
      </table>
    </div>
  `;
};

const HELP_TOPICS = [
  { title: 'Requests -> Schedule -> Completed Visits', body: 'Log new requests in Requests, assign clinician/date/unique receipt in Schedule, then mark Done to record the visit.' },
  { title: 'Receipt Integrity', body: 'Every completed visit requires a unique non-empty receipt number. Use Settings & Tools -> Receipt Cleanup to fix legacy rows.' },
  { title: 'Encrypted Backups & Restore', body: 'Backups are AES-256 encrypted in %APPDATA%\\SaudiGermanHospital\\HomeCarePortal\\data\\backups (last 30 kept).' },
  { title: 'Keyboard Shortcuts', body: 'Press Ctrl+K for Quick Jump global search, Enter to submit forms, and Esc to close any open modal.' },
];

window.filterInAppHelp = (q = '') => {
  const box = document.getElementById('helpTopicsList');
  if (!box) return;
  const term = String(q || '').trim().toLowerCase();
  const filtered = HELP_TOPICS.filter((t) => !term || t.title.toLowerCase().includes(term) || t.body.toLowerCase().includes(term));
  box.innerHTML = filtered.map((t) => `<div class="ds-tool-card"><h3>${escapeHtml(t.title)}</h3><p>${escapeHtml(t.body)}</p></div>`).join('') || '<p>No matching help topics.</p>';
};

window.openInAppHelpModal = () => {
  const modal = document.getElementById('inAppHelpModal');
  if (modal) {
    modal.style.display = 'flex';
    window.filterInAppHelp('');
  }
};

let activeAuthPanel = null;

const AUTH_PANELS = {
  login: { form: 'loginForm', error: 'loginErrorMsg', focus: 'loginUsername' },
  setup: { form: 'setupForm', error: 'setupErrorMsg', focus: 'setupFullName' },
  change: { form: 'changePasswordForm', error: 'changePwErrorMsg', focus: 'changePwCurrent' },
};

function setAuthError(panel, msg) {
  const errEl = document.getElementById(AUTH_PANELS[panel].error);
  if (!errEl) return;
  errEl.textContent = msg || '';
  errEl.style.display = msg ? 'block' : 'none';
}

export function showAuthPanel(panel, msg = '') {
  const overlay = document.getElementById('loginOverlay');
  if (!overlay || !AUTH_PANELS[panel]) return;
  activeAuthPanel = panel;
  overlay.style.display = 'flex';
  for (const [name, cfg] of Object.entries(AUTH_PANELS)) {
    const form = document.getElementById(cfg.form);
    if (form) form.style.display = name === panel ? 'block' : 'none';
  }
  setAuthError(panel, msg);
  const focusEl = document.getElementById(AUTH_PANELS[panel].focus);
  if (focusEl) setTimeout(() => focusEl.focus(), 50);
}

export function showLoginOverlay(msg = '') {
  showAuthPanel('login', msg);
}

async function completeSignIn(data) {
  setSessionToken(data.token);
  setState({ currentUser: data.user });
  updateUserBadge(data.user);
  if (data.must_change_password) {
    showAuthPanel('change');
    return;
  }
  hideLoginOverlay();
  if (typeof window.bootAuthenticatedPortal === 'function') {
    await window.bootAuthenticatedPortal();
  }
}

async function postJson(url, payload) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  return { res, data };
}

function readValue(id) {
  const el = document.getElementById(id);
  return el ? el.value : '';
}

function clearValues(...ids) {
  for (const id of ids) {
    const el = document.getElementById(id);
    if (el) el.value = '';
  }
}

export function hideLoginOverlay() {
  const overlay = document.getElementById('loginOverlay');
  if (overlay) overlay.style.display = 'none';
  activeAuthPanel = null;
}

async function initAuthGate() {
  const form = document.getElementById('loginForm');
  if (form) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const username = (document.getElementById('loginUsername')?.value || '').trim();
      const password = document.getElementById('loginPassword')?.value || '';
      const errEl = document.getElementById('loginErrorMsg');
      if (errEl) errEl.style.display = 'none';

      const { res, data } = await postJson('/api/auth/login', { username, password });
      if (!res.ok || !data.ok) {
        if (errEl) {
          errEl.textContent = data.error || 'Sign in failed.';
          errEl.style.display = 'block';
        }
        return;
      }
      clearValues('loginPassword');
      await completeSignIn(data);
    });
  }

  const setupForm = document.getElementById('setupForm');
  if (setupForm) {
    setupForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const password = readValue('setupPassword');
      if (password !== readValue('setupPassword2')) {
        setAuthError('setup', 'Passwords do not match.');
        return;
      }
      const { res, data } = await postJson('/api/auth/setup', {
        full_name: readValue('setupFullName').trim(),
        username: readValue('setupUsername').trim(),
        password,
      });
      if (!res.ok || !data.ok) {
        setAuthError('setup', data.error || 'Could not create the administrator account.');
        return;
      }
      clearValues('setupPassword', 'setupPassword2');
      await completeSignIn(data);
    });
  }

  const changeForm = document.getElementById('changePasswordForm');
  if (changeForm) {
    changeForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const newPw = readValue('changePwNew');
      if (newPw !== readValue('changePwNew2')) {
        setAuthError('change', 'New passwords do not match.');
        return;
      }
      const { res, data } = await postJson('/api/auth/change-password', {
        current_password: readValue('changePwCurrent'),
        new_password: newPw,
      });
      if (!res.ok || !data.ok) {
        setAuthError('change', data.error || 'Could not change the password.');
        return;
      }
      clearValues('changePwCurrent', 'changePwNew', 'changePwNew2');
      hideLoginOverlay();
      if (typeof window.bootAuthenticatedPortal === 'function') {
        await window.bootAuthenticatedPortal();
      }
    });
  }

  window.signOutPortal = async () => {
    try {
      await apiFetch('/api/auth/logout', { method: 'POST' });
    } catch (_) {}
    setSessionToken('');
    setState({ currentUser: null });
    updateUserBadge(null);
    const pw = document.getElementById('loginPassword');
    if (pw) pw.value = '';
    showLoginOverlay('');
  };

  try {
    const setupRes = await fetch('/api/auth/setup-status');
    const setup = await setupRes.json().catch(() => ({}));
    if (setup.setup_required) {
      setSessionToken('');
      showAuthPanel('setup');
      return;
    }
  } catch (_) {}

  // The session endpoint answers without a token when the server runs with sign-in
  // switched off (development), so always ask it before showing the login form.
  try {
    const res = await apiFetch('/api/auth/session');
    if (res.ok) {
      const data = await res.json();
      loginRequired = data.login_required !== false;
      setState({ currentUser: data.user });
      updateUserBadge(data.user);
      if (data.user && data.user.must_change_password) {
        showAuthPanel('change');
        return;
      }
      hideLoginOverlay();
      if (typeof window.bootAuthenticatedPortal === 'function') {
        await window.bootAuthenticatedPortal();
      }
      return;
    }
  } catch (_) {}
  setSessionToken('');
  showLoginOverlay('');
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initAuthGate);
} else {
  initAuthGate();
}

export { apiFetch, escapeHtml, getSessionToken, setSessionToken, getState, setState, subscribe };
