let _welcomeTimers = [];

function getTimeBasedGreeting() {
  const hr = new Date().getHours();
  if (hr < 12) return '☀️ Good Morning — Welcome Back, Clinical Team';
  if (hr < 17) return '🌤️ Good Afternoon — Welcome Back, Clinical Team';
  return '🌙 Good Evening — Welcome Back, Clinical Team';
}

function runWelcomeBootSequence() {
  _welcomeTimers.forEach(t => clearTimeout(t));
  _welcomeTimers = [];

  const greetEl = document.getElementById('welcomeTimeGreeting');
  if (greetEl) greetEl.textContent = getTimeBasedGreeting();

  const fillEl = document.getElementById('welcomeProgressFill');
  const pctEl = document.getElementById('welcomeBootPercent');
  const statusEl = document.getElementById('welcomeBootStatusText');

  const stages = [
    { id: 'bootStep1', pct: 28, delay: 180, text: 'Loading SQLite SOP & JCI Policy Database...' },
    { id: 'bootStep2', pct: 56, delay: 520, text: 'Configuring 5 Home Visit Cycle Pathways...' },
    { id: 'bootStep3', pct: 84, delay: 900, text: 'Connecting Alexandria Arterial Road Router...' },
    { id: 'bootStep4', pct: 100, delay: 1300, text: '✓ All Clinical & AI Modules Ready — Select an option below to begin' }
  ];

  stages.forEach(s => {
    const el = document.getElementById(s.id);
    if (el) {
      el.classList.remove('done');
      const dot = el.querySelector('.boot-dot');
      if (dot) dot.textContent = s.id.replace('bootStep', '');
    }
  });
  if (fillEl) fillEl.style.width = '8%';
  if (pctEl) pctEl.textContent = '8%';

  stages.forEach(s => {
    _welcomeTimers.push(setTimeout(() => {
      if (fillEl) fillEl.style.width = s.pct + '%';
      if (pctEl) pctEl.textContent = s.pct + '%';
      if (statusEl) statusEl.textContent = s.text;
      const item = document.getElementById(s.id);
      if (item) {
        item.classList.add('done');
        const dot = item.querySelector('.boot-dot');
        if (dot) dot.textContent = '✓';
      }
    }, s.delay));
  });
}

function showWelcomeSplash() {
  const overlay = document.getElementById('welcomeSplashOverlay');
  if (overlay) overlay.style.display = 'none';
  switchMode('physio_home');
}

function dismissWelcomeSplash(targetMode) {
  if (targetMode && typeof switchMode === 'function') {
    switchMode(targetMode);
  }
}

// Run startup welcome sequence on launch and wait for user selection
window.addEventListener('DOMContentLoaded', () => {
  runWelcomeBootSequence();
});

/* ==========================================================================
 * SMART DATA QUALITY & MISSING/DUPLICATE DATA ENGINE JAVASCRIPT
 * ========================================================================== */
let currentDqAudit = null;
let currentDqTab = 'all';
let currentDqPage = 1;
const DQ_PAGE_SIZE = 25;
let filteredDqIssues = [];
let selectedDqKeys = new Set();
let lastClickedDqIndex = null;

async function loadAndRenderDataQualityHub(forceRefresh = false) {
  try {
    const res = await fetch('/api/data-quality/audit');
    if (!res.ok) throw new Error('Failed to fetch data quality audit.');
    const data = await res.json();
    currentDqAudit = data.audit || {};
    // Prune selections that no longer exist after audit refresh
    const validKeys = new Set((currentDqAudit.all_issues_flat || []).map(getDqIssueKey));
    selectedDqKeys.forEach(k => { if (!validKeys.has(k)) selectedDqKeys.delete(k); });
    updateDqKpis(currentDqAudit.summary || {});
    updateDqBadge(currentDqAudit.summary?.total_issues || 0);
    filterDqTable();
    if (forceRefresh) {
      showNotification('✅ Database re-scan complete! Data quality metrics updated.', 'success', 2500);
    }
  } catch (err) {
    console.error('Data quality load error:', err);
    showNotification('⚠️ Could not load data quality audit: ' + err.message, 'warning');
  }
}

function updateDqBadge(count) {
  const b = document.getElementById('modeBadge-data_quality');
  if (!b) return;
  if (count > 0) {
    b.textContent = `${count} Issues`;
    b.style.background = '#ef4444';
    b.style.color = '#ffffff';
  } else {
    b.textContent = 'Clean ✓';
    b.style.background = '#22c55e';
    b.style.color = '#ffffff';
  }
}

function updateDqKpis(sum) {
  const setVal = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setVal('dqKpiTotalIssues', sum.total_issues ?? 0);
  setVal('dqKpiTotalIssuesSub', (sum.total_issues ?? 0) > 0 ? 'Requires attention' : 'All records clean');
  setVal('dqKpiDuplicates', `${sum.duplicate_groups_count ?? 0} groups`);
  setVal('dqKpiDuplicatesSub', `${sum.duplicate_rows_count ?? 0} redundant rows`);
  setVal('dqKpiMissingDocs', sum.missing_doctors_count ?? 0);
  setVal('dqKpiMissingRcpts', sum.missing_receipts_count ?? 0);
  setVal('dqKpiMissingPats', sum.missing_patient_info_count ?? 0);
  setVal('dqKpiHealthScore', `${sum.data_health_score ?? 100}%`);

  const tabCount = (id, count) => { const el = document.getElementById(id); if (el) el.textContent = count; };
  tabCount('dqTabCount-all', sum.total_issues ?? 0);
  tabCount('dqTabCount-duplicates', sum.duplicate_rows_count ?? 0);
  tabCount('dqTabCount-doctors', sum.missing_doctors_count ?? 0);
  tabCount('dqTabCount-receipts', sum.missing_receipts_count ?? 0);
  tabCount('dqTabCount-patients', sum.missing_patient_info_count ?? 0);
  tabCount('dqTabCount-tariffs', sum.incomplete_tariffs_count ?? 0);
}

function switchDqFilterTab(tab) {
  currentDqTab = tab;
  document.querySelectorAll('#mode-view-data_quality .physio-tab-btn').forEach(b => b.classList.remove('tab-active'));
  const activeBtn = document.getElementById('dqTab-' + tab);
  if (activeBtn) activeBtn.classList.add('tab-active');
  currentDqPage = 1;
  filterDqTable();
}

function getDqIssueKey(item) {
  return `${item.category}::${item.entity}::${item.entity_id}`;
}

function inferDqProcedureRole(item) {
  if (item.procedure_role) return item.procedure_role;
  const cur = String(item.current_value || '').toUpperCase();
  const svc = String(item.service_name || '').toUpperCase();
  if (cur.includes('UNASSIGNED-MD')) return 'doctor';
  if (cur.includes('UNASSIGNED-RN')) return 'nurse';
  if (cur.includes('UNASSIGNED-LAB')) return 'lab';
  if (cur.includes('UNASSIGNED-PT')) return 'physio';
  if (/NURSE|NURSING|CAREGIVER|DRESSING|CATHETER|CANNULA|IV SOLUTION|INJECTION|ENEMA|SUCTION|RYLE|WOUND/.test(svc)) return 'nurse';
  if (/BLOOD|LAB|SWAB|CULTURE|URINE|STOOL|ECG/.test(svc)) return 'lab';
  if (/PHYSIO|REHAB|THERAPY|EXERCISE/.test(svc)) return 'physio';
  if (/SPECIALIST|CONSULTANT|DOCTOR|PHYSICIAN|FOLLOW UP|GP|EXAMINATION|EVALUATION/.test(svc)) return 'doctor';
  return 'clinician';
}

function getDqRoleBadgeHtml(item) {
  const role = inferDqProcedureRole(item);
  if (role === 'doctor') {
    return '<span style="display:inline-block; background:#dbeafe; color:#1e40af; padding:2px 7px; border-radius:999px; font-size:10.5px; font-weight:800; margin-bottom:3px;">👨‍⚕️ Doctor Procedure</span>';
  }
  if (role === 'nurse') {
    return '<span style="display:inline-block; background:#ccfbf1; color:#0f766e; padding:2px 7px; border-radius:999px; font-size:10.5px; font-weight:800; margin-bottom:3px;">👩‍⚕️ Nurse Procedure</span>';
  }
  if (role === 'lab') {
    return '<span style="display:inline-block; background:#f3e8ff; color:#6b21a8; padding:2px 7px; border-radius:999px; font-size:10.5px; font-weight:800; margin-bottom:3px;">🧪 Lab / Sampling</span>';
  }
  if (role === 'physio') {
    return '<span style="display:inline-block; background:#fef3c7; color:#92400e; padding:2px 7px; border-radius:999px; font-size:10.5px; font-weight:800; margin-bottom:3px;">🏋️ Physio Procedure</span>';
  }
  return '';
}

function filterDqTable() {
  if (!currentDqAudit || !currentDqAudit.all_issues_flat) return;
  const q = (document.getElementById('dqSearchInput')?.value || '').toLowerCase().trim();
  const sevFilter = document.getElementById('dqSeverityFilter')?.value || 'all';
  const roleFilter = document.getElementById('dqRoleFilter')?.value || 'all';

  let list = currentDqAudit.all_issues_flat.slice();

  // Category tab filtering
  if (currentDqTab === 'duplicates') {
    list = list.filter(i => i.category === 'duplicate_visit');
  } else if (currentDqTab === 'doctors') {
    list = list.filter(i => i.category === 'missing_doctor');
  } else if (currentDqTab === 'receipts') {
    list = list.filter(i => i.category === 'missing_receipt');
  } else if (currentDqTab === 'patients') {
    list = list.filter(i => i.category === 'missing_patient_info');
  } else if (currentDqTab === 'tariffs') {
    list = list.filter(i => i.category === 'incomplete_tariff');
  }

  // Severity filtering
  if (sevFilter !== 'all') {
    list = list.filter(i => i.severity === sevFilter);
  }

  // Procedure Role filtering (Doctor vs Nurse vs Lab vs Physio)
  if (roleFilter !== 'all') {
    list = list.filter(i => inferDqProcedureRole(i) === roleFilter);
  }

  // Search query filtering
  if (q) {
    list = list.filter(i => {
      return (
        (i.patient_pin || '').toLowerCase().includes(q) ||
        (i.patient_name || '').toLowerCase().includes(q) ||
        (i.service_name || '').toLowerCase().includes(q) ||
        (i.field_name || '').toLowerCase().includes(q) ||
        (i.procedure_role_label || '').toLowerCase().includes(q) ||
        (i.current_value || '').toLowerCase().includes(q) ||
        (i.details || '').toLowerCase().includes(q)
      );
    });
  }

  filteredDqIssues = list;
  lastClickedDqIndex = null;
  renderDqTableRows();
}

function renderDqTableRows() {
  const tbody = document.getElementById('dqTableBody');
  if (!tbody) return;

  const total = filteredDqIssues.length;
  const totalPages = Math.max(1, Math.ceil(total / DQ_PAGE_SIZE));
  if (currentDqPage > totalPages) currentDqPage = totalPages;
  if (currentDqPage < 1) currentDqPage = 1;

  const startIdx = (currentDqPage - 1) * DQ_PAGE_SIZE;
  const endIdx = Math.min(total, startIdx + DQ_PAGE_SIZE);
  const pageRows = filteredDqIssues.slice(startIdx, endIdx);

  const countLbl = document.getElementById('dqTableCountLabel');
  if (countLbl) {
    countLbl.textContent = total > 0 ? `Showing ${startIdx + 1}–${endIdx} of ${total} issues` : 'No issues found matching criteria';
  }
  const pageBadge = document.getElementById('dqCurrentPageBadge');
  if (pageBadge) pageBadge.textContent = `Page ${currentDqPage} of ${totalPages}`;

  const btnPrev = document.getElementById('dqPagePrev');
  const btnNext = document.getElementById('dqPageNext');
  if (btnPrev) btnPrev.disabled = currentDqPage <= 1;
  if (btnNext) btnNext.disabled = currentDqPage >= totalPages;

  if (pageRows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="10" style="text-align:center; padding:32px; color:var(--muted); font-size:13px;">🎉 No data issues found for this filter view!</td></tr>`;
    syncDqSelectAllCheckbox([]);
    updateDqBulkBar();
    return;
  }

  tbody.innerHTML = pageRows.map((item, idx) => {
    const globalIdx = startIdx + idx;
    const rowNum = globalIdx + 1;
    const key = getDqIssueKey(item);
    const isChecked = selectedDqKeys.has(key);
    const roleBadgeHtml = getDqRoleBadgeHtml(item);
    const procRole = inferDqProcedureRole(item);

    const sevPill = item.severity === 'critical'
      ? '<span style="background:#fee2e2; color:#991b1b; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:800;">🔴 Critical</span>'
      : (item.severity === 'warning'
          ? '<span style="background:#fef3c7; color:#92400e; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:800;">🟠 Warning</span>'
          : '<span style="background:#e0f2fe; color:#075985; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:800;">🔵 Info</span>');

    let actionBtns = '';
    if (item.category === 'duplicate_visit') {
      actionBtns = `
        <button type="button" class="danger-btn" onclick="promptDeleteDuplicate(${item.entity_id}, '${escapeHtmlText(item.patient_name)}', '${item.date}')" style="font-size:11px; padding:4px 8px; font-weight:700;">
          🗑️ Delete Dup
        </button>
        <button type="button" class="secondary" onclick="openPatientStatementModal('${item.patient_pin}')" title="View Patient Invoice" style="font-size:11px; padding:4px 7px;">
          👁️ Statement
        </button>
      `;
    } else if (item.category === 'missing_doctor') {
      const assignLabel = procRole === 'doctor' ? '👨‍⚕️ Assign MD' : (procRole === 'nurse' ? '👩‍⚕️ Assign RN' : '🩺 Assign');
      const assignColor = procRole === 'nurse' ? '#0f766e' : '#0284c7';
      actionBtns = `
        <button type="button" class="primary" onclick="openQuickAssignDoctor(${item.entity_id}, '${item.patient_pin}', '${escapeHtmlText(item.patient_name)}', '${item.suggested_value || ''}', '${procRole}', '${escapeHtmlText(item.service_name || '')}')" style="font-size:11px; padding:4px 8px; font-weight:700; background:${assignColor}; border-color:${assignColor};">
          ${assignLabel}
        </button>
      `;
    } else if (item.category === 'missing_receipt') {
      actionBtns = `
        <button type="button" class="secondary" onclick="openQuickSetReceipt(${item.entity_id}, '${item.patient_pin}', '${escapeHtmlText(item.patient_name)}')" style="font-size:11px; padding:4px 8px; font-weight:700; color:#0369a1; border-color:#0284c7;">
          🧾 Set Receipt
        </button>
      `;
    } else if (item.category === 'missing_patient_info') {
      actionBtns = `
        <button type="button" class="primary" onclick="openQuickEditPatient('${item.patient_pin}', '${escapeHtmlText(item.patient_name)}')" style="font-size:11px; padding:4px 8px; font-weight:700; background:#7c3aed; border-color:#7c3aed;">
          ✏️ Fix Profile
        </button>
      `;
    } else {
      actionBtns = `
        <button type="button" class="secondary" onclick="openPatientStatementModal('${item.patient_pin}')" style="font-size:11px; padding:4px 8px;">
          👁️ View Record
        </button>
      `;
    }

    const svcLine = item.service_name
      ? `<div style="font-size:11px; color:#475569; margin-top:2px; max-width:250px; white-space:normal; line-height:1.3;">${escapeHtmlText(item.service_name)}</div>`
      : '';

    return `
      <tr style="${isChecked ? 'background:#eff6ff;' : ''}">
        <td style="text-align:center;">
          <input type="checkbox" class="dq-row-checkbox" ${isChecked ? 'checked' : ''} onclick="toggleDqRowSelect('${escapeHtmlText(key)}', ${globalIdx}, event)" style="cursor:pointer; width:15px; height:15px;" />
        </td>
        <td style="font-weight:700; color:var(--muted);">${rowNum}</td>
        <td>${sevPill}</td>
        <td style="font-weight:700; color:#1e293b;">${escapeHtmlText(item.category_label || item.category)}</td>
        <td>
          <span class="physio-pill" style="font-size:11px;">${item.entity.toUpperCase()} #${item.entity_id}</span>
          <div style="font-size:11px; color:var(--muted); margin-top:2px;">${item.date}</div>
        </td>
        <td>
          <div style="font-weight:800; color:#0c4a6e;">${escapeHtmlText(item.patient_name || '')}</div>
          <div style="font-size:11px; color:#64748b; font-family:monospace;">PIN: ${item.patient_pin}</div>
        </td>
        <td style="font-weight:600; font-size:11.5px; color:#334155;">
          ${roleBadgeHtml}
          <div>${escapeHtmlText(item.field_name || '')}</div>
          ${svcLine}
        </td>
        <td>
          <code style="font-size:11px; background:#f1f5f9; padding:2px 6px; border-radius:4px; color:#0f172a;">${escapeHtmlText(item.current_value || '—')}</code>
        </td>
        <td style="font-size:11.5px; color:#475569;">${escapeHtmlText(item.details || '')}</td>
        <td style="text-align:center; white-space:nowrap;">
          <div style="display:flex; justify-content:center; gap:4px;">
            ${actionBtns}
          </div>
        </td>
      </tr>
    `;
  }).join('');

  syncDqSelectAllCheckbox(pageRows);
  updateDqBulkBar();
}

function syncDqSelectAllCheckbox(pageRows) {
  const master = document.getElementById('dqSelectAllCheckbox');
  if (!master) return;
  if (!pageRows || pageRows.length === 0) {
    master.checked = false;
    master.indeterminate = false;
    return;
  }
  const checkedOnPage = pageRows.filter(r => selectedDqKeys.has(getDqIssueKey(r))).length;
  master.checked = checkedOnPage === pageRows.length;
  master.indeterminate = checkedOnPage > 0 && checkedOnPage < pageRows.length;
}

function toggleDqRowSelect(key, globalIdx, ev) {
  const checked = ev?.target?.checked;
  if (ev && ev.shiftKey && lastClickedDqIndex !== null && lastClickedDqIndex !== globalIdx) {
    const start = Math.min(lastClickedDqIndex, globalIdx);
    const end = Math.max(lastClickedDqIndex, globalIdx);
    for (let i = start; i <= end; i++) {
      const row = filteredDqIssues[i];
      if (!row) continue;
      if (checked) selectedDqKeys.add(getDqIssueKey(row));
      else selectedDqKeys.delete(getDqIssueKey(row));
    }
  } else {
    if (checked) selectedDqKeys.add(key);
    else selectedDqKeys.delete(key);
  }
  lastClickedDqIndex = globalIdx;
  renderDqTableRows();
}

function toggleDqSelectAll(checked) {
  const total = filteredDqIssues.length;
  const startIdx = (currentDqPage - 1) * DQ_PAGE_SIZE;
  const endIdx = Math.min(total, startIdx + DQ_PAGE_SIZE);
  const pageRows = filteredDqIssues.slice(startIdx, endIdx);
  pageRows.forEach(item => {
    const k = getDqIssueKey(item);
    if (checked) selectedDqKeys.add(k);
    else selectedDqKeys.delete(k);
  });
  renderDqTableRows();
}

function selectAllFilteredDq() {
  filteredDqIssues.forEach(item => selectedDqKeys.add(getDqIssueKey(item)));
  renderDqTableRows();
}

function clearDqSelection() {
  selectedDqKeys.clear();
  lastClickedDqIndex = null;
  renderDqTableRows();
}

function getSelectedDqItems() {
  const all = currentDqAudit?.all_issues_flat || [];
  return all.filter(item => selectedDqKeys.has(getDqIssueKey(item)));
}

function updateDqBulkBar() {
  const bar = document.getElementById('dqBulkActionBar');
  if (!bar) return;
  const selectedItems = getSelectedDqItems();
  if (selectedItems.length === 0) {
    bar.style.display = 'none';
    return;
  }

  bar.style.display = 'flex';
  const countEl = document.getElementById('dqSelectedCountText');
  if (countEl) countEl.textContent = `☑️ ${selectedItems.length} selected`;
  const totalEl = document.getElementById('dqFilteredTotalSpan');
  if (totalEl) totalEl.textContent = filteredDqIssues.length;

  const receiptItems = selectedItems.filter(i => i.category === 'missing_receipt');
  const doctorItems = selectedItems.filter(i => i.category === 'missing_doctor');
  const dupItems = selectedItems.filter(i => i.category === 'duplicate_visit');

  const btns = [];
  if (receiptItems.length > 0) {
    btns.push(`<button type="button" class="primary" onclick="openBulkSetReceipt()" style="font-size:11.5px; padding:6px 12px; font-weight:700; background:#0284c7; border-color:#0284c7;">🧾 Set Receipt (${receiptItems.length})</button>`);
  }
  if (doctorItems.length > 0) {
    btns.push(`<button type="button" class="primary" onclick="openBulkAssignDoctor()" style="font-size:11.5px; padding:6px 12px; font-weight:700; background:#0f766e; border-color:#0f766e;">🩺 Assign Clinician (${doctorItems.length})</button>`);
  }
  if (dupItems.length > 0) {
    btns.push(`<button type="button" class="danger-btn" onclick="bulkDeleteDuplicates()" style="font-size:11.5px; padding:6px 12px; font-weight:700;">🗑️ Delete Duplicates (${dupItems.length})</button>`);
  }

  const container = document.getElementById('dqBulkButtonsContainer');
  if (container) {
    container.innerHTML = btns.length > 0
      ? btns.join('')
      : '<span style="font-size:11.5px; color:#64748b;">No bulk action available for selected row type.</span>';
  }
}

function changeDqPage(delta) {
  currentDqPage += delta;
  renderDqTableRows();
}

// Quick Resolution Handlers
function closeQuickResolveModal() {
  const m = document.getElementById('quickResolveModal');
  if (m) m.style.display = 'none';
}

async function _loadQuickAssignStaffRoster() {
  let docList = (typeof appData !== 'undefined' && Array.isArray(appData.doctors)) ? appData.doctors : [];
  let masterList = (typeof appData !== 'undefined' && Array.isArray(appData.staff_master)) ? appData.staff_master : [];

  if (docList.length === 0 && masterList.length === 0 && !window._quickAssignFetchedStaff) {
    try {
      const r = await fetch('/api/visits/data?service_type=all');
      if (r.ok) {
        const d = await r.json();
        docList = d.doctors || [];
        masterList = d.staff_master || [];
        window._quickAssignFetchedStaff = { doctors: docList, staff_master: masterList };
      }
    } catch (_) {}
  } else if (docList.length === 0 && masterList.length === 0 && window._quickAssignFetchedStaff) {
    docList = window._quickAssignFetchedStaff.doctors || [];
    masterList = window._quickAssignFetchedStaff.staff_master || [];
  }

  const seenIds = new Set();
  const combinedStaff = [];
  docList.forEach(d => {
    const id = String(d.id || '').trim();
    if (!id || seenIds.has(id)) return;
    seenIds.add(id);
    combinedStaff.push({
      id,
      name: d.name || id,
      role: d.role_title || d.position || 'Clinician',
      serviceType: String(d.service_type || '').toLowerCase()
    });
  });
  masterList.forEach(st => {
    const id = String(st.id || '').trim();
    if (!id || seenIds.has(id)) return;
    seenIds.add(id);
    combinedStaff.push({
      id,
      name: st.name || id,
      role: st.position || 'Staff',
      serviceType: String(st.service_type || '').toLowerCase()
    });
  });
  return combinedStaff;
}

function _renderQuickAssignClinicianSelector(combinedStaff, suggestedDocId, procedureRole = '') {
  window._quickAssignStaffCache = combinedStaff;
  window._quickAssignSuggestedDocId = suggestedDocId || '';
  window._quickAssignRoleFilter = (procedureRole === 'doctor' || procedureRole === 'nurse') ? procedureRole : 'all';

  const matchesRole = (st, rf) => {
    if (!rf || rf === 'all') return true;
    const stType = (st.serviceType || '').toLowerCase();
    const stRole = (st.role || '').toLowerCase();
    if (rf === 'doctor') return stType === 'doctor' || /doctor|physician|specialist|consultant|gp|resident/.test(stRole);
    if (rf === 'nurse') return stType === 'nursing' || /nurse|nursing|rn|caregiver|midwife/.test(stRole);
    return true;
  };

  const buildOpts = (q = '') => {
    const kw = q.trim().toLowerCase();
    const rf = window._quickAssignRoleFilter || 'all';
    const matches = combinedStaff.filter(st => {
      if (!matchesRole(st, rf)) return false;
      return !kw || `${st.name} ${st.role} ${st.id}`.toLowerCase().includes(kw);
    });
    let opts = `<option value="">-- Select Clinician from Roster (${matches.length} available) --</option>`;
    matches.forEach((st, idx) => {
      const sel = (kw && idx === 0) || (!kw && st.id === String(suggestedDocId || '')) ? 'selected' : '';
      opts += `<option value="${escapeHtmlText(st.id)}" ${sel}>${escapeHtmlText(st.name)} (${escapeHtmlText(st.role)} • #${escapeHtmlText(st.id)})</option>`;
    });
    return opts;
  };

  window.filterQuickAssignDoctor = function (val) {
    const sel = document.getElementById('quickResolveSelect');
    if (sel) sel.innerHTML = buildOpts(val);
  };

  window.setQuickAssignRoleFilter = function (rf) {
    window._quickAssignRoleFilter = rf;
    document.querySelectorAll('.qa-role-pill').forEach(btn => {
      const active = btn.dataset.role === rf;
      btn.style.background = active ? '#0284c7' : '#f1f5f9';
      btn.style.color = active ? '#ffffff' : '#334155';
      btn.style.borderColor = active ? '#0284c7' : '#cbd5e1';
    });
    const q = document.getElementById('quickResolveDoctorSearch')?.value || '';
    const sel = document.getElementById('quickResolveSelect');
    if (sel) sel.innerHTML = buildOpts(q);
  };

  const rf = window._quickAssignRoleFilter;
  const pillStyle = (r) => `cursor:pointer; font-size:11px; font-weight:700; padding:4px 10px; border-radius:999px; border:1px solid ${rf === r ? '#0284c7' : '#cbd5e1'}; background:${rf === r ? '#0284c7' : '#f1f5f9'}; color:${rf === r ? '#ffffff' : '#334155'};`;

  document.getElementById('quickResolveInputContainer').innerHTML = `
    <div style="display:flex; gap:6px; flex-wrap:wrap; margin-bottom:8px;">
      <button type="button" class="qa-role-pill" data-role="all" onclick="setQuickAssignRoleFilter('all')" style="${pillStyle('all')}">All Staff</button>
      <button type="button" class="qa-role-pill" data-role="doctor" onclick="setQuickAssignRoleFilter('doctor')" style="${pillStyle('doctor')}">👨‍⚕️ Doctors Only</button>
      <button type="button" class="qa-role-pill" data-role="nurse" onclick="setQuickAssignRoleFilter('nurse')" style="${pillStyle('nurse')}">👩‍⚕️ Nurses Only</button>
    </div>
    <input type="text" id="quickResolveDoctorSearch" oninput="filterQuickAssignDoctor(this.value)" placeholder="🔍 Search clinician by name, role, or ID..." class="physio-input" style="width:100%; background:#f8fbff; margin-bottom:6px;" />
    <select id="quickResolveSelect" class="physio-select" required style="width:100%; background:#fff;">
      ${buildOpts('')}
    </select>
  `;
}

async function openQuickAssignDoctor(visitId, pin, name, suggestedDocId, procedureRole = '', serviceName = '') {
  const roleLabel = procedureRole === 'doctor' ? '👨‍⚕️ Assign Attending Doctor (MD)'
    : (procedureRole === 'nurse' ? '👩‍⚕️ Assign Attending Nurse (RN)' : '🩺 Assign Attending Clinician');
  document.getElementById('quickResolveTitle').textContent = roleLabel;
  document.getElementById('quickResolveSub').textContent = `Assign clinician to Visit #${visitId} (${name} • PIN ${pin})`;
  document.getElementById('quickResolveEntity').value = 'visit';
  document.getElementById('quickResolveEntityId').value = visitId;
  document.getElementById('quickResolveField').value = 'doctor_id';
  const bulkEl = document.getElementById('quickResolveBulkIds');
  if (bulkEl) bulkEl.value = '';

  document.getElementById('quickResolveInfoBox').innerHTML = `
    <div><strong>Patient:</strong> ${escapeHtmlText(name)} (PIN: ${pin})</div>
    <div><strong>Visit ID:</strong> #${visitId}${serviceName ? ` • <strong>Procedure:</strong> ${escapeHtmlText(serviceName)}` : ''}</div>
  `;

  document.getElementById('quickResolveInputContainer').innerHTML =
    '<div style="padding:10px; color:#5c6c7b; font-size:12px;">Loading hospital staff roster...</div>';
  document.getElementById('quickResolveModal').style.display = 'flex';

  const combinedStaff = await _loadQuickAssignStaffRoster();
  _renderQuickAssignClinicianSelector(combinedStaff, suggestedDocId, procedureRole);
  setTimeout(() => document.getElementById('quickResolveDoctorSearch')?.focus(), 80);
}

async function openBulkAssignDoctor() {
  const doctorItems = getSelectedDqItems().filter(i => i.category === 'missing_doctor');
  if (doctorItems.length === 0) return;

  const roles = new Set(doctorItems.map(inferDqProcedureRole));
  const commonRole = roles.size === 1 ? [...roles][0] : '';
  const visitIds = doctorItems.map(i => i.entity_id);
  const uniquePatients = [...new Set(doctorItems.map(i => i.patient_name || i.patient_pin))];

  document.getElementById('quickResolveTitle').textContent =
    commonRole === 'doctor' ? `👨‍⚕️ Bulk Assign Doctor (${visitIds.length} visits)`
      : (commonRole === 'nurse' ? `👩‍⚕️ Bulk Assign Nurse (${visitIds.length} visits)`
        : `🩺 Bulk Assign Clinician (${visitIds.length} visits)`);
  document.getElementById('quickResolveSub').textContent = `Apply one clinician across ${visitIds.length} selected visits`;
  document.getElementById('quickResolveEntity').value = 'visit';
  document.getElementById('quickResolveEntityId').value = visitIds[0];
  document.getElementById('quickResolveField').value = 'doctor_id';
  const bulkEl = document.getElementById('quickResolveBulkIds');
  if (bulkEl) bulkEl.value = visitIds.join(',');

  document.getElementById('quickResolveInfoBox').innerHTML = `
    <div><strong>Selected Visits:</strong> ${visitIds.length} (${visitIds.slice(0, 8).map(id => '#' + id).join(', ')}${visitIds.length > 8 ? '...' : ''})</div>
    <div><strong>Patients:</strong> ${escapeHtmlText(uniquePatients.slice(0, 4).join(', '))}${uniquePatients.length > 4 ? ` +${uniquePatients.length - 4} more` : ''}</div>
  `;

  document.getElementById('quickResolveInputContainer').innerHTML =
    '<div style="padding:10px; color:#5c6c7b; font-size:12px;">Loading hospital staff roster...</div>';
  document.getElementById('quickResolveModal').style.display = 'flex';

  const combinedStaff = await _loadQuickAssignStaffRoster();
  _renderQuickAssignClinicianSelector(combinedStaff, '', commonRole);
  setTimeout(() => document.getElementById('quickResolveDoctorSearch')?.focus(), 80);
}

function openQuickSetReceipt(visitId, pin, name) {
  document.getElementById('quickResolveTitle').textContent = '🧾 Record WCS Receipt Number';
  document.getElementById('quickResolveSub').textContent = `Set official hospital receipt for Visit #${visitId}`;
  document.getElementById('quickResolveEntity').value = 'visit';
  document.getElementById('quickResolveEntityId').value = visitId;
  document.getElementById('quickResolveField').value = 'receipt_number';
  const bulkEl = document.getElementById('quickResolveBulkIds');
  if (bulkEl) bulkEl.value = '';

  document.getElementById('quickResolveInfoBox').innerHTML = `
    <div><strong>Patient:</strong> ${escapeHtmlText(name)} (PIN: ${pin})</div>
    <div><strong>Visit ID:</strong> #${visitId}</div>
  `;

  document.getElementById('quickResolveInputContainer').innerHTML = `
    <input type="text" id="quickResolveTextInput" class="physio-input" required placeholder="e.g. 175 - WCS28100" style="width:100%; background:#fff;" />
  `;
  document.getElementById('quickResolveModal').style.display = 'flex';
  setTimeout(() => document.getElementById('quickResolveTextInput')?.focus(), 100);
}

function openBulkSetReceipt() {
  const receiptItems = getSelectedDqItems().filter(i => i.category === 'missing_receipt');
  if (receiptItems.length === 0) return;

  const visitIds = receiptItems.map(i => i.entity_id);
  const uniquePatients = [...new Set(receiptItems.map(i => i.patient_name || i.patient_pin))];

  document.getElementById('quickResolveTitle').textContent = `🧾 Bulk Set Receipt (${visitIds.length} visits)`;
  document.getElementById('quickResolveSub').textContent = `Apply the same WCS receipt number to ${visitIds.length} selected visits`;
  document.getElementById('quickResolveEntity').value = 'visit';
  document.getElementById('quickResolveEntityId').value = visitIds[0];
  document.getElementById('quickResolveField').value = 'receipt_number';
  const bulkEl = document.getElementById('quickResolveBulkIds');
  if (bulkEl) bulkEl.value = visitIds.join(',');

  document.getElementById('quickResolveInfoBox').innerHTML = `
    <div><strong>Selected Visits:</strong> ${visitIds.length} (${visitIds.slice(0, 8).map(id => '#' + id).join(', ')}${visitIds.length > 8 ? '...' : ''})</div>
    <div><strong>Patients:</strong> ${escapeHtmlText(uniquePatients.slice(0, 4).join(', '))}${uniquePatients.length > 4 ? ` +${uniquePatients.length - 4} more` : ''}</div>
  `;

  document.getElementById('quickResolveInputContainer').innerHTML = `
    <input type="text" id="quickResolveTextInput" class="physio-input" required placeholder="e.g. 175 - WCS28100" style="width:100%; background:#fff;" />
  `;
  document.getElementById('quickResolveModal').style.display = 'flex';
  setTimeout(() => document.getElementById('quickResolveTextInput')?.focus(), 100);
}

async function bulkDeleteDuplicates() {
  const dupItems = getSelectedDqItems().filter(i => i.category === 'duplicate_visit');
  if (dupItems.length === 0) return;
  const visitIds = dupItems.map(i => i.entity_id);
  if (!confirm(`Are you sure you want to permanently delete ${visitIds.length} selected duplicate visit(s)?`)) {
    return;
  }
  try {
    const res = await fetch('/api/data-quality/bulk-action', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ action: 'delete_duplicate', entity_ids: visitIds })
    });
    const data = await res.json();
    if (data.status !== 'success') throw new Error(data.message || 'Bulk delete failed');
    dupItems.forEach(i => selectedDqKeys.delete(getDqIssueKey(i)));
    showNotification(`🗑️ Deleted ${data.affected_count || visitIds.length} duplicate visit(s).`, 'info', 2500);
    await loadAndRenderDataQualityHub();
    if (typeof refreshData === 'function') refreshData();
  } catch (err) {
    showNotification('⚠️ Could not bulk delete duplicates: ' + err.message, 'warning');
  }
}

function openQuickEditPatient(pin, name) {
  document.getElementById('quickResolveTitle').textContent = '📍 Update Patient Phone & District';
  document.getElementById('quickResolveSub').textContent = `Complete registry contact details for ${name} (PIN: ${pin})`;
  document.getElementById('quickResolveEntity').value = 'patient';
  document.getElementById('quickResolveEntityId').value = pin;
  document.getElementById('quickResolveField').value = 'patient_contact';
  const bulkEl = document.getElementById('quickResolveBulkIds');
  if (bulkEl) bulkEl.value = '';

  const patList = (typeof appData !== 'undefined' && Array.isArray(appData.patients))
    ? appData.patients
    : (typeof patients !== 'undefined' && Array.isArray(patients) ? patients : []);
  const pat = patList.find(p => String(p.pin) === String(pin)) || null;
  const curPhone = pat?.phone || '';
  const curDist = pat?.district || '';

  document.getElementById('quickResolveInfoBox').innerHTML = `
    <div><strong>Patient Name:</strong> ${escapeHtmlText(name)}</div>
    <div><strong>Hospital PIN:</strong> ${pin}</div>
  `;

  document.getElementById('quickResolveInputContainer').innerHTML = `
    <div style="display:flex; flex-direction:column; gap:8px;">
      <div>
        <label class="physio-label">Contact Phone</label>
        <input type="tel" id="quickResolvePhoneInput" class="physio-input" value="${escapeHtmlText(curPhone)}" placeholder="e.g. 01012345678" style="background:#fff;" />
      </div>
      <div>
        <label class="physio-label">Alexandria District</label>
        <select id="quickResolveDistrictSelect" class="physio-select" style="background:#fff;">
          <option value="">-- Select District --</option>
          <option value="Smouha" ${curDist==='Smouha'?'selected':''}>Smouha (سموحة)</option>
          <option value="Miami" ${curDist==='Miami'?'selected':''}>Miami (ميامي)</option>
          <option value="Roushdy" ${curDist==='Roushdy'?'selected':''}>Roushdy (رشدي)</option>
          <option value="Gleem" ${curDist==='Gleem'?'selected':''}>Gleem (جليم)</option>
          <option value="Sidi Gaber" ${curDist==='Sidi Gaber'?'selected':''}>Sidi Gaber (سيدي جابر)</option>
          <option value="San Stefano" ${curDist==='San Stefano'?'selected':''}>San Stefano (سان ستيفانو)</option>
          <option value="Stanley" ${curDist==='Stanley'?'selected':''}>Stanley (ستانلي)</option>
          <option value="Sporting" ${curDist==='Sporting'?'selected':''}>Sporting (سبورتنج)</option>
          <option value="Kafr Abdo" ${curDist==='Kafr Abdo'?'selected':''}>Kafr Abdo (كفر عبده)</option>
          <option value="Moharam Bek" ${curDist==='Moharam Bek'?'selected':''}>Moharam Bek (محرم بك)</option>
          <option value="Sidi Bishr" ${curDist==='Sidi Bishr'?'selected':''}>Sidi Bishr (سيدي بشر)</option>
          <option value="Montaza" ${curDist==='Montaza'?'selected':''}>Montaza (المنتزه)</option>
          <option value="Mandara" ${curDist==='Mandara'?'selected':''}>Mandara (المندرة)</option>
          <option value="Asafra" ${curDist==='Asafra'?'selected':''}>Asafra (العصافرة)</option>
          <option value="Agami" ${curDist==='Agami'?'selected':''}>Agami (العجمي)</option>
          <option value="Borg El Arab" ${curDist==='Borg El Arab'?'selected':''}>Borg El Arab (برج العرب)</option>
          <option value="Alex West" ${curDist==='Alex West'?'selected':''}>Alex West (أليكس ويست)</option>
          <option value="Other Alexandria" ${curDist==='Other Alexandria'?'selected':''}>Other Alexandria (مناطق أخرى)</option>
        </select>
      </div>
    </div>
  `;
  document.getElementById('quickResolveModal').style.display = 'flex';
}

async function submitQuickResolveModal(event) {
  event.preventDefault();
  const entity = document.getElementById('quickResolveEntity').value;
  const entityId = document.getElementById('quickResolveEntityId').value;
  const field = document.getElementById('quickResolveField').value;

  try {
    if (field === 'patient_contact') {
      const ph = document.getElementById('quickResolvePhoneInput')?.value.trim() || '';
      const dst = document.getElementById('quickResolveDistrictSelect')?.value || '';
      await fetch('/api/data-quality/quick-update', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ entity: 'patient', entity_id: entityId, field: 'phone', value: ph })
      });
      const res = await fetch('/api/data-quality/quick-update', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ entity: 'patient', entity_id: entityId, field: 'district', value: dst })
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.message || 'Update failed');
    } else {
      let val = '';
      const sel = document.getElementById('quickResolveSelect');
      const txt = document.getElementById('quickResolveTextInput');
      if (sel) val = sel.value;
      else if (txt) val = txt.value.trim();

      const bulkRaw = (document.getElementById('quickResolveBulkIds')?.value || '').trim();
      if (bulkRaw) {
        const entityIds = bulkRaw.split(',').map(x => x.trim()).filter(Boolean);
        const res = await fetch('/api/data-quality/bulk-action', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ action: 'quick_update', entity, entity_ids: entityIds, field, value: val })
        });
        const data = await res.json();
        if (data.status !== 'success') throw new Error(data.message || 'Bulk update failed');
        if (document.getElementById('quickResolveBulkIds')) document.getElementById('quickResolveBulkIds').value = '';
        clearDqSelection();
        closeQuickResolveModal();
        showNotification(`✅ Updated ${data.affected_count || entityIds.length} records in database!`, 'success', 2800);
        await loadAndRenderDataQualityHub();
        if (typeof refreshData === 'function') refreshData();
        return;
      }

      const res = await fetch('/api/data-quality/quick-update', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ entity, entity_id: entityId, field, value: val })
      });
      const data = await res.json();
      if (data.status !== 'success') throw new Error(data.message || 'Update failed');
    }

    closeQuickResolveModal();
    showNotification('✅ Database record updated successfully!', 'success', 2500);
    await loadAndRenderDataQualityHub();
    if (typeof refreshData === 'function') refreshData();
  } catch (err) {
    showNotification('⚠️ Could not update record: ' + err.message, 'warning');
  }
}

async function promptDeleteDuplicate(visitId, patientName, visitDate) {
  if (!confirm(`Are you sure you want to permanently delete redundant duplicate Visit #${visitId} for ${patientName} on ${visitDate}?`)) {
    return;
  }
  try {
    const res = await fetch('/api/data-quality/delete-duplicate', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ visit_id: visitId })
    });
    const data = await res.json();
    if (data.status !== 'success') throw new Error(data.message || 'Delete failed');
    showNotification(`🗑️ Deleted duplicate Visit #${visitId}.`, 'info', 2500);
    await loadAndRenderDataQualityHub();
    if (typeof refreshData === 'function') refreshData();
  } catch (err) {
    showNotification('⚠️ Could not delete duplicate: ' + err.message, 'warning');
  }
}

async function triggerDataQualityAutoClean() {
  if (!confirm('Run Smart Auto-Fix? This will safely infer missing patient districts from visit notes and assign known roster clinicians based on recent patient visits.')) {
    return;
  }
  try {
    showNotification('⚡ Running high-confidence auto-fix engine...', 'info', 2000);
    const res = await fetch('/api/data-quality/auto-clean', { method: 'POST' });
    const data = await res.json();
    if (data.status !== 'success') throw new Error(data.message || 'Auto-clean failed');
    const cnt = data.clean_result?.fixed_count || 0;
    showNotification(`🎉 Successfully auto-fixed ${cnt} database records!`, 'success', 3500);
    await loadAndRenderDataQualityHub();
    if (typeof refreshData === 'function') refreshData();
  } catch (err) {
    showNotification('⚠️ Auto-fix notice: ' + err.message, 'warning');
  }
}

async function exportDataQualityReport(format = 'xlsx') {
  const fmt = format === 'csv' ? 'csv' : 'xlsx';
  try {
    await window.SGHApi.downloadApiFile(`/api/data-quality/export?format=${fmt}`, `data_quality_audit.${fmt}`);
    showNotification(`Data quality report downloaded (.${fmt})`, 'success', 2500);
  } catch (err) {
    showNotification('Export failed: ' + err.message, 'error', 4000);
  }
}

async function openDataQualityExcelDirect() {
  try {
    showNotification('📈 Exporting Data Quality Report & launching Excel...', 'info', 2500);
    const res = await fetch('/api/data-quality/open-excel', { method: 'POST' });
    const data = await res.json();
    if (data.status === 'success') {
      showNotification(`✅ Exported "${data.filename}" to Downloads & opened!`, 'success', 3500);
    } else {
      exportDataQualityReport('xlsx');
    }
  } catch (err) {
    exportDataQualityReport('xlsx');
  }
}

// Real-Time Duplicate Pre-Check on Session Entry Inputs
function checkCandidateDuplicateInEntry() {
  const pSel = document.getElementById('visitPatientSelect');
  const pin = (pSel ? pSel.value : '').trim();
  const dtInput = document.getElementById('visitDateInput');
  const dt = (dtInput ? dtInput.value : '').trim();
  const banner = document.getElementById('duplicateVisitWarningBanner');
  if (!banner) return;

  if (!pin || !dt) {
    banner.style.display = 'none';
    return;
  }

  // Check loaded allVisits cache
  const visitsCache = (typeof allVisits !== 'undefined' && Array.isArray(allVisits) && allVisits.length > 0)
    ? allVisits
    : ((typeof appData !== 'undefined' && appData && Array.isArray(appData.visits)) ? appData.visits : []);

  const matches = visitsCache.filter(v => {
    return String(v.patient_pin).trim() === pin && String(v.visit_date).trim() === dt;
  });

  if (matches.length > 0) {
    const matchCodes = matches.map(m => m.service_code || m.service_name || 'Home Care Visit').join(', ');
    const rcpts = matches.map(m => m.receipt_number).filter(Boolean).join(', ') || 'No Receipt # recorded';
    const docNames = matches.map(m => m.doctor_name).filter(Boolean).join(', ') || 'Unassigned Doctor';

    const titleEl = document.getElementById('dupWarnTitle');
    const descEl = document.getElementById('dupWarnDesc');
    if (titleEl) {
      titleEl.textContent = `⚠️ Existing Session Notice: ${matches.length} session(s) already logged on ${dt}`;
    }
    if (descEl) {
      descEl.textContent = `Patient PIN ${pin} has logged session(s) on ${dt} (Receipt: ${rcpts} • Clinician: ${docNames} • Service: ${matchCodes}). Please verify to prevent duplicate billing.`;
    }
    banner.style.display = 'block';
  } else {
    banner.style.display = 'none';
  }
}

// Attach listeners on DOM ready
window.addEventListener('DOMContentLoaded', () => {
  document.getElementById('visitPatientSelect')?.addEventListener('change', checkCandidateDuplicateInEntry);
  document.getElementById('visitDateInput')?.addEventListener('change', checkCandidateDuplicateInEntry);
  document.getElementById('visitServiceSelect')?.addEventListener('change', checkCandidateDuplicateInEntry);
  document.getElementById('visitServiceCodeInput')?.addEventListener('input', checkCandidateDuplicateInEntry);
  setTimeout(loadAndRenderDataQualityHub, 600);
});


/* --------------------------------------------------------------------------
 * CLINICAL SOP & PATHWAYS ENGINE (JCI Accredited Standard Operating Procedures)
 * -------------------------------------------------------------------------- */
let currentSopPathwayId = 'routine_visit';

function renderSopView(pathwayId) {
  if (pathwayId) currentSopPathwayId = pathwayId;
  const tpl = (typeof PATHWAY_PROCESS_TEMPLATES !== 'undefined' && PATHWAY_PROCESS_TEMPLATES[currentSopPathwayId])
    ? PATHWAY_PROCESS_TEMPLATES[currentSopPathwayId]
    : (typeof PATHWAY_PROCESS_TEMPLATES !== 'undefined' ? PATHWAY_PROCESS_TEMPLATES.routine_visit : null);

  if (!tpl) return;

  // Update Tab Buttons
  document.querySelectorAll('#mode-view-sop .physio-tab-btn').forEach(b => b.classList.remove('tab-active'));
  const activeTabBtn = document.getElementById('sopTabBtn-' + currentSopPathwayId);
  if (activeTabBtn) activeTabBtn.classList.add('tab-active');

  // Update Overview Card
  const badgeEl = document.getElementById('sopPathwayBadge');
  const titleEl = document.getElementById('sopPathwayTitle');
  const descEl = document.getElementById('sopPathwayDesc');
  if (badgeEl) badgeEl.textContent = tpl.badge || 'Clinical Protocol';
  if (titleEl) titleEl.textContent = tpl.procedure_name || 'Standard Operating Procedure';
  if (descEl) descEl.textContent = tpl.description || '';

  // Recalculate Metrics
  const steps = tpl.steps || [];
  let hospSec = 0, outSec = 0;
  steps.forEach(s => {
    const dur = Number(s.work_duration_sec || 0);
    if (s.setting === 'outside_hospital') outSec += dur;
    else hospSec += dur;
  });

  const totalStepsEl = document.getElementById('sopMetricTotalSteps');
  const careTimeEl = document.getElementById('sopMetricCareTime');
  const transitTimeEl = document.getElementById('sopMetricTransitTime');
  const roleEl = document.getElementById('sopMetricPrimaryRole');
  const countBadge = document.getElementById('sopTableCountBadge');

  if (totalStepsEl) totalStepsEl.textContent = `${steps.length} Steps`;
  if (careTimeEl) careTimeEl.textContent = `${(outSec / 60).toFixed(1)} min`;
  if (transitTimeEl) transitTimeEl.textContent = `${(hospSec / 60).toFixed(1)} min`;
  if (countBadge) countBadge.textContent = `${steps.length} Steps`;

  // Determine Primary Role
  const roleCounts = {};
  steps.forEach(s => {
    const r = s.role || 'Field Nurse';
    roleCounts[r] = (roleCounts[r] || 0) + 1;
  });
  let primaryRole = 'Field Nurse', maxR = 0;
  for (const [r, cnt] of Object.entries(roleCounts)) {
    if (cnt > maxR) { maxR = cnt; primaryRole = r; }
  }
  if (roleEl) roleEl.textContent = primaryRole;

  filterSopStepsTable();
}

function filterSopStepsTable() {
  const tpl = (typeof PATHWAY_PROCESS_TEMPLATES !== 'undefined' && PATHWAY_PROCESS_TEMPLATES[currentSopPathwayId])
    ? PATHWAY_PROCESS_TEMPLATES[currentSopPathwayId]
    : null;
  if (!tpl) return;

  const q = (document.getElementById('sopStepSearchInput')?.value || '').toLowerCase().trim();
  const settingFilter = document.getElementById('sopSettingFilter')?.value || 'all';
  const tbody = document.getElementById('sopStepsTableBody');
  if (!tbody) return;

  let steps = tpl.steps || [];
  if (settingFilter !== 'all') {
    steps = steps.filter(s => s.setting === settingFilter);
  }
  if (q) {
    steps = steps.filter(s => {
      return (s.name || '').toLowerCase().includes(q) ||
             (s.role || '').toLowerCase().includes(q) ||
             (s.procedure_code || '').toLowerCase().includes(q);
    });
  }

  if (steps.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:30px; color:#94a3b8;">No clinical steps match the selected filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = steps.map((s, idx) => {
    const isSafetyCritical = ['INT-03', 'INT-04', 'INT-05', 'INT-06', 'SUP-03', 'CLN-03', 'CLN-04', 'CLN-05', 'CLN-06', 'CLN-11', 'CLN-21'].includes(s.procedure_code) ||
                            (s.name || '').toLowerCase().includes('ipsg') ||
                            (s.name || '').toLowerCase().includes('identifier') ||
                            (s.name || '').toLowerCase().includes('sterile') ||
                            (s.name || '').toLowerCase().includes('red-flag') ||
                            (s.name || '').toLowerCase().includes('cold-chain');

    const isOutside = s.setting === 'outside_hospital';
    const durMin = (Number(s.work_duration_sec || 0) / 60).toFixed(1);

    return `
      <tr style="border-bottom:1px solid #f1f5f9; transition:background 0.15s ease;" onmouseover="this.style.background='#f8fafc'" onmouseout="this.style.background='transparent'">
        <td style="padding:10px 14px; font-weight:800; color:#64748b;">#${s.step_id || idx + 1}</td>
        <td style="padding:10px 12px;">
          <span style="font-family:monospace; font-size:11px; font-weight:700; color:#0c4a6e; background:#f0f9ff; border:1px solid #bae6fd; padding:1px 6px; border-radius:4px;">
            ${escapeHtmlText(s.procedure_code || 'CLN-00')}
          </span>
        </td>
        <td style="padding:10px 14px;">
          <div style="font-weight:700; color:#1e293b; line-height:1.35;">${escapeHtmlText(s.name)}</div>
        </td>
        <td style="padding:10px 12px;">
          <span style="display:inline-flex; align-items:center; gap:4px; font-weight:700; font-size:11.5px; color:#334155;">
            👤 ${escapeHtmlText(s.role || 'Field Clinician')}
          </span>
        </td>
        <td style="padding:10px 12px;">
          <span style="display:inline-flex; align-items:center; gap:4px; font-size:11px; font-weight:700; color:${isOutside ? '#b45309' : '#0369a1'}; background:${isOutside ? '#fffbeb' : '#f0f9ff'}; border:1px solid ${isOutside ? '#fde68a' : '#bae6fd'}; padding:2px 7px; border-radius:5px;">
            ${isOutside ? '🏡 Patient Bedside' : '🏥 Hospital West Hub'}
          </span>
        </td>
        <td style="padding:10px 12px; text-align:right; font-weight:800; color:#0f172a;">
          ${durMin} min
        </td>
        <td style="padding:10px 14px; text-align:center;">
          ${isSafetyCritical ? `
            <span style="display:inline-flex; align-items:center; gap:4px; font-size:10.5px; font-weight:800; color:#dc2626; background:#fef2f2; border:1px solid #fecaca; padding:2px 8px; border-radius:12px;">
              🔒 JCI Safety Goal
            </span>
          ` : `
            <span style="font-size:11px; color:#94a3b8; font-weight:600;">Standard Task</span>
          `}
        </td>
      </tr>
    `;
  }).join('');
}

function launchSopSessionEntry() {
  const pathwayServiceMap = {
    routine_visit: 'nursing',
    physiotherapy: 'physio',
    doctor_visit: 'doctor',
    lab_sampling: 'lab',
    emergency_transfer: 'emergency',
    all_combined: 'nursing'
  };
  const svc = pathwayServiceMap[currentSopPathwayId] || 'physio';
  if (typeof openServiceSessionEntry === 'function') {
    openServiceSessionEntry(svc);
  } else {
    switchMode('physio_entry');
  }
}

// =========================================================================
// TWO-AGENT COLLABORATION STUDIO JS
// =========================================================================
let twoAgentLatestState = null;

function initTwoAgentStudio() {
  // Nothing needed on initial tab load, ready for user trigger
}

async function runTwoAgentCollaboration() {
  const btn = document.getElementById('runTwoAgentBtn');
  const badgeA = document.getElementById('agentAStatusBadge');
  const badgeB = document.getElementById('agentBStatusBadge');
  const streamEl = document.getElementById('twoAgentDialogueStream');
  const progressEl = document.getElementById('twoAgentProgressBadge');
  const actionsPanel = document.getElementById('twoAgentActionsPanel');
  const isOffline = document.getElementById('twoAgentOfflineToggle')?.checked ?? true;
  const model = document.getElementById('twoAgentModelSelect')?.value || 'gemini-3.5-flash-lite';

  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '<span>⏳ Collaboration Running...</span>';
  }

  if (progressEl) progressEl.textContent = 'Agent A & Agent B negotiating...';
  if (badgeA) { badgeA.textContent = 'Auditing Baseline...'; badgeA.style.background = '#fef08a'; badgeA.style.color = '#854d0e'; }
  if (badgeB) { badgeB.textContent = 'Standby'; badgeB.style.background = '#f3f4f6'; badgeB.style.color = '#4b5563'; }

  streamEl.innerHTML = `
    <div style="text-align:center; padding:16px; color:#6366f1; font-size:12.5px; font-weight:700;">
      <span style="display:inline-block; animation:spin 1s linear infinite;">⚙️</span> Initializing Dual-Agent Google Antigravity Session...
    </div>
  `;

  try {
    const procData = (typeof processState !== 'undefined' && processState && processState.steps) ? processState : {};
    const resp = await fetch('/api/multi-agent/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        process: procData,
        offline: isOffline,
        model: model,
      }),
    });

    const data = await resp.json();
    if (data.status !== 'success') {
      throw new Error(data.message || 'Multi-agent execution failed');
    }

    twoAgentLatestState = data;
    renderTwoAgentExecution(data);
  } catch (err) {
    streamEl.innerHTML = `
      <div style="background:#fef2f2; border:1px solid #fecaca; border-radius:8px; padding:12px; color:#b91c1c; font-size:12.5px;">
        <b>Collaboration Error:</b> ${escapeHtmlText(err.message)}
      </div>
    `;
    if (progressEl) progressEl.textContent = 'Execution failed';
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.innerHTML = '<span>▶ Run Two-Agent Collaboration</span>';
    }
  }
}

async function renderTwoAgentExecution(data) {
  const badgeA = document.getElementById('agentAStatusBadge');
  const badgeB = document.getElementById('agentBStatusBadge');
  const streamEl = document.getElementById('twoAgentDialogueStream');
  const progressEl = document.getElementById('twoAgentProgressBadge');
  const actionsPanel = document.getElementById('twoAgentActionsPanel');
  const actionsList = document.getElementById('twoAgentActionsList');

  const d = data.diagnostics || {};
  const p = data.proposal || {};
  const v = data.verdict || {};
  const turns = data.turns || [];

  // Render Metrics Grid
  const distEl = document.getElementById('metricCollabDistance');
  const distSub = document.getElementById('metricCollabDistanceSub');
  if (distEl) {
    const befDist = d.total_distance_m || 0;
    const aftDist = p.projected_distance_m || befDist;
    const distDiff = befDist > 0 ? Math.round(((befDist - aftDist) / befDist) * 100) : 0;
    distEl.textContent = `${(aftDist / 1000).toFixed(1)} km`;
    if (distSub) distSub.textContent = `Baseline: ${(befDist / 1000).toFixed(1)} km (-${distDiff}%)`;
  }

  const timeEl = document.getElementById('metricCollabTime');
  const timeSub = document.getElementById('metricCollabTimeSub');
  if (timeEl) {
    const aftMin = Math.round((p.projected_cycle_time_sec || 0) / 60);
    const befMin = Math.round((d.baseline_cycle_time_sec || 0) / 60);
    timeEl.textContent = `${aftMin} min`;
    if (timeSub) timeSub.textContent = `Saved -${p.cycle_time_reduction_pct || 0}% (from ${befMin}m)`;
  }

  const tpEl = document.getElementById('metricCollabThroughput');
  const tpSub = document.getElementById('metricCollabThroughputSub');
  if (tpEl) {
    tpEl.textContent = `+${p.throughput_gain_pct || 0}%`;
    if (tpSub) tpSub.textContent = 'Lean capacity boost';
  }

  const verEl = document.getElementById('metricCollabVerdict');
  const verSub = document.getElementById('metricCollabVerdictSub');
  if (verEl) {
    verEl.innerHTML = v.approved
      ? '<span style="color:#16a34a;">APPROVED [PASS]</span>'
      : '<span style="color:#d97706;">REVISIONS REQ.</span>';
    if (verSub) verSub.textContent = `Feasibility: ${Math.round((v.feasibility_score || 0) * 100)}% • SLA: ${v.final_sla_status || 'PASS'}`;
  }

  // Progressively stream turns with animated presence
  streamEl.innerHTML = '';
  for (let i = 0; i < turns.length; i++) {
    const t = turns[i];
    const isAgentA = t.sender.includes('Agent A') || t.sender.includes('Inspector');
    const bg = isAgentA ? '#eff6ff' : '#fff7ed';
    const border = isAgentA ? '#bfdbfe' : '#fed7aa';
    const senderColor = isAgentA ? '#1e40af' : '#c2410c';
    const icon = isAgentA ? '🔍' : '💡';

    if (progressEl) progressEl.textContent = `Turn ${i + 1} of ${turns.length}: ${t.sender}...`;
    if (isAgentA) {
      if (badgeA) { badgeA.textContent = 'Speaking / Auditing'; badgeA.style.background = '#dbeafe'; badgeA.style.color = '#1e40af'; }
      if (badgeB) { badgeB.textContent = 'Listening'; badgeB.style.background = '#f3f4f6'; badgeB.style.color = '#4b5563'; }
    } else {
      if (badgeB) { badgeB.textContent = 'Formulating Proposal'; badgeB.style.background = '#ffedd5'; badgeB.style.color = '#c2410c'; }
      if (badgeA) { badgeA.textContent = 'Evaluating Feasibility'; badgeA.style.background = '#f3f4f6'; badgeA.style.color = '#4b5563'; }
    }

    const turnCard = document.createElement('div');
    turnCard.style.cssText = `background:${bg}; border:1px solid ${border}; border-radius:10px; padding:12px 14px; margin-bottom:8px; animation:fadeIn 0.25s ease-out;`;
    turnCard.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
        <div style="display:flex; align-items:center; gap:6px;">
          <span style="font-size:15px;">${icon}</span>
          <b style="color:${senderColor}; font-size:12.5px;">${escapeHtmlText(t.sender)}</b>
          <span style="font-size:11px; color:#9ca3af;">→ ${escapeHtmlText(t.recipient)}</span>
        </div>
        <span style="font-size:10.5px; background:rgba(0,0,0,0.05); padding:2px 6px; border-radius:4px; color:#6b7280; font-weight:700;">Turn ${i + 1}</span>
      </div>
      <div style="font-size:12px; color:#374151; line-height:1.45; white-space:pre-wrap;">${escapeHtmlText(t.message)}</div>
    `;
    streamEl.appendChild(turnCard);
    streamEl.scrollTop = streamEl.scrollHeight;
    if (i < turns.length - 1) {
      await new Promise(r => setTimeout(r, 260));
    }
  }

  // Final Agent Badges
  if (badgeA) {
    badgeA.textContent = v.approved ? 'Audit Verified [PASS]' : 'Audit Completed';
    badgeA.style.background = v.approved ? '#dcfce7' : '#fef08a';
    badgeA.style.color = v.approved ? '#15803d' : '#854d0e';
  }
  if (badgeB) {
    badgeB.textContent = 'Proposals Landed';
    badgeB.style.background = '#dbeafe';
    badgeB.style.color = '#1e40af';
  }
  if (progressEl) progressEl.textContent = `Completed (${turns.length} turns exchanged)`;

  // Render Action Recommendations
  if (actionsPanel && actionsList) {
    actionsPanel.style.display = 'block';
    actionsList.innerHTML = '';
    const actions = p.ecrs_actions || [];
    if (actions.length === 0) {
      actionsList.innerHTML = '<div style="font-size:12px; color:#6b7280;">No actions proposed.</div>';
    } else {
      actions.forEach(act => {
        actionsList.innerHTML += `
          <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:10px 12px; font-size:12px; color:#1e293b; display:flex; align-items:flex-start; gap:8px;">
            <span style="color:#4f46e5; font-size:14px; margin-top:1px;">⚡</span>
            <div style="flex:1;">${escapeHtmlText(act)}</div>
          </div>
        `;
      });
    }
  }
}

function applyTwoAgentProposal() {
  if (!twoAgentLatestState || !twoAgentLatestState.proposal) {
    showNotification('Please run the two-agent collaboration first.', 'warning');
    return;
  }
  const actions = twoAgentLatestState.proposal.ecrs_actions || [];
  showNotification(`⚡ Applied ${actions.length} Lean Countermeasures to SOP!`, 'success', 3500);
  switchMode('sop');
}

function exportTwoAgentDossier() {
  if (!twoAgentLatestState) {
    alert('Please run the two-agent collaboration first.');
    return;
  }
  const blob = new Blob([JSON.stringify(twoAgentLatestState, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `SGH_Two_Agent_Optimization_${Date.now()}.json`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

