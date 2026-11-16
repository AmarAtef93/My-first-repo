/**
 * Home Care Portal — Request Workflow & Universal Detail Drawer Module
 * Saudi German Hospital Alexandria
 * Implements:
 * 1. Requests Received (Landing Screen) with Pre-List Service Checklist & Live Tariff Calculator
 * 2. Ongoing Arrangement with 322 Legacy Visit Backfills & Mandatory Staff/Date Completion
 * 3. Non-blocking Duplicate Receipt Mark Policy
 * 4. Categorized Not-Done Reasons & Not-Done Sheet with Reopen Action
 * 5. Universal Click-to-Detail Slide-Over Drawer for Patient, Staff, Service, Receipt, Request, Visit
 * 6. Expanded Dashboard Analytics: Funnel, Conversion %, Not-Done Pareto, Backlog Aging, Revenue
 */

(function (window, document) {
  'use strict';

  // Global State
  const state = {
    requests: [],
    notDoneReasons: [],
    prelist: { starred: [], all_services: [], bundles: [] },
    selectedServices: new Map(), // code -> { code, name, unit_price, qty }
    selectedServiceType: 'physio',
    discountPct: 0,
    discountReason: '',
    staffMaster: [],
    patientsList: [],
    activeFilter: {
      status: '',
      service_type: '',
      is_legacy: null,
      search: '',
      missing_data: ''
    },
    drawerEntity: null,
    selectedArrangementIds: new Set(),
    pagination: { page: 1, pageSize: 25 },
    cmdPaletteOpen: false,
    cmdPaletteResults: [],
    quickPreset: 'all',
    serviceSheetsFilter: {
      service_type: 'all',
      search: '',
      sort: 'latest'
    },
    serviceSheetsPagination: {
      page: 1,
      pageSize: 25
    }
  };

  const SERVICE_ICONS = {
    physio: '🏃',
    nursing: '💉',
    doctor: '👨‍⚕️',
    lab: '🧪',
    radiology: '🩻',
    emergency: '🚨'
  };

  const SERVICE_NAMES = {
    physio: 'Physical Therapy',
    nursing: 'Nursing Services',
    doctor: 'Physician Visits',
    lab: 'Lab & Diagnostics',
    radiology: 'Radiology & Imaging',
    emergency: 'Emergency Transfer'
  };

  // Notification helper
  function notify(msg, type = 'info') {
    if (typeof window.showNotification === 'function') {
      window.showNotification(msg, type);
    } else {
      console.log(`[${type.toUpperCase()}] ${msg}`);
    }
  }

  // Formatting helpers
  function formatMoney(num) {
    const val = Number(num) || 0;
    return val.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' EGP';
  }

  function escapeHtml(str) {
    if (str == null) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // Universal Entity Chip Generator
  function makeChip(type, id, label, extraBadge = '') {
    if (!id) return '<span class="text-muted">—</span>';
    const cleanId = String(id).trim();
    const rawLabel = (type === 'patient' && typeof window.getDisplayPatientName === 'function')
      ? window.getDisplayPatientName(label || cleanId, '', cleanId)
      : (label || cleanId);
    const cleanLabel = escapeHtml(rawLabel);
    let icon = '🏷️';
    let cls = 'chip-default';

    if (type === 'patient') { icon = '👤'; cls = 'chip-patient'; }
    else if (type === 'staff') { icon = '👨‍⚕️'; cls = 'chip-staff'; }
    else if (type === 'service') { icon = '🩺'; cls = 'chip-service'; }
    else if (type === 'receipt') { icon = '🧾'; cls = 'chip-receipt'; }
    else if (type === 'request') { icon = '📥'; cls = 'chip-request'; }
    else if (type === 'visit') { icon = '🗓️'; cls = 'chip-visit'; }

    return `<button type="button" class="entity-chip ${cls}" onclick="window.openUniversalDetailDrawer('${type}', '${escapeHtml(cleanId)}')" title="Click to inspect all related data for ${type} #${cleanId}">
      <span class="chip-icon">${icon}</span>
      <span class="chip-label">${cleanLabel}</span>
      ${extraBadge}
    </button>`;
  }

  window.makeEntityChip = makeChip;

  /* ==========================================================================
   * 1. INITIALIZATION & DATA LOADING
   * ========================================================================== */

  async function initRequestWorkflow() {
    try {
      await Promise.all([
        loadNotDoneReasons(),
        loadPrelist('physio'),
        loadStaffAndPatients(),
        loadRequests()
      ]);
    } catch (err) {
      console.error('Error initializing request workflow:', err);
    }
  }

  async function loadNotDoneReasons() {
    try {
      const res = await fetch('/api/requests/not-done-reasons');
      const data = await res.json();
      if (data.status === 'success') {
        state.notDoneReasons = data.reasons || [];
      }
    } catch (e) {
      console.error('Failed to load not-done reasons:', e);
    }
  }

  async function loadPrelist(serviceType = 'physio') {
    state.selectedServiceType = serviceType;
    try {
      const res = await fetch(`/api/requests/prelist?service_type=${encodeURIComponent(serviceType)}`);
      const data = await res.json();
      if (data.status === 'success') {
        state.prelist = {
          starred: data.starred || [],
          all_services: data.all_services || [],
          bundles: data.bundles || []
        };
      }
    } catch (e) {
      console.error('Failed to load prelist:', e);
    }
  }

  async function loadStaffAndPatients() {
    try {
      // Reuse existing visits/data endpoint which returns full roster and patients
      const res = await fetch('/api/visits/data');
      const data = await res.json();
      state.staffMaster = data.staff_master || [];
      state.patientsList = data.patients || [];
    } catch (e) {
      console.error('Failed to load staff and patients:', e);
    }
  }

  async function loadRequests(filters = {}) {
    try {
      const params = new URLSearchParams();
      if (filters.status) params.set('status', filters.status);
      if (filters.service_type && filters.service_type !== 'all') params.set('service_type', filters.service_type);
      if (filters.is_legacy !== null && filters.is_legacy !== undefined) params.set('is_legacy', filters.is_legacy);
      if (filters.search) params.set('search', filters.search);
      params.set('limit', '1000');

      const res = await fetch(`/api/requests?${params.toString()}`);
      const data = await res.json();
      if (data.status === 'success') {
        state.requests = data.requests || [];
        updateNavBadges();
      }
    } catch (e) {
      console.error('Failed to load requests:', e);
    }
  }

  function updateNavBadges() {
    try {
      const received = (state.requests || []).filter(r => r.status === 'received').length;
      const arranging = (state.requests || []).filter(r => r.status === 'arranging').length;
      const done = (state.requests || []).filter(r => r.status === 'done').length;
      const notDone = (state.requests || []).filter(r => r.status === 'not_done').length;

      const bReceived = document.getElementById('modeBadge-requests');
      if (bReceived) {
        bReceived.textContent = `${received} New`;
        bReceived.style.display = 'inline-block';
      }

      const bArranging = document.getElementById('modeBadge-arrangement');
      if (bArranging) {
        bArranging.textContent = `${arranging}`;
        bArranging.style.display = 'inline-block';
      }

      const bDone = document.getElementById('modeBadge-physio_home');
      if (bDone) {
        bDone.textContent = `${done} Done`;
        bDone.style.display = 'inline-block';
      }

      const bNotDone = document.getElementById('modeBadge-not_done');
      if (bNotDone) {
        bNotDone.textContent = `${notDone}`;
        bNotDone.style.display = 'inline-block';
      }
    } catch (err) {
      console.warn('Error updating nav badges:', err);
    }
  }

  /* ==========================================================================
   * 2. TAB 1: REQUESTS RECEIVED (NEW LANDING VIEW)
   * ========================================================================== */

  function renderRequestsReceivedView() {
    const container = document.getElementById('mode-view-requests');
    if (!container) return;

    // Filter requests in 'received' status
    const receivedRequests = state.requests.filter(r => r.status === 'received');
    const urgentCount = receivedRequests.filter(r => r.priority === 'urgent').length;
    const todayTotal = receivedRequests.reduce((sum, r) => sum + (Number(r.total_amount) || 0), 0);

    container.innerHTML = `
      <div class="req-layout">
        <!-- Top Metrics Bar -->
        <div class="req-metrics-bar">
          <div class="req-metric-card">
            <div class="req-metric-icon">📥</div>
            <div>
              <div class="req-metric-val">${receivedRequests.length}</div>
              <div class="req-metric-lbl">Pending Intake Requests</div>
            </div>
          </div>
          <div class="req-metric-card" style="border-left-color: #ef4444;">
            <div class="req-metric-icon">🚨</div>
            <div>
              <div class="req-metric-val" style="color:#ef4444;">${urgentCount}</div>
              <div class="req-metric-lbl">Urgent Priority</div>
            </div>
          </div>
          <div class="req-metric-card" style="border-left-color: #28a848;">
            <div class="req-metric-icon">💰</div>
            <div>
              <div class="req-metric-val" style="color:#28a848;">${formatMoney(todayTotal)}</div>
              <div class="req-metric-lbl">Pending Booked Value</div>
            </div>
          </div>
          <div class="req-metric-card" style="border-left-color: #0284c7; cursor:pointer;" onclick="switchMode('arrangement')">
            <div class="req-metric-icon">🗓️</div>
            <div>
              <div class="req-metric-val">${state.requests.filter(r => r.status === 'arranging').length}</div>
              <div class="req-metric-lbl">Ongoing Arrangement →</div>
            </div>
          </div>
        </div>

        <div class="req-grid">
          <!-- Left Column: Request Intake Form -->
          <div class="req-form-card">
            <div class="req-card-header">
              <h3><span style="font-size:20px;">📝</span> Log Incoming Home Care Request</h3>
              <span class="badge-pill pill-primary">Step 1: Intake & Tariff Pre-List</span>
            </div>

            <form id="newRequestForm" onsubmit="window.handleRequestFormSubmit(event)">
              <!-- Row 1: Channel & Priority -->
              <div class="form-row-2">
                <div class="form-group">
                  <label for="reqChannel">Intake Channel <span class="req-star">*</span></label>
                  <select id="reqChannel" class="form-select" required>
                    <option value="Call Center" selected>📞 Call Center</option>
                    <option value="TeleSales">📲 TeleSales Outreach</option>
                    <option value="WhatsApp">💬 WhatsApp Home Care</option>
                    <option value="Walk-in">🏥 Hospital Walk-in / Counter</option>
                    <option value="Doctor Referral">👨‍⚕️ Physician Referral</option>
                    <option value="Other">🌐 Other Referral</option>
                  </select>
                </div>
                <div class="form-group">
                  <label>Clinical Priority</label>
                  <div class="priority-toggle-group">
                    <label class="priority-radio">
                      <input type="radio" name="reqPriority" value="routine" checked>
                      <span class="p-btn p-routine">🟢 Routine</span>
                    </label>
                    <label class="priority-radio">
                      <input type="radio" name="reqPriority" value="urgent">
                      <span class="p-btn p-urgent">🔴 Urgent / VIP</span>
                    </label>
                  </div>
                </div>
              </div>

              <!-- Row 2: Patient PIN Search / Autocomplete -->
              <div class="form-group">
                <label for="reqPatientInput">Patient PIN or Name <span class="req-star">*</span></label>
                <div class="patient-search-wrapper">
                  <input type="text" id="reqPatientInput" class="form-input" placeholder="Type PIN (e.g. 30015285) or patient name..." list="patientsDatalist" onchange="window.handlePatientSelected(this.value)" required>
                  <datalist id="patientsDatalist">
                    ${state.patientsList.map(p => `<option value="${p.pin}">${escapeHtml(p.name)} (${p.district || 'Alexandria'})</option>`).join('')}
                  </datalist>
                  <button type="button" class="btn-secondary btn-sm" onclick="window.promptAddNewPatientModal()">+ New Patient</button>
                </div>
                <div id="selectedPatientBadge" class="patient-info-pill" style="display:none;"></div>
              </div>

              <!-- Row 3: Caller Name & Phone -->
              <div class="form-row-2">
                <div class="form-group">
                  <label for="reqCallerName">Caller / Contact Person</label>
                  <input type="text" id="reqCallerName" class="form-input" placeholder="Patient, family member, or guardian">
                </div>
                <div class="form-group">
                  <label for="reqCallerPhone">Contact Phone Number</label>
                  <input type="text" id="reqCallerPhone" class="form-input" placeholder="01xxxxxxxxx">
                </div>
              </div>

              <!-- Row 4: Service Type Selector (6 services) -->
              <div class="form-group">
                <label>Select Service Type <span class="req-star">*</span></label>
                <div class="service-pills-selector">
                  ${Object.keys(SERVICE_ICONS).map(st => `
                    <button type="button" class="service-pill-btn ${st === state.selectedServiceType ? 'active' : ''}" onclick="window.selectServiceTypeIntake('${st}')">
                      <span class="st-icon">${SERVICE_ICONS[st]}</span>
                      <span class="st-name">${SERVICE_NAMES[st]}</span>
                    </button>
                  `).join('')}
                </div>
              </div>

              <!-- Row 5: Requested Date & Time -->
              <div class="form-row-2">
                <div class="form-group">
                  <label for="reqDate">Requested Visit Date <span class="req-star">*</span></label>
                  <input type="date" id="reqDate" class="form-input" value="${new Date().toISOString().slice(0, 10)}" required>
                </div>
                <div class="form-group">
                  <label for="reqTime">Preferred Time Window</label>
                  <select id="reqTime" class="form-select">
                    <option value="Morning (09:00 - 13:00)">🌅 Morning (09:00 - 13:00)</option>
                    <option value="Afternoon (13:00 - 17:00)">☀️ Afternoon (13:00 - 17:00)</option>
                    <option value="Evening (17:00 - 21:00)" selected>🌆 Evening (17:00 - 21:00)</option>
                    <option value="Immediate / ASAP">🚨 Immediate / Emergency ASAP</option>
                  </select>
                </div>
              </div>

              <!-- Row 6: Interactive Service Pre-List Checklist & Pricing Calculator -->
              <div class="prelist-section-card">
                <div class="prelist-header">
                  <div>
                    <h4 style="margin:0; font-size:14px; font-weight:700; color:#096993;">
                      ⭐ Service Pre-List &amp; Live Tariff Calculator (${SERVICE_NAMES[state.selectedServiceType]})
                    </h4>
                    <span style="font-size:12px; color:#5c6c7b;">Tick services to add to visit checklist. Live amount updates automatically.</span>
                  </div>
                </div>

                <!-- Bundles Quick Buttons -->
                ${state.prelist.bundles && state.prelist.bundles.length ? `
                  <div class="bundles-bar">
                    <span style="font-size:12px; font-weight:700; color:#404850;">📦 Pre-built Bundles:</span>
                    ${state.prelist.bundles.map(b => `
                      <button type="button" class="bundle-pill" onclick="window.applyPrelistBundle('${escapeHtml(b.bundle_name)}')">
                        ${escapeHtml(b.bundle_name)} (${formatMoney(b.total_egp)})
                      </button>
                    `).join('')}
                  </div>
                ` : ''}

                <!-- Starred Services Checklist -->
                <div class="prelist-checklist">
                  ${state.prelist.starred.map(s => {
                    const isChecked = state.selectedServices.has(s.code);
                    const qty = isChecked ? state.selectedServices.get(s.code).qty : 1;
                    return `
                      <div class="prelist-item-row ${isChecked ? 'selected' : ''}">
                        <label class="prelist-checkbox-label">
                          <input type="checkbox" ${isChecked ? 'checked' : ''} onchange="window.togglePrelistService('${s.code}', this.checked)">
                          <div class="prelist-item-info">
                            <span class="prelist-code">${s.code}</span>
                            <span class="prelist-name">${escapeHtml(s.smart_name || s.name)}</span>
                          </div>
                        </label>
                        <div class="prelist-pricing">
                          <span class="prelist-rate">${formatMoney(s.cash_26)}</span>
                          ${isChecked ? `
                            <div class="prelist-qty-box">
                              <span style="font-size:11px; color:#5c6c7b;">Qty:</span>
                              <input type="number" min="1" max="50" value="${qty}" class="qty-input" onchange="window.updatePrelistServiceQty('${s.code}', this.value)">
                            </div>
                          ` : ''}
                        </div>
                      </div>
                    `;
                  }).join('')}
                </div>

                <!-- Add Extra Service Dropdown from 162 Catalog -->
                <div class="add-extra-service-box">
                  <label style="font-size:12px; font-weight:600; color:#404850;">➕ Add Other Service from Catalog:</label>
                  <div style="display:flex; gap:8px;">
                    <select id="extraCatalogSelect" class="form-select" style="flex:1; font-size:12px;">
                      <option value="">— Select an additional procedure / item —</option>
                      ${state.prelist.all_services.filter(s => !s.is_starred).map(s => `
                        <option value="${s.code}">${s.code} — ${escapeHtml(s.smart_name || s.name)} (${formatMoney(s.cash_26)})</option>
                      `).join('')}
                    </select>
                    <button type="button" class="btn-secondary btn-sm" onclick="window.addExtraCatalogService()">+ Add</button>
                  </div>
                </div>

                <!-- Live Visit Amount Calculation Box -->
                <div class="visit-amount-calculator">
                  <div class="calc-row">
                    <span>Subtotal Services:</span>
                    <strong id="calcSubtotal">0.00 EGP</strong>
                  </div>
                  <div class="calc-row">
                    <div style="display:flex; align-items:center; gap:8px;">
                      <span>Discount %:</span>
                      <input type="number" id="reqDiscountPct" min="0" max="100" step="1" value="${state.discountPct}" style="width:60px; padding:2px 6px; font-size:12px;" onchange="window.handleDiscountChange(this.value)">
                      <input type="text" id="reqDiscountReason" placeholder="Reason (mandatory if discount > 0)" value="${escapeHtml(state.discountReason)}" style="flex:1; padding:2px 6px; font-size:11px;" onchange="window.handleDiscountReasonChange(this.value)">
                    </div>
                    <span id="calcDiscountAmount" style="color:#ef4444;">- 0.00 EGP</span>
                  </div>
                  <div class="calc-row-total">
                    <span style="font-size:14px; font-weight:700;">Calculated Visit Amount:</span>
                    <span class="total-badge" id="calcTotalBadge">0.00 EGP</span>
                  </div>
                </div>
              </div>

              <!-- Notes -->
              <div class="form-group" style="margin-top:12px;">
                <label for="reqNotes">Intake Notes / Clinical Special Instructions</label>
                <textarea id="reqNotes" class="form-textarea" rows="2" placeholder="e.g. Patient requires English-speaking therapist; gate code #4; wound on left heel..."></textarea>
              </div>

              <!-- Action Buttons -->
              <div class="form-actions-bar">
                <button type="submit" class="btn-primary btn-lg" style="flex:2;">
                  <span>➡ Submit to Ongoing Arrangement</span>
                </button>
                <button type="button" class="btn-danger btn-lg" style="flex:1;" onclick="window.promptIntakeNotDone()">
                  <span>✖ Not Done</span>
                </button>
                <button type="button" class="btn-secondary" onclick="window.resetIntakeForm()">
                  <span>Reset</span>
                </button>
              </div>
            </form>
          </div>

          <!-- Right Column: Pending Requests Table -->
          <div class="req-table-card">
            <div class="req-card-header">
              <h3><span style="font-size:20px;">📋</span> Requests Queue (Awaiting Arrangement)</h3>
              <div style="display:flex; gap:8px;">
                <input type="text" id="reqSearchFilter" class="form-input" style="font-size:12px; padding:4px 8px; width:180px;" placeholder="Filter requests..." oninput="window.filterRequestsQueue(this.value)">
              </div>
            </div>

            <div class="table-responsive" style="max-height: 700px; overflow-y:auto;">
              <table class="req-table">
                <thead>
                  <tr>
                    <th>Request ID</th>
                    <th>Received</th>
                    <th>Channel</th>
                    <th>Patient</th>
                    <th>Service</th>
                    <th>Amount</th>
                    <th>Priority</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody id="requestsQueueTbody">
                  ${renderQueueRows(receivedRequests)}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    `;

    // Recalculate visit total
    calculateVisitAmount();
  }

  function renderQueueRows(requests) {
    if (!requests || !requests.length) {
      return `<tr><td colspan="8" style="text-align:center; padding:32px; color:#5c6c7b;">
        <span style="font-size:32px; display:block; margin-bottom:8px;">🎉</span>
        All received requests have been processed! No pending intake items.
      </td></tr>`;
    }

    return requests.map(r => `
      <tr>
        <td>${makeChip('request', r.id)}</td>
        <td style="font-size:12px;">${escapeHtml(r.received_at ? r.received_at.slice(0, 16) : '—')}</td>
        <td><span class="badge-pill pill-secondary">${escapeHtml(r.channel)}</span></td>
        <td>${makeChip('patient', r.patient_pin, r.patient_name || r.patient_pin)}</td>
        <td><span class="service-tag tag-${r.service_type}">${SERVICE_ICONS[r.service_type] || '🩺'} ${escapeHtml(r.service_type)}</span></td>
        <td style="font-weight:700; color:#28a848;">${formatMoney(r.total_amount)}</td>
        <td>
          <span class="priority-badge ${r.priority === 'urgent' ? 'badge-urgent' : 'badge-routine'}">
            ${r.priority === 'urgent' ? '🔴 Urgent' : '🟢 Routine'}
          </span>
        </td>
        <td>
          <div style="display:flex; gap:4px;">
            <button type="button" class="btn-sm btn-primary" onclick="window.quickTransferToArrangement('${r.id}')" title="Transfer to Ongoing Arrangement">➡ Arrange</button>
            <button type="button" class="btn-sm btn-danger" onclick="window.promptRowNotDone('${r.id}', 'intake')" title="Mark Not Done">✖</button>
            <button type="button" class="btn-sm btn-secondary" onclick="window.openUniversalDetailDrawer('request', '${r.id}')" title="Inspect Full Record">🔍</button>
            <button type="button" class="btn-sm btn-danger" onclick="window.deleteRequestRecord('${r.id}')" title="Permanently delete request record" style="background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5;">🗑️</button>
          </div>
        </td>
      </tr>
    `).join('');
  }

  /* ==========================================================================
   * 3. TAB 2: ONGOING ARRANGEMENT (WITH PAGINATION, PRESETS & BATCH ACTIONS)
   * ========================================================================== */

  function filterArrangingRequests(arrangingRequests) {
    let filtered = arrangingRequests;
    if (state.activeFilter.service_type && state.activeFilter.service_type !== 'all') {
      filtered = filtered.filter(r => r.service_type === state.activeFilter.service_type);
    }
    if (state.activeFilter.is_legacy !== null && state.activeFilter.is_legacy !== undefined && state.activeFilter.is_legacy !== '') {
      filtered = filtered.filter(r => Number(r.is_legacy) === Number(state.activeFilter.is_legacy));
    }
    if (state.activeFilter.missing_data) {
      if (state.activeFilter.missing_data === 'missing_receipt') {
        filtered = filtered.filter(r => !r.receipt_number || !r.receipt_number.trim());
      } else if (state.activeFilter.missing_data === 'unassigned_staff') {
        filtered = filtered.filter(r => !r.assigned_staff_id || r.assigned_staff_id === '0' || r.assigned_staff_id.includes('UNASSIGNED') || r.assigned_staff_id.includes('PENDING'));
      } else if (state.activeFilter.missing_data === 'complete') {
        filtered = filtered.filter(r => r.receipt_number && r.receipt_number.trim() && r.assigned_staff_id && r.assigned_staff_id !== '0' && !r.assigned_staff_id.includes('UNASSIGNED') && !r.assigned_staff_id.includes('PENDING'));
      }
    }
    if (state.activeFilter.search) {
      const q = state.activeFilter.search.toLowerCase();
      filtered = filtered.filter(r =>
        (r.id && r.id.toLowerCase().includes(q)) ||
        (r.patient_pin && r.patient_pin.toLowerCase().includes(q)) ||
        (r.patient_name && r.patient_name.toLowerCase().includes(q)) ||
        (r.receipt_number && r.receipt_number.toLowerCase().includes(q)) ||
        (r.staff_name && r.staff_name.toLowerCase().includes(q))
      );
    }
    return filtered;
  }

  function renderOngoingArrangementView() {
    const container = document.getElementById('mode-view-arrangement');
    if (!container) return;

    const arrangingRequests = state.requests.filter(r => r.status === 'arranging');
    const totalArranging = arrangingRequests.length;
    const legacyCount = arrangingRequests.filter(r => r.is_legacy).length;
    const newCount = totalArranging - legacyCount;
    const unassignedCount = arrangingRequests.filter(r => !r.assigned_staff_id || r.assigned_staff_id === '0' || r.assigned_staff_id.includes('UNASSIGNED') || r.assigned_staff_id.includes('PENDING')).length;
    const missingReceiptCount = arrangingRequests.filter(r => !r.receipt_number || !r.receipt_number.trim()).length;
    const completeCount = arrangingRequests.filter(r => r.receipt_number && r.receipt_number.trim() && r.assigned_staff_id && r.assigned_staff_id !== '0' && !r.assigned_staff_id.includes('UNASSIGNED') && !r.assigned_staff_id.includes('PENDING')).length;

    // Filter according to active filters
    const filtered = filterArrangingRequests(arrangingRequests);

    // Pagination slicing
    const pageSize = state.pagination.pageSize;
    const totalPages = pageSize === 'all' ? 1 : Math.max(1, Math.ceil(filtered.length / pageSize));
    const currentPage = Math.min(Math.max(1, state.pagination.page), totalPages);
    state.pagination.page = currentPage;

    const startIdx = pageSize === 'all' ? 0 : (currentPage - 1) * pageSize;
    const endIdx = pageSize === 'all' ? filtered.length : Math.min(startIdx + pageSize, filtered.length);
    const pageItems = filtered.slice(startIdx, endIdx);
    const isAllPageSelected = pageItems.length > 0 && pageItems.every(r => state.selectedArrangementIds.has(r.id));

    container.innerHTML = `
      <div class="arrangement-layout">
        <!-- Arrangement Top Bar -->
        <div class="arrangement-header-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
            <div>
              <h2 style="margin:0; font-size:18px; color:#2c353d; display:flex; align-items:center; gap:8px;">
                <span>🗓️</span> Ongoing Clinical Arrangement Hub
              </h2>
              <p style="margin:4px 0 0; font-size:12px; color:#5c6c7b;">
                Assign clinical staff, schedule visit time, verify receipt &amp; payment. Staff assignment and visit date are mandatory for Done.
              </p>
            </div>
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span class="badge-pill pill-primary" style="font-size:13px; padding:6px 12px;">
                Total in Arrangement: <strong>${totalArranging}</strong>
              </span>
              <span class="badge-pill" style="background:#fef3c7; color:#92400e; font-size:13px; padding:6px 12px; border:1px solid #fde68a;">
                🟡 Legacy Rows: <strong>${legacyCount}</strong>
              </span>
              <button type="button" class="btn-success" onclick="window.confirmAllCompleteLegacyRows()" title="Confirm all legacy visits that already have complete clinician, date, and receipt data">
                ⚡ Confirm All Complete Legacy Rows
              </button>
            </div>
          </div>

          <!-- Quick Presets Bar -->
          <div class="quick-filter-pills">
            <span style="font-size:11.5px; font-weight:700; color:#64748b; margin-right:4px;">Quick Presets:</span>
            <button type="button" class="quick-filter-pill ${state.quickPreset === 'all' ? 'active' : ''}" onclick="window.setQuickPreset('all')">
              All (${totalArranging})
            </button>
            <button type="button" class="quick-filter-pill pill-danger ${state.quickPreset === 'unassigned' ? 'active' : ''}" onclick="window.setQuickPreset('unassigned')">
              🔴 Unassigned Staff (${unassignedCount})
            </button>
            <button type="button" class="quick-filter-pill pill-warn ${state.quickPreset === 'missing_receipt' ? 'active' : ''}" onclick="window.setQuickPreset('missing_receipt')">
              ⚠️ Missing Receipt (${missingReceiptCount})
            </button>
            <button type="button" class="quick-filter-pill ${state.quickPreset === 'complete' ? 'active' : ''}" onclick="window.setQuickPreset('complete')">
              ✅ Ready for Done (${completeCount})
            </button>
            <button type="button" class="quick-filter-pill ${state.quickPreset === 'legacy' ? 'active' : ''}" onclick="window.setQuickPreset('legacy')">
              🟡 Legacy Rows (${legacyCount})
            </button>
            <button type="button" class="quick-filter-pill ${state.quickPreset === 'new' ? 'active' : ''}" onclick="window.setQuickPreset('new')">
              🆕 New Intake (${newCount})
            </button>
          </div>

          <!-- Arrangement Filters Bar -->
          <div class="arrangement-filters-bar">
            <!-- Service Filter -->
            <select class="form-select filter-select" onchange="window.setArrangementFilter('service_type', this.value)">
              <option value="all" ${state.activeFilter.service_type === 'all' ? 'selected' : ''}>All Services</option>
              ${Object.keys(SERVICE_NAMES).map(st => `
                <option value="${st}" ${state.activeFilter.service_type === st ? 'selected' : ''}>${SERVICE_ICONS[st]} ${SERVICE_NAMES[st]}</option>
              `).join('')}
            </select>

            <!-- Legacy vs New -->
            <select class="form-select filter-select" onchange="window.setArrangementFilter('is_legacy', this.value)">
              <option value="" ${state.activeFilter.is_legacy === null || state.activeFilter.is_legacy === '' ? 'selected' : ''}>All (Legacy + New)</option>
              <option value="1" ${state.activeFilter.is_legacy === 1 || state.activeFilter.is_legacy === '1' ? 'selected' : ''}>🟡 Legacy Backfill Only (${legacyCount})</option>
              <option value="0" ${state.activeFilter.is_legacy === 0 || state.activeFilter.is_legacy === '0' ? 'selected' : ''}>🆕 New Requests Only (${newCount})</option>
            </select>

            <!-- Missing Data Filter -->
            <select class="form-select filter-select" onchange="window.setArrangementFilter('missing_data', this.value)">
              <option value="" ${!state.activeFilter.missing_data ? 'selected' : ''}>All Missing Statuses</option>
              <option value="missing_receipt" ${state.activeFilter.missing_data === 'missing_receipt' ? 'selected' : ''}>⚠️ Missing Receipt #</option>
              <option value="unassigned_staff" ${state.activeFilter.missing_data === 'unassigned_staff' ? 'selected' : ''}>⚠️ Unassigned Staff</option>
              <option value="complete" ${state.activeFilter.missing_data === 'complete' ? 'selected' : ''}>✅ Complete &amp; Ready for Done</option>
            </select>

            <!-- Search Filter -->
            <input type="text" class="form-input filter-search" placeholder="Search by ID, patient, staff, receipt..." value="${escapeHtml(state.activeFilter.search || '')}" oninput="window.setArrangementFilter('search', this.value)">

            <button type="button" class="btn-secondary btn-sm" onclick="window.clearArrangementFilters()">Reset Filters</button>
          </div>
        </div>

        <!-- Arrangement Items Table -->
        <div class="arrangement-table-card">
          <div class="table-responsive" style="max-height:750px; overflow-y:auto;">
            <table class="arrangement-table">
              <thead>
                <tr>
                  <th style="width:36px; text-align:center;">
                    <input type="checkbox" id="selectAllArrangement" onchange="window.toggleSelectAllArrangement(this.checked)" title="Select all on current page" ${isAllPageSelected ? 'checked' : ''}>
                  </th>
                  <th style="width:140px;">Request / Origin</th>
                  <th style="width:160px;">Patient</th>
                  <th style="width:110px;">Service</th>
                  <th style="width:230px;">Assigned Staff <span class="req-star">*</span></th>
                  <th style="width:130px;">Scheduled Date <span class="req-star">*</span></th>
                  <th style="width:140px;">Receipt # <span class="req-star">*</span></th>
                  <th style="width:110px;">Payment</th>
                  <th style="width:90px;">Total</th>
                  <th style="width:180px;">Actions</th>
                </tr>
              </thead>
              <tbody>
                ${renderArrangementRows(pageItems)}
              </tbody>
            </table>
          </div>

          <!-- Pagination Bar -->
          <div class="pagination-bar">
            <div class="pagination-info">
              Showing <strong>${filtered.length > 0 ? startIdx + 1 : 0} - ${endIdx}</strong> of <strong>${filtered.length}</strong> records
              ${filtered.length !== totalArranging ? `<span style="color:#64748b;">(filtered from ${totalArranging} total)</span>` : ''}
            </div>
            <div class="pagination-controls">
              <button type="button" class="pagination-btn" ${currentPage <= 1 ? 'disabled' : ''} onclick="window.changeArrangementPage(${currentPage - 1})">◀ Prev</button>
              <span style="font-size:12px; font-weight:700; color:#334155; padding:0 8px;">Page ${currentPage} of ${totalPages}</span>
              <button type="button" class="pagination-btn" ${currentPage >= totalPages ? 'disabled' : ''} onclick="window.changeArrangementPage(${currentPage + 1})">Next ▶</button>
              <span style="color:#cbd5e1; margin:0 4px;">|</span>
              <label style="font-size:11.5px; color:#64748b; margin-right:4px;">Per Page:</label>
              <select class="page-size-select" onchange="window.changeArrangementPageSize(this.value)">
                <option value="25" ${state.pagination.pageSize === 25 ? 'selected' : ''}>25</option>
                <option value="50" ${state.pagination.pageSize === 50 ? 'selected' : ''}>50</option>
                <option value="100" ${state.pagination.pageSize === 100 ? 'selected' : ''}>100</option>
                <option value="all" ${state.pagination.pageSize === 'all' ? 'selected' : ''}>All (${filtered.length})</option>
              </select>
            </div>
          </div>
        </div>

        <!-- Floating Multi-Select Batch Actions Toolbar -->
        ${state.selectedArrangementIds.size > 0 ? `
          <div class="batch-actions-toolbar">
            <div style="display:flex; align-items:center; gap:10px;">
              <span style="font-weight:700; font-size:13px; color:#38bdf8;">
                ⚡ ${state.selectedArrangementIds.size} row${state.selectedArrangementIds.size > 1 ? 's' : ''} selected
              </span>
              <button type="button" class="btn-secondary btn-sm" onclick="window.clearArrangementSelection()" style="background:#334155; color:#cbd5e1; border:none; padding:3px 8px; font-size:11px;">
                Clear
              </button>
            </div>

            <div class="batch-actions-group">
              <!-- Bulk Assign Clinician -->
              <select id="batchStaffSelect" class="batch-select">
                <option value="">— Bulk Assign Staff —</option>
                ${state.staffMaster.slice(0, 150).map(s => `<option value="${s.id}">${escapeHtml(s.name)} (${s.position})</option>`).join('')}
              </select>
              <button type="button" class="btn-primary btn-sm" onclick="window.applyBulkStaff()">Assign</button>

              <!-- Bulk Set Date -->
              <input type="date" id="batchDateInput" class="batch-date-input" value="${new Date().toISOString().slice(0, 10)}">
              <button type="button" class="btn-primary btn-sm" onclick="window.applyBulkDate()">Set Date</button>

              <!-- Bulk Payment Method -->
              <select id="batchPaySelect" class="batch-select" style="max-width:110px;">
                <option value="Cash">Cash</option>
                <option value="Visa">Visa</option>
                <option value="Bank Transfer">Transfer</option>
                <option value="Insurance">Insurance</option>
                <option value="Package (Prepaid)">Package</option>
              </select>
              <button type="button" class="btn-primary btn-sm" onclick="window.applyBulkPayment()">Set Pay</button>

              <!-- 1-Click Offline Verify Receipts -->
              <button type="button" class="btn-success btn-sm" onclick="window.applyBulkOfflineVerify()" title="Mark receipt as OFFLINE-VERIFIED and payment as Cash for all selected paper records">
                📜 Verify Offline
              </button>

              <!-- Bulk Delete -->
              <button type="button" class="btn-danger btn-sm" onclick="window.applyBulkDelete()" style="background:#ef4444; color:#ffffff; border:none;" title="Delete selected records">
                🗑️ Delete
              </button>
            </div>
          </div>
        ` : ''}
      </div>
    `;
  }

  function renderArrangementRows(requests) {
    if (!requests || !requests.length) {
      return `<tr><td colspan="10" style="text-align:center; padding:48px; color:#5c6c7b;">
        <span style="font-size:36px; display:block; margin-bottom:8px;">✅</span>
        No requests matching your filters currently in Ongoing Arrangement.
      </td></tr>`;
    }

    return requests.map(r => {
      const isLegacy = Boolean(r.is_legacy);
      const isDocMissing = !r.assigned_staff_id || r.assigned_staff_id === '0' || r.assigned_staff_id.includes('UNASSIGNED') || r.assigned_staff_id.includes('PENDING');
      const isReceiptMissing = !r.receipt_number || !r.receipt_number.trim();
      const isDuplicate = Boolean(r.is_duplicate_receipt);
      const isSelected = state.selectedArrangementIds.has(r.id);

      // Staff options filtered by matching service type or general
      const serviceStaff = state.staffMaster.filter(s => s.service_type === r.service_type);
      const otherStaff = state.staffMaster.filter(s => s.service_type !== r.service_type);

      return `
        <tr id="arrRow-${r.id}" class="${isLegacy ? 'row-legacy' : ''} ${isSelected ? 'row-selected' : ''}">
          <!-- Multi-Select Checkbox -->
          <td style="text-align:center;">
            <input type="checkbox" class="arr-row-checkbox" value="${r.id}" ${isSelected ? 'checked' : ''} onchange="window.toggleRowSelection('${r.id}', this.checked)">
          </td>

          <!-- Request ID & Origin -->
          <td>
            <div style="display:flex; flex-direction:column; gap:4px;">
              ${makeChip('request', r.id)}
              ${isLegacy
                ? `<span class="badge-legacy" title="Linked to existing Visit #${r.visit_id}. Completing will update visit without duplicate.">🟡 Legacy Visit #${r.visit_id}</span>`
                : `<span class="badge-new">🆕 New Intake</span>`
              }
            </div>
          </td>

          <!-- Patient -->
          <td>
            <div style="display:flex; flex-direction:column; gap:2px;">
              ${makeChip('patient', r.patient_pin, r.patient_name || r.patient_pin)}
              <span style="font-size:11px; color:#5c6c7b;">${escapeHtml(r.patient_district || 'Alexandria')}</span>
            </div>
          </td>

          <!-- Service -->
          <td>
            <span class="service-tag tag-${r.service_type}">
              ${SERVICE_ICONS[r.service_type] || '🩺'} ${escapeHtml(r.service_type)}
            </span>
          </td>

          <!-- Assigned Staff (Mandatory) -->
          <td>
            <div class="cell-input-wrapper ${isDocMissing ? 'input-error' : ''}">
              <select id="staffSelect-${r.id}" class="form-select inline-select" onchange="window.handleInlineStaffChange('${r.id}', this.value)">
                <option value="">— ⚠️ Assign Staff Member —</option>
                <optgroup label="${SERVICE_NAMES[r.service_type]} Team">
                  ${serviceStaff.map(s => `
                    <option value="${s.id}" ${s.id === r.assigned_staff_id ? 'selected' : ''}>${escapeHtml(s.name)} (${s.position})</option>
                  `).join('')}
                </optgroup>
                <optgroup label="Other SGH Clinicians">
                  ${otherStaff.slice(0, 100).map(s => `
                    <option value="${s.id}" ${s.id === r.assigned_staff_id ? 'selected' : ''}>${escapeHtml(s.name)} (${s.position})</option>
                  `).join('')}
                </optgroup>
              </select>
              ${isDocMissing ? '<span class="field-error-hint">Staff required</span>' : ''}
              ${(r.additional_staff_list || []).length ? `<div style="display:flex; flex-wrap:wrap; gap:3px; margin-top:4px;">${r.additional_staff_list.map(st => makeChip('staff', st.id, `+ ${st.name}`)).join('')}</div>` : ''}
            </div>
          </td>

          <!-- Scheduled Date (Mandatory) -->
          <td>
            <input type="date" id="dateInput-${r.id}" class="form-input inline-date" value="${escapeHtml(r.scheduled_at || new Date().toISOString().slice(0, 10))}" onchange="window.handleInlineDateChange('${r.id}', this.value)">
          </td>

          <!-- Receipt Number & Duplicate Mark -->
          <td>
            <div class="cell-input-wrapper ${isReceiptMissing ? 'input-warning' : ''}">
              <input type="text" id="rcptInput-${r.id}" class="form-input inline-text" placeholder="Receipt #" value="${escapeHtml(r.receipt_number || '')}" onchange="window.handleInlineReceiptChange('${r.id}', this.value)">
              ${isDuplicate ? `
                <span class="duplicate-receipt-badge" title="Receipt number is also recorded on other visits. (Non-blocking warning)">
                  ⚠️ Duplicate
                </span>
              ` : ''}
              ${isReceiptMissing ? '<span class="field-warn-hint">Missing receipt</span>' : ''}
            </div>
          </td>

          <!-- Payment Method -->
          <td>
            <select id="paySelect-${r.id}" class="form-select inline-select" onchange="window.handleInlinePayChange('${r.id}', this.value)">
              <option value="Cash" ${r.payment_method === 'Cash' ? 'selected' : ''}>Cash</option>
              <option value="Visa" ${r.payment_method === 'Visa' ? 'selected' : ''}>Visa / Card</option>
              <option value="Bank Transfer" ${r.payment_method === 'Bank Transfer' ? 'selected' : ''}>Transfer</option>
              <option value="Insurance" ${r.payment_method === 'Insurance' ? 'selected' : ''}>Insurance</option>
              <option value="Package (Prepaid)" ${r.payment_method === 'Package (Prepaid)' ? 'selected' : ''}>Package</option>
            </select>
          </td>

          <!-- Total Amount -->
          <td style="font-weight:700; color:#28a848; font-size:12px;">
            ${formatMoney(r.total_amount)}
          </td>

          <!-- Actions -->
          <td>
            <div class="arr-actions-group">
              <button type="button" class="btn-success btn-sm" onclick="window.completeAndMarkDone('${r.id}')" title="Validate and complete visit">
                ✅ Done
              </button>
              <button type="button" class="btn-danger btn-sm" onclick="window.promptRowNotDone('${r.id}', 'arrangement')" title="Mark as Not Done with reason">
                ✖ Not Done
              </button>
              <button type="button" class="btn-secondary btn-sm" onclick="window.openUniversalDetailDrawer('request', '${r.id}')" title="Inspect Full Record">
                🔍
              </button>
              <button type="button" class="btn-danger btn-sm" onclick="window.deleteRequestRecord('${r.id}')" title="Permanently delete record" style="background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5; font-weight:700;">
                🗑️
              </button>
            </div>
          </td>
        </tr>
      `;
    }).join('');
  }

  /* --------------------------------------------------------------------------
   * Pagination & Batch Actions Handlers
   * -------------------------------------------------------------------------- */

  function toggleSelectAllArrangement(checked) {
    const arrangingRequests = state.requests.filter(r => r.status === 'arranging');
    const filtered = filterArrangingRequests(arrangingRequests);
    const pageSize = state.pagination.pageSize;
    const totalPages = pageSize === 'all' ? 1 : Math.max(1, Math.ceil(filtered.length / pageSize));
    const currentPage = Math.min(Math.max(1, state.pagination.page), totalPages);
    const startIdx = pageSize === 'all' ? 0 : (currentPage - 1) * pageSize;
    const endIdx = pageSize === 'all' ? filtered.length : Math.min(startIdx + pageSize, filtered.length);
    const pageItems = filtered.slice(startIdx, endIdx);

    if (checked) {
      pageItems.forEach(r => state.selectedArrangementIds.add(r.id));
    } else {
      pageItems.forEach(r => state.selectedArrangementIds.delete(r.id));
    }
    renderOngoingArrangementView();
  }

  function toggleRowSelection(id, checked) {
    if (checked) {
      state.selectedArrangementIds.add(id);
    } else {
      state.selectedArrangementIds.delete(id);
    }
    renderOngoingArrangementView();
  }

  function clearArrangementSelection() {
    state.selectedArrangementIds.clear();
    renderOngoingArrangementView();
  }

  function changeArrangementPage(newPage) {
    state.pagination.page = newPage;
    renderOngoingArrangementView();
  }

  function changeArrangementPageSize(newSize) {
    state.pagination.pageSize = newSize === 'all' ? 'all' : parseInt(newSize, 10);
    state.pagination.page = 1;
    renderOngoingArrangementView();
  }

  function setQuickPreset(preset) {
    state.quickPreset = preset;
    state.pagination.page = 1;
    if (preset === 'all') {
      state.activeFilter.missing_data = '';
      state.activeFilter.is_legacy = null;
    } else if (preset === 'unassigned') {
      state.activeFilter.missing_data = 'unassigned_staff';
      state.activeFilter.is_legacy = null;
    } else if (preset === 'missing_receipt') {
      state.activeFilter.missing_data = 'missing_receipt';
      state.activeFilter.is_legacy = null;
    } else if (preset === 'complete') {
      state.activeFilter.missing_data = 'complete';
      state.activeFilter.is_legacy = null;
    } else if (preset === 'legacy') {
      state.activeFilter.missing_data = '';
      state.activeFilter.is_legacy = 1;
    } else if (preset === 'new') {
      state.activeFilter.missing_data = '';
      state.activeFilter.is_legacy = 0;
    }
    renderOngoingArrangementView();
  }

  async function applyBulkStaff() {
    const sel = document.getElementById('batchStaffSelect');
    if (!sel || !sel.value) {
      notify('Please select a staff member to assign.', 'warning');
      return;
    }
    const staffId = sel.value;
    const staffObj = state.staffMaster.find(s => s.id === staffId);
    const staffName = staffObj ? staffObj.name : staffId;
    const ids = Array.from(state.selectedArrangementIds);
    if (!ids.length) return;

    try {
      const res = await fetch('/api/requests/batch-update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request_ids: ids,
          updates: { assigned_staff_id: staffId, staff_name: staffName }
        })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Bulk assign failed: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`Assigned staff to ${data.updated_count || ids.length} request(s).`, 'success');
      clearArrangementSelection();
      await loadRequests();
      renderOngoingArrangementView();
      if (typeof window.refreshVisitsData === 'function') window.refreshVisitsData();
    } catch (err) {
      console.error('applyBulkStaff error:', err);
      notify(`Error: ${err.message}`, 'error');
    }
  }

  async function applyBulkDate() {
    const inp = document.getElementById('batchDateInput');
    if (!inp || !inp.value) {
      notify('Please choose a date.', 'warning');
      return;
    }
    const scheduledDate = inp.value;
    const ids = Array.from(state.selectedArrangementIds);
    if (!ids.length) return;

    try {
      const res = await fetch('/api/requests/batch-update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request_ids: ids,
          updates: { scheduled_at: scheduledDate }
        })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Bulk date update failed: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`Updated scheduled date for ${data.updated_count || ids.length} request(s).`, 'success');
      clearArrangementSelection();
      await loadRequests();
      renderOngoingArrangementView();
      if (typeof window.refreshVisitsData === 'function') window.refreshVisitsData();
    } catch (err) {
      console.error('applyBulkDate error:', err);
      notify(`Error: ${err.message}`, 'error');
    }
  }

  async function applyBulkPayment() {
    const sel = document.getElementById('batchPaySelect');
    if (!sel || !sel.value) return;
    const paymentMethod = sel.value;
    const ids = Array.from(state.selectedArrangementIds);
    if (!ids.length) return;

    try {
      const res = await fetch('/api/requests/batch-update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request_ids: ids,
          updates: { payment_method: paymentMethod }
        })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Bulk payment update failed: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`Updated payment method to '${paymentMethod}' for ${data.updated_count || ids.length} request(s).`, 'success');
      clearArrangementSelection();
      await loadRequests();
      renderOngoingArrangementView();
      if (typeof window.refreshVisitsData === 'function') window.refreshVisitsData();
    } catch (err) {
      console.error('applyBulkPayment error:', err);
      notify(`Error: ${err.message}`, 'error');
    }
  }

  async function applyBulkOfflineVerify() {
    const ids = Array.from(state.selectedArrangementIds);
    if (!ids.length) return;
    if (!confirm(`Verify ${ids.length} selected request(s) with 'OFFLINE-VERIFIED' receipt and 'Cash' payment?\n\nThis is designed to batch-clear legacy paper visit records.`)) return;

    try {
      const res = await fetch('/api/requests/batch-update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request_ids: ids,
          updates: { receipt_number: 'OFFLINE-VERIFIED', payment_method: 'Cash' }
        })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Bulk offline verify failed: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`Verified ${data.updated_count || ids.length} request(s) as OFFLINE-VERIFIED.`, 'success');
      clearArrangementSelection();
      await loadRequests();
      renderOngoingArrangementView();
      if (typeof window.refreshVisitsData === 'function') window.refreshVisitsData();
    } catch (err) {
      console.error('applyBulkOfflineVerify error:', err);
      notify(`Error: ${err.message}`, 'error');
    }
  }

  async function applyBulkDelete() {
    const ids = Array.from(state.selectedArrangementIds);
    if (!ids.length) return;
    if (!confirm(`Are you sure you want to permanently delete ${ids.length} selected request(s) and their linked clinical visits?\n\nThis action cannot be undone.`)) return;

    try {
      const res = await fetch('/api/requests/batch-update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request_ids: ids,
          updates: { action: 'delete' }
        })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Bulk delete failed: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`🗑️ Deleted ${data.updated_count || ids.length} request(s) successfully.`, 'info');
      clearArrangementSelection();
      await loadRequests();
      renderRequestsReceivedView();
      renderOngoingArrangementView();
      renderNotDoneSheetView();
      if (typeof window.refreshVisitsData === 'function') window.refreshVisitsData();
    } catch (err) {
      console.error('applyBulkDelete error:', err);
      notify(`Error: ${err.message}`, 'error');
    }
  }

  /* ==========================================================================
   * 3B. TAB 3: SERVICE SHEETS (COMPLETED CLINICAL VISITS / DONE REQUESTS)
   * ========================================================================== */

  function filterDoneRequests(doneRequests) {
    let filtered = [...doneRequests];
    const filter = state.serviceSheetsFilter || {};
    if (filter.service_type && filter.service_type !== 'all') {
      filtered = filtered.filter(r => r.service_type === filter.service_type);
    }
    if (filter.search) {
      const q = filter.search.toLowerCase();
      filtered = filtered.filter(r =>
        (r.id && r.id.toLowerCase().includes(q)) ||
        (r.patient_pin && String(r.patient_pin).toLowerCase().includes(q)) ||
        (r.patient_name && r.patient_name.toLowerCase().includes(q)) ||
        (r.receipt_number && r.receipt_number.toLowerCase().includes(q)) ||
        (r.staff_name && r.staff_name.toLowerCase().includes(q)) ||
        (r.visit_id && String(r.visit_id).includes(q)) ||
        (r.notes && r.notes.toLowerCase().includes(q))
      );
    }
    // Sorting
    if (filter.sort === 'oldest') {
      filtered.sort((a, b) => (a.scheduled_at || a.received_at || '').localeCompare(b.scheduled_at || b.received_at || ''));
    } else if (filter.sort === 'highest') {
      filtered.sort((a, b) => (Number(b.total_amount) || 0) - (Number(a.total_amount) || 0));
    } else {
      // Default: latest first
      filtered.sort((a, b) => (b.scheduled_at || b.received_at || '').localeCompare(a.scheduled_at || a.received_at || ''));
    }
    return filtered;
  }

  function renderServiceSheetsView() {
    const container = document.getElementById('mode-view-physio_home');
    if (!container) return;

    const allRequests = state.requests || [];
    const doneRequests = allRequests.filter(r => r.status === 'done');
    const arrangingRequests = allRequests.filter(r => r.status === 'arranging');
    const readyLegacyCount = arrangingRequests.filter(r =>
      r.is_legacy && r.receipt_number && r.receipt_number.trim() &&
      r.assigned_staff_id && r.assigned_staff_id !== '0' &&
      !r.assigned_staff_id.includes('UNASSIGNED') && !r.assigned_staff_id.includes('PENDING')
    ).length;

    const totalDone = doneRequests.length;
    const totalDoneRevenue = doneRequests.reduce((sum, r) => sum + (Number(r.total_amount) || 0), 0);

    // Service Breakdown Counts
    const physioCount = doneRequests.filter(r => r.service_type === 'physio').length;
    const nursingCount = doneRequests.filter(r => r.service_type === 'nursing').length;
    const doctorCount = doneRequests.filter(r => r.service_type === 'doctor').length;
    const labCount = doneRequests.filter(r => r.service_type === 'lab').length;
    const radiologyCount = doneRequests.filter(r => r.service_type === 'radiology').length;
    const emergencyCount = doneRequests.filter(r => r.service_type === 'emergency').length;

    // Filter according to active filters
    const filtered = filterDoneRequests(doneRequests);

    // Pagination slicing
    const pagination = state.serviceSheetsPagination || { page: 1, pageSize: 25 };
    const pageSize = pagination.pageSize;
    const totalPages = pageSize === 'all' ? 1 : Math.max(1, Math.ceil(filtered.length / pageSize));
    const currentPage = Math.min(Math.max(1, pagination.page), totalPages);
    if (!state.serviceSheetsPagination) state.serviceSheetsPagination = { page: 1, pageSize: 25 };
    state.serviceSheetsPagination.page = currentPage;

    const startIdx = pageSize === 'all' ? 0 : (currentPage - 1) * pageSize;
    const endIdx = pageSize === 'all' ? filtered.length : Math.min(startIdx + pageSize, filtered.length);
    const pageItems = filtered.slice(startIdx, endIdx);

    const activeServiceType = state.serviceSheetsFilter ? state.serviceSheetsFilter.service_type : 'all';

    container.innerHTML = `
      <div class="arrangement-layout">
        <!-- Service Sheets Top Header Card -->
        <div class="arrangement-header-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
            <div>
              <h2 style="margin:0; font-size:18px; color:#2c353d; display:flex; align-items:center; gap:8px;">
                <span>🩺</span> Service Sheets — Completed Clinical Visits Register
              </h2>
              <p style="margin:4px 0 0; font-size:12px; color:#5c6c7b;">
                Master registry of completed clinical sessions and fulfilled home visits across Alexandria.
              </p>
            </div>
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <span class="badge-pill pill-primary" style="font-size:13px; padding:6px 12px; background:#dcfce7; color:#15803d; border:1px solid #bbf7d0;">
                Completed Visits: <strong>${totalDone}</strong>
              </span>
              <span class="badge-pill" style="font-size:13px; padding:6px 12px; background:#f0fdf4; color:#166534; border:1px solid #bbf7d0;">
                Revenue Collected: <strong>${formatMoney(totalDoneRevenue)}</strong>
              </span>
              <a href="/api/visits/export" class="btn-secondary btn-sm" style="text-decoration:none; display:inline-flex; align-items:center; gap:6px;">
                📥 Export Excel (.xlsx)
              </a>
              ${readyLegacyCount > 0 ? `
                <button type="button" class="btn-success btn-sm" onclick="window.confirmAllCompleteLegacyRows()" title="Confirm all legacy visits that already have complete clinician, date, and receipt data">
                  ⚡ 1-Click Confirm Ready Visits (${readyLegacyCount})
                </button>
              ` : ''}
            </div>
          </div>

          <!-- Service Type Navigation Filter Tabs -->
          <div class="quick-filter-pills" style="margin-top:14px; border-top:1px solid #e2e8f0; padding-top:10px;">
            <span style="font-size:11.5px; font-weight:700; color:#64748b; margin-right:4px;">Filter by Service:</span>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'all' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('all')">
              🌐 All Done Visits (${totalDone})
            </button>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'physio' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('physio')">
              🏃 Physical Therapy (${physioCount})
            </button>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'nursing' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('nursing')">
              💉 Home Nursing (${nursingCount})
            </button>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'doctor' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('doctor')">
              👨‍⚕️ Physician Visits (${doctorCount})
            </button>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'lab' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('lab')">
              🧪 Home Lab (${labCount})
            </button>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'radiology' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('radiology')">
              🩻 Radiology (${radiologyCount})
            </button>
            <button type="button" class="quick-filter-pill ${activeServiceType === 'emergency' ? 'active' : ''}" onclick="window.setServiceSheetsServiceFilter('emergency')">
              🚨 Emergency (${emergencyCount})
            </button>
          </div>

          <!-- Search & Filter Controls -->
          <div class="arrangement-filters-bar" style="margin-top:10px;">
            <!-- Search Filter -->
            <input type="text" class="form-input filter-search" placeholder="Search by patient name, PIN, clinician, receipt #, or visit ID..." value="${escapeHtml(state.serviceSheetsFilter ? state.serviceSheetsFilter.search || '' : '')}" oninput="window.setServiceSheetsSearchFilter(this.value)">

            <!-- Sort By -->
            <select class="form-select filter-select" onchange="window.setServiceSheetsSortFilter(this.value)">
              <option value="latest" ${state.serviceSheetsFilter && state.serviceSheetsFilter.sort === 'latest' ? 'selected' : ''}>Latest Date First</option>
              <option value="oldest" ${state.serviceSheetsFilter && state.serviceSheetsFilter.sort === 'oldest' ? 'selected' : ''}>Oldest Date First</option>
              <option value="highest" ${state.serviceSheetsFilter && state.serviceSheetsFilter.sort === 'highest' ? 'selected' : ''}>Highest Total First</option>
            </select>

            <button type="button" class="btn-secondary btn-sm" onclick="window.clearServiceSheetsFilters()">Reset Filters</button>
            <button type="button" class="btn-primary btn-sm" onclick="switchMode('arrangement')">🗓️ Open Ongoing Arrangement</button>
          </div>
        </div>

        <!-- Completed Items Table Card -->
        <div class="arrangement-table-card">
          ${totalDone === 0 ? `
            <div style="text-align:center; padding:56px 20px; background:#ffffff; border-radius:12px;">
              <span style="font-size:48px; display:block; margin-bottom:12px;">📋</span>
              <h3 style="font-size:18px; color:#1e293b; margin:0 0 8px; font-weight:800;">No Requests Marked Done Yet</h3>
              <p style="color:#64748b; font-size:13.5px; max-width:540px; margin:0 auto 16px; line-height:1.5;">
                Requests transfer to <strong>Service Sheets</strong> as soon as they are assigned clinical staff, scheduled, and validated as <strong>Done</strong> in Ongoing Arrangement.
              </p>
              <div style="display:flex; justify-content:center; gap:12px; flex-wrap:wrap;">
                <button type="button" class="btn-primary" onclick="switchMode('arrangement')" style="padding:8px 18px; font-size:13px;">
                  🗓️ Go to Ongoing Arrangement (${arrangingRequests.length} in progress)
                </button>
                ${readyLegacyCount > 0 ? `
                  <button type="button" class="btn-success" onclick="window.confirmAllCompleteLegacyRows()" style="padding:8px 18px; font-size:13px;">
                    ⚡ 1-Click Confirm Ready Visits (${readyLegacyCount})
                  </button>
                ` : ''}
              </div>
            </div>
          ` : `
            <div class="table-responsive" style="max-height:750px; overflow-y:auto;">
              <table class="arrangement-table">
                <thead>
                  <tr>
                    <th style="width:140px;">Request / Visit ID</th>
                    <th style="width:160px;">Patient</th>
                    <th style="width:130px;">Service</th>
                    <th style="width:200px;">Attending Staff</th>
                    <th style="width:120px;">Completed Date</th>
                    <th style="width:140px;">Receipt #</th>
                    <th style="width:110px;">Payment</th>
                    <th style="width:90px;">Total</th>
                    <th style="width:90px;">Status</th>
                    <th style="width:140px;">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${renderDoneRows(pageItems)}
                </tbody>
              </table>
            </div>

            <!-- Pagination Bar -->
            <div class="pagination-bar">
              <div class="pagination-info">
                Showing <strong>${filtered.length > 0 ? startIdx + 1 : 0} - ${endIdx}</strong> of <strong>${filtered.length}</strong> completed visits
                ${filtered.length !== totalDone ? `<span style="color:#64748b;">(filtered from ${totalDone} total)</span>` : ''}
              </div>
              <div class="pagination-controls">
                <button type="button" class="pagination-btn" ${currentPage <= 1 ? 'disabled' : ''} onclick="window.changeServiceSheetsPage(${currentPage - 1})">◀ Prev</button>
                <span style="font-size:12px; font-weight:700; color:#334155; padding:0 8px;">Page ${currentPage} of ${totalPages}</span>
                <button type="button" class="pagination-btn" ${currentPage >= totalPages ? 'disabled' : ''} onclick="window.changeServiceSheetsPage(${currentPage + 1})">Next ▶</button>
                <span style="color:#cbd5e1; margin:0 4px;">|</span>
                <label style="font-size:11.5px; color:#64748b; margin-right:4px;">Per Page:</label>
                <select class="page-size-select" onchange="window.changeServiceSheetsPageSize(this.value)">
                  <option value="25" ${pageSize === 25 ? 'selected' : ''}>25</option>
                  <option value="50" ${pageSize === 50 ? 'selected' : ''}>50</option>
                  <option value="100" ${pageSize === 100 ? 'selected' : ''}>100</option>
                  <option value="all" ${pageSize === 'all' ? 'selected' : ''}>All (${filtered.length})</option>
                </select>
              </div>
            </div>
          `}
        </div>
      </div>
    `;
  }

  function renderDoneRows(requests) {
    if (!requests || !requests.length) {
      return `<tr><td colspan="10" style="text-align:center; padding:48px; color:#5c6c7b;">
        <span style="font-size:32px; display:block; margin-bottom:8px;">🔍</span>
        No completed requests matching your selected service or search criteria.
      </td></tr>`;
    }

    return requests.map(r => {
      const isLegacy = Boolean(r.is_legacy);
      const isDuplicate = Boolean(r.is_duplicate_receipt);

      return `
        <tr id="doneRow-${r.id}" class="${isLegacy ? 'row-legacy' : ''}">
          <!-- Request / Visit ID -->
          <td>
            <div style="display:flex; flex-direction:column; gap:4px;">
              ${makeChip('request', r.id)}
              ${r.visit_id ? makeChip('visit', r.visit_id, `Visit #${r.visit_id}`) : ''}
              ${isLegacy
                ? `<span class="badge-legacy" style="font-size:10px;">🟡 Legacy Visit</span>`
                : `<span class="badge-new" style="font-size:10px;">🆕 New Intake</span>`
              }
            </div>
          </td>

          <!-- Patient -->
          <td>
            <div style="display:flex; flex-direction:column; gap:2px;">
              ${makeChip('patient', r.patient_pin, r.patient_name || r.patient_pin)}
              <span style="font-size:11px; color:#5c6c7b;">${escapeHtml(r.patient_district || 'Alexandria')}</span>
            </div>
          </td>

          <!-- Service -->
          <td>
            <span class="service-tag tag-${r.service_type}">
              ${SERVICE_ICONS[r.service_type] || '🩺'} ${escapeHtml(r.service_type)}
            </span>
          </td>

          <!-- Assigned Staff -->
          <td>
            <div style="display:flex; flex-direction:column; gap:2px;">
              ${r.assigned_staff_id && r.assigned_staff_id !== '0'
                ? makeChip('staff', r.assigned_staff_id, r.staff_name || `Staff #${r.assigned_staff_id}`)
                : '<span style="color:#94a3b8; font-size:12px;">Unassigned</span>'
              }
            </div>
          </td>

          <!-- Completed Date -->
          <td>
            <span style="font-size:12px; font-weight:600; color:#334155;">
              ${escapeHtml(r.scheduled_at || r.received_at || '—')}
            </span>
          </td>

          <!-- Receipt # -->
          <td>
            <div style="display:flex; flex-direction:column; gap:2px;">
              ${r.receipt_number
                ? makeChip('receipt', r.receipt_number, `#${r.receipt_number}`)
                : '<span style="color:#94a3b8; font-size:12px;">None</span>'
              }
              ${isDuplicate ? `
                <span class="duplicate-receipt-badge" title="Receipt number recorded on multiple visits">⚠️ Duplicate</span>
              ` : ''}
            </div>
          </td>

          <!-- Payment -->
          <td>
            <span class="badge-pill" style="font-size:11px; padding:3px 8px; background:#f1f5f9; color:#334155;">
              ${escapeHtml(r.payment_method || 'Cash')}
            </span>
          </td>

          <!-- Total Amount -->
          <td style="font-weight:700; color:#16a34a; font-size:12.5px;">
            ${formatMoney(r.total_amount)}
          </td>

          <!-- Status -->
          <td>
            <span class="badge-pill pill-success" style="font-size:11px; padding:3px 8px; background:#dcfce7; color:#15803d; border:1px solid #bbf7d0;">
              ✅ Done
            </span>
          </td>

          <!-- Actions -->
          <td>
            <div class="arr-actions-group">
              <button type="button" class="btn-secondary btn-sm" onclick="window.openUniversalDetailDrawer('request', '${r.id}')" title="Inspect Full Clinical Record">
                🔍 Inspect
              </button>
              <button type="button" class="btn-danger btn-sm" onclick="window.deleteRequestRecord('${r.id}')" title="Permanently delete record" style="background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5; font-weight:700;">
                🗑️
              </button>
            </div>
          </td>
        </tr>
      `;
    }).join('');
  }

  function setServiceSheetsServiceFilter(serviceType) {
    if (!state.serviceSheetsFilter) state.serviceSheetsFilter = {};
    state.serviceSheetsFilter.service_type = serviceType;
    if (state.serviceSheetsPagination) state.serviceSheetsPagination.page = 1;
    renderServiceSheetsView();
  }

  function setServiceSheetsSearchFilter(query) {
    if (!state.serviceSheetsFilter) state.serviceSheetsFilter = {};
    state.serviceSheetsFilter.search = query;
    if (state.serviceSheetsPagination) state.serviceSheetsPagination.page = 1;
    renderServiceSheetsView();
  }

  function setServiceSheetsSortFilter(sortKey) {
    if (!state.serviceSheetsFilter) state.serviceSheetsFilter = {};
    state.serviceSheetsFilter.sort = sortKey;
    renderServiceSheetsView();
  }

  function clearServiceSheetsFilters() {
    state.serviceSheetsFilter = { service_type: 'all', search: '', sort: 'latest' };
    if (state.serviceSheetsPagination) state.serviceSheetsPagination.page = 1;
    renderServiceSheetsView();
  }

  function changeServiceSheetsPage(newPage) {
    if (!state.serviceSheetsPagination) state.serviceSheetsPagination = { page: 1, pageSize: 25 };
    state.serviceSheetsPagination.page = newPage;
    renderServiceSheetsView();
  }

  function changeServiceSheetsPageSize(newSize) {
    if (!state.serviceSheetsPagination) state.serviceSheetsPagination = { page: 1, pageSize: 25 };
    state.serviceSheetsPagination.pageSize = newSize === 'all' ? 'all' : parseInt(newSize, 10);
    state.serviceSheetsPagination.page = 1;
    renderServiceSheetsView();
  }

  /* ==========================================================================
   * 4. TAB 4: NOT DONE SHEET (FAILED / CANCELLED REQUESTS & REOPEN)
   * ========================================================================== */

  function renderNotDoneSheetView() {
    const container = document.getElementById('mode-view-not_done');
    if (!container) return;

    const notDoneRequests = state.requests.filter(r => r.status === 'not_done');
    const totalLostRevenue = notDoneRequests.reduce((sum, r) => sum + (Number(r.total_amount) || 0), 0);
    const intakeFailedCount = notDoneRequests.filter(r => r.not_done_stage === 'intake').length;
    const arrangementFailedCount = notDoneRequests.length - intakeFailedCount;

    container.innerHTML = `
      <div class="notdone-layout">
        <div class="notdone-header-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
            <div>
              <h2 style="margin:0; font-size:18px; color:#991b1b; display:flex; align-items:center; gap:8px;">
                <span>❌</span> Unfulfilled &amp; Cancelled Requests (Not Done Sheet)
              </h2>
              <p style="margin:4px 0 0; font-size:12px; color:#5c6c7b;">
                Permanent audit log of cancelled, refused, unreachable, or unstaffed visits. Requests can be reopened back to Ongoing Arrangement.
              </p>
            </div>
            <div style="display:flex; gap:12px; flex-wrap:wrap;">
              <div class="nd-stat-box">
                <span class="nd-stat-val">${notDoneRequests.length}</span>
                <span class="nd-stat-lbl">Total Failed Requests</span>
              </div>
              <div class="nd-stat-box" style="border-left-color:#ef4444;">
                <span class="nd-stat-val" style="color:#ef4444;">${formatMoney(totalLostRevenue)}</span>
                <span class="nd-stat-lbl">Lost Revenue</span>
              </div>
              <div class="nd-stat-box" style="border-left-color:#0284c7;">
                <span class="nd-stat-val">${intakeFailedCount} / ${arrangementFailedCount}</span>
                <span class="nd-stat-lbl">Intake vs Arrangement</span>
              </div>
            </div>
          </div>
        </div>

        <div class="notdone-table-card">
          <div class="table-responsive" style="max-height:750px; overflow-y:auto;">
            <table class="req-table">
              <thead>
                <tr>
                  <th>Request ID</th>
                  <th>Failed Date</th>
                  <th>Patient</th>
                  <th>Service</th>
                  <th>Category &amp; Reason</th>
                  <th>Failure Stage</th>
                  <th>Lost Value</th>
                  <th>Notes</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                ${notDoneRequests.length ? notDoneRequests.map(r => `
                  <tr>
                    <td>${makeChip('request', r.id)}</td>
                    <td style="font-size:12px;">${escapeHtml(r.updated_at ? new Date(r.updated_at * 1000).toISOString().slice(0, 16).replace('T', ' ') : '—')}</td>
                    <td>${makeChip('patient', r.patient_pin, r.patient_name || r.patient_pin)}</td>
                    <td><span class="service-tag tag-${r.service_type}">${SERVICE_ICONS[r.service_type] || '🩺'} ${escapeHtml(r.service_type)}</span></td>
                    <td>
                      <div style="display:flex; flex-direction:column; gap:2px;">
                        <strong style="color:#991b1b; font-size:13px;">${escapeHtml(r.not_done_reason || 'Unspecified')}</strong>
                      </div>
                    </td>
                    <td>
                      <span class="badge-pill ${r.not_done_stage === 'arrangement' ? 'pill-warning' : 'pill-secondary'}">
                        ${r.not_done_stage === 'arrangement' ? '🗓️ Arrangement' : '📥 Intake'}
                      </span>
                    </td>
                    <td style="font-weight:700; color:#ef4444;">${formatMoney(r.total_amount)}</td>
                    <td style="font-size:11px; max-width:200px; color:#5c6c7b;">${escapeHtml(r.not_done_note || '—')}</td>
                    <td>
                      <div style="display:flex; gap:6px;">
                        <button type="button" class="btn-sm btn-primary" onclick="window.reopenRequest('${r.id}')" title="Return to Ongoing Arrangement">
                          ↩ Reopen
                        </button>
                        <button type="button" class="btn-sm btn-secondary" onclick="window.openUniversalDetailDrawer('request', '${r.id}')" title="Inspect Full Record">
                          🔍
                        </button>
                        <button type="button" class="btn-sm btn-danger" onclick="window.deleteRequestRecord('${r.id}')" title="Permanently delete record" style="background:#fee2e2; color:#b91c1c; border:1px solid #fca5a5;">
                          🗑️
                        </button>
                      </div>
                    </td>
                  </tr>
                `).join('') : `<tr><td colspan="9" style="text-align:center; padding:48px; color:#5c6c7b;">No Not-Done requests recorded yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }

  /* ==========================================================================
   * 5. UNIVERSAL SLIDE-OVER DETAIL DRAWER
   * ========================================================================== */

  async function openUniversalDetailDrawer(entityType, entityId) {
    let drawer = document.getElementById('universalDetailDrawer');
    if (!drawer) {
      drawer = document.createElement('div');
      drawer.id = 'universalDetailDrawer';
      drawer.className = 'universal-drawer';
      document.body.appendChild(drawer);
    }

    let backdrop = document.getElementById('universalDrawerBackdrop');
    if (!backdrop) {
      backdrop = document.createElement('div');
      backdrop.id = 'universalDrawerBackdrop';
      backdrop.className = 'drawer-backdrop';
      backdrop.onclick = closeUniversalDetailDrawer;
      document.body.appendChild(backdrop);
    }

    // Show loading skeleton
    backdrop.classList.add('open');
    drawer.classList.add('open');
    drawer.innerHTML = `
      <div class="drawer-header">
        <h3>🔍 Inspecting ${entityType.toUpperCase()} #${escapeHtml(entityId)}</h3>
        <button type="button" class="drawer-close-btn" onclick="window.closeUniversalDetailDrawer()">&times;</button>
      </div>
      <div class="drawer-body" style="text-align:center; padding:48px;">
        <div class="spinner"></div>
        <p style="margin-top:16px; color:#5c6c7b;">Querying full relational clinical history...</p>
      </div>
    `;

    try {
      const res = await fetch(`/api/entity/${encodeURIComponent(entityType)}/${encodeURIComponent(entityId)}`);
      const payload = await res.json();
      if (payload.status !== 'success' || !payload.data) {
        drawer.innerHTML = `
          <div class="drawer-header">
            <h3>Record Not Found</h3>
            <button type="button" class="drawer-close-btn" onclick="window.closeUniversalDetailDrawer()">&times;</button>
          </div>
          <div class="drawer-body" style="padding:24px;">
            <p style="color:#ef4444;">No record found for ${entityType} ID "${escapeHtml(entityId)}".</p>
          </div>
        `;
        return;
      }

      renderDrawerContent(drawer, payload.data);
    } catch (err) {
      console.error('Drawer fetch error:', err);
      drawer.innerHTML = `
        <div class="drawer-header">
          <h3>Error Fetching Details</h3>
          <button type="button" class="drawer-close-btn" onclick="window.closeUniversalDetailDrawer()">&times;</button>
        </div>
        <div class="drawer-body" style="padding:24px;">
          <p style="color:#ef4444;">Could not load details: ${escapeHtml(err.message)}</p>
        </div>
      `;
    }
  }

  function closeUniversalDetailDrawer() {
    const drawer = document.getElementById('universalDetailDrawer');
    const backdrop = document.getElementById('universalDrawerBackdrop');
    if (drawer) drawer.classList.remove('open');
    if (backdrop) backdrop.classList.remove('open');
  }

  function renderDrawerContent(drawer, data) {
    const { entity_type, entity_id } = data;
    let headerTitle = `${entity_type.toUpperCase()} #${escapeHtml(entity_id)}`;
    let bodyHtml = '';

    if (entity_type === 'patient') {
      const p = data.patient;
      const fin = data.financial_summary || {};
      const dispName = (typeof window.getDisplayPatientName === 'function') ? window.getDisplayPatientName(p) : p.name;
      headerTitle = `👤 Patient: ${escapeHtml(dispName)} (PIN #${p.pin})`;
      bodyHtml = `
        <div class="drawer-card">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:8px;">
            <h4 style="margin:0;">Patient Demographics</h4>
            <button type="button" class="btn-secondary btn-sm" onclick="window.openEditPatientModal('${escapeHtml(p.pin)}', (newPin) => window.openUniversalDetailDrawer('patient', newPin || '${escapeHtml(p.pin)}'))" style="font-size:11.5px; padding:4px 10px; font-weight:700;">✏️ Edit Patient</button>
          </div>
          <div class="drawer-meta-grid">
            <div><strong>PIN:</strong> ${p.pin}</div>
            <div><strong>Full Name:</strong> ${escapeHtml(dispName)}</div>
            <div><strong>Phone:</strong> ${escapeHtml(p.phone || '—')}</div>
            <div><strong>District:</strong> ${escapeHtml(p.district || 'Alexandria')}</div>
            <div><strong>Target Sessions:</strong> ${p.target_sessions || 0}</div>
            <div><strong>Not-Done Count:</strong> <span style="color:#ef4444; font-weight:700;">${data.not_done_count || 0}</span></div>
          </div>
        </div>

        <div class="drawer-card" style="border-left:4px solid #28a848;">
          <h4>Financial Summary</h4>
          <div class="drawer-meta-grid">
            <div><strong>Total Billed:</strong> ${formatMoney(fin.total_billed)}</div>
            <div><strong>Total Collected:</strong> <span style="color:#28a848;">${formatMoney(fin.total_paid)}</span></div>
            <div><strong>Remaining Balance:</strong> <span style="color:#ef4444;">${formatMoney(fin.total_remaining)}</span></div>
          </div>
        </div>

        <div class="drawer-card">
          <h4>Clinical Visits History (${(data.visits || []).length} visits)</h4>
          <div class="table-responsive" style="max-height:220px; overflow-y:auto;">
            <table class="drawer-table">
              <thead>
                <tr>
                  <th>Visit ID</th>
                  <th>Date</th>
                  <th>Service</th>
                  <th>Clinician</th>
                  <th>Receipt #</th>
                  <th>Amount</th>
                </tr>
              </thead>
              <tbody>
                ${(data.visits || []).map(v => `
                  <tr>
                    <td>${makeChip('visit', v.id)}</td>
                    <td>${escapeHtml(v.visit_date)}</td>
                    <td>${escapeHtml(v.service_name || v.service_type)}</td>
                    <td>${makeChip('staff', v.doctor_id)}</td>
                    <td>${makeChip('receipt', v.receipt_number)}</td>
                    <td style="font-weight:700;">${formatMoney(v.amount)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="drawer-card">
          <h4>Intake Requests History (${(data.requests || []).length} requests)</h4>
          <div class="table-responsive" style="max-height:220px; overflow-y:auto;">
            <table class="drawer-table">
              <thead>
                <tr>
                  <th>Request ID</th>
                  <th>Status</th>
                  <th>Service</th>
                  <th>Amount</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                ${(data.requests || []).map(r => `
                  <tr>
                    <td>${makeChip('request', r.id)}</td>
                    <td><span class="badge-pill pill-${r.status}">${escapeHtml(r.status)}</span></td>
                    <td>${escapeHtml(r.service_type)}</td>
                    <td>${formatMoney(r.total_amount)}</td>
                    <td>${escapeHtml(r.requested_at || '—')}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (entity_type === 'staff') {
      const s = data.staff;
      headerTitle = `👨‍⚕️ Clinician / Staff: ${escapeHtml(s.name)} (ID #${s.id})`;
      bodyHtml = `
        <div class="drawer-card">
          <h4>Personnel Profile</h4>
          <div class="drawer-meta-grid">
            <div><strong>Staff ID:</strong> ${s.id}</div>
            <div><strong>Full Name:</strong> ${escapeHtml(s.name)}</div>
            <div><strong>Position:</strong> ${escapeHtml(s.position)}</div>
            <div><strong>Section:</strong> ${escapeHtml(s.section || '—')}</div>
            <div><strong>Department:</strong> ${escapeHtml(s.department || '—')}</div>
            <div><strong>Service Category:</strong> ${escapeHtml(s.service_type)}</div>
            <div><strong>Unique Patients:</strong> ${data.unique_patients_count || 0}</div>
            <div><strong>Total Revenue:</strong> <span style="color:#28a848; font-weight:700;">${formatMoney(data.total_revenue)}</span></div>
          </div>
        </div>

        <div class="drawer-card">
          <h4>Completed Clinical Visits (${(data.completed_visits || []).length})</h4>
          <div class="table-responsive" style="max-height:300px; overflow-y:auto;">
            <table class="drawer-table">
              <thead>
                <tr>
                  <th>Visit ID</th>
                  <th>Patient</th>
                  <th>Date</th>
                  <th>Service</th>
                  <th>Receipt #</th>
                  <th>Amount</th>
                </tr>
              </thead>
              <tbody>
                ${(data.completed_visits || []).map(v => `
                  <tr>
                    <td>${makeChip('visit', v.id)}</td>
                    <td>${makeChip('patient', v.patient_pin, v.patient_name || v.patient_pin)}</td>
                    <td>${escapeHtml(v.visit_date)}</td>
                    <td>${escapeHtml(v.service_name || v.service_type)}</td>
                    <td>${makeChip('receipt', v.receipt_number)}</td>
                    <td>${formatMoney(v.amount)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>

        <div class="drawer-card">
          <h4>Open Arranging Assignments (${(data.open_assignments || []).length})</h4>
          <div class="table-responsive" style="max-height:200px; overflow-y:auto;">
            <table class="drawer-table">
              <thead>
                <tr>
                  <th>Request ID</th>
                  <th>Patient</th>
                  <th>Service</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                ${(data.open_assignments || []).map(r => `
                  <tr>
                    <td>${makeChip('request', r.id)}</td>
                    <td>${makeChip('patient', r.patient_pin, r.patient_name || r.patient_pin)}</td>
                    <td>${escapeHtml(r.service_type)}</td>
                    <td>${escapeHtml(r.requested_at || '—')}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (entity_type === 'receipt') {
      const rcpt = data.receipt_number;
      const visits = data.visits || [];
      const isDup = Boolean(data.is_duplicate);
      headerTitle = `🧾 Receipt: #${escapeHtml(rcpt)}`;
      bodyHtml = `
        <div class="drawer-card" style="border-left: 4px solid ${isDup ? '#ef4444' : '#28a848'};">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <div>
              <h4 style="margin:0;">Receipt Validation &amp; Duplicate Audit</h4>
              <p style="margin:4px 0 0; font-size:12px; color:#5c6c7b;">
                ${isDup ? '<strong style="color:#ef4444;">⚠️ Duplicate Receipt:</strong> recorded on multiple visits.' : '✅ Unique Receipt: valid single transaction.'}
              </p>
            </div>
            <span class="badge-pill ${isDup ? 'pill-danger' : 'pill-success'}">
              ${isDup ? '⚠️ DUPLICATE' : '✅ UNIQUE'}
            </span>
          </div>
          <div class="drawer-meta-grid" style="margin-top:12px;">
            <div><strong>Receipt Number:</strong> ${escapeHtml(rcpt)}</div>
            <div><strong>Linked Visits Count:</strong> ${visits.length}</div>
            <div><strong>Total Value:</strong> <span style="color:#28a848; font-weight:700;">${formatMoney(data.total_amount)}</span></div>
          </div>
        </div>

        <div class="drawer-card">
          <h4>Visits Referencing Receipt #${escapeHtml(rcpt)}</h4>
          <div class="table-responsive">
            <table class="drawer-table">
              <thead>
                <tr>
                  <th>Visit ID</th>
                  <th>Date</th>
                  <th>Patient</th>
                  <th>Clinician</th>
                  <th>Payment</th>
                  <th>Amount</th>
                </tr>
              </thead>
              <tbody>
                ${visits.map(v => `
                  <tr>
                    <td>${makeChip('visit', v.id)}</td>
                    <td>${escapeHtml(v.visit_date)}</td>
                    <td>${makeChip('patient', v.patient_pin, v.patient_name || v.patient_pin)}</td>
                    <td>${makeChip('staff', v.doctor_id, v.doctor_name || v.doctor_id)}</td>
                    <td>${escapeHtml(v.payment_method)}</td>
                    <td style="font-weight:700;">${formatMoney(v.amount)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else if (entity_type === 'service') {
      const s = data.service;
      headerTitle = `🩺 Service: ${s.code} — ${escapeHtml(s.smart_name || s.name)}`;
      bodyHtml = `
        <div class="drawer-card">
          <h4>SGH 2026 Master Price List Tariff</h4>
          <div class="drawer-meta-grid">
            <div><strong>Service Code:</strong> ${s.code}</div>
            <div><strong>Category:</strong> ${escapeHtml(s.service_type)}</div>
            <div><strong>Cash Tariff 2026:</strong> <span style="color:#28a848; font-weight:700;">${formatMoney(s.cash_26)}</span></div>
            <div><strong>International Tariff:</strong> ${formatMoney(s.international_26)}</div>
            <div><strong>Package Type:</strong> ${escapeHtml(s.package_type || 'Single Visit')}</div>
            <div><strong>Included Visits:</strong> ${s.included_visits || 1}</div>
            <div><strong>Total Delivered Visits:</strong> ${data.total_visits || 0}</div>
            <div><strong>Total Requests:</strong> ${data.total_requests || 0}</div>
          </div>
        </div>

        <div class="drawer-card">
          <h4>Patients Receiving This Service (${(data.patients || []).length})</h4>
          ${(data.patients && data.patients.length) ? `
            <div class="table-responsive">
              <table class="drawer-table">
                <thead>
                  <tr>
                    <th>Patient</th>
                    <th>District</th>
                    <th>Visits</th>
                    <th>Last Visit</th>
                    <th>Total Spent</th>
                  </tr>
                </thead>
                <tbody>
                  ${data.patients.map(p => `
                    <tr>
                      <td>${makeChip('patient', p.pin, p.name || p.pin)}</td>
                      <td style="font-size:12px; color:#5c6c7b;">${escapeHtml(p.district || 'Alexandria')}</td>
                      <td style="font-weight:700; text-align:center;">${p.visits_count}</td>
                      <td style="font-size:12px;">${escapeHtml(p.last_visit_date || '—')}</td>
                      <td style="font-weight:700; color:#28a848;">${formatMoney(p.total_spent)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          ` : '<p style="font-size:12px; color:#5c6c7b; margin:0;">No completed patient visits recorded for this service code yet.</p>'}
        </div>

        <div class="drawer-card">
          <h4>Performing Medical Staff (${(data.performing_staff || []).length})</h4>
          <div style="display:flex; flex-wrap:wrap; gap:8px;">
            ${(data.performing_staff || []).map(st => makeChip('staff', st.id, `${st.name} (${st.position})`)).join('') || '—'}
          </div>
        </div>
      `;
    } else if (entity_type === 'request') {
      const req = data.request;
      headerTitle = `📥 Request #${escapeHtml(req.id)}`;
      const extraStaffIds = new Set((req.additional_staff_ids_list || []).map(String));
      const additionalStaffOptions = (state.staffMaster || []).map(s =>
        `<option value="${escapeHtml(s.id)}" ${extraStaffIds.has(String(s.id)) ? 'selected' : ''}>${escapeHtml(s.name)} (${escapeHtml(s.id)})</option>`
      ).join('');
      const allStaffChips = [
        req.assigned_staff_id ? makeChip('staff', req.assigned_staff_id, req.staff ? req.staff.name : req.assigned_staff_id) : '<span style="color:#ef4444;">Unassigned</span>',
        ...(req.additional_staff_list || []).map(st => makeChip('staff', st.id, st.name || st.id))
      ].join(' ');
      const channelOpts = ['Walk-in', 'Phone', 'WhatsApp', 'ER Referral', 'Inpatient Discharge', 'Portal']
        .map(c => `<option value="${c}" ${(req.channel || 'Walk-in') === c ? 'selected' : ''}>${c}</option>`).join('');
      const stOpts = ['physio', 'nursing', 'doctor', 'lab', 'radiology', 'emergency']
        .map(s => `<option value="${s}" ${req.service_type === s ? 'selected' : ''}>${s}</option>`).join('');
      const payOpts = ['Cash', 'Card', 'Insurance', 'Corporate', 'Credit']
        .map(p => `<option value="${p}" ${(req.payment_method || 'Cash') === p ? 'selected' : ''}>${p}</option>`).join('');

      bodyHtml = `
        <div class="drawer-card">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
            <h4>Request Intake Overview</h4>
            <div style="display:flex; align-items:center; gap:8px;">
              <button type="button" class="btn-sm btn-secondary" id="btnToggleReqEdit" onclick="window.toggleRequestDrawerEdit()" style="padding:4px 10px; font-size:12px; font-weight:600; cursor:pointer;">✏️ Edit Request</button>
              <span class="badge-pill pill-${req.status}">${escapeHtml(req.status.toUpperCase())}</span>
            </div>
          </div>
          <div id="drawerRequestReadView">
            <div class="drawer-meta-grid">
              <div><strong>Request ID:</strong> ${req.id}</div>
              <div><strong>Channel:</strong> ${escapeHtml(req.channel)}</div>
              <div><strong>Priority:</strong> ${req.priority === 'urgent' ? '🔴 Urgent' : '🟢 Routine'}</div>
              <div><strong>Patient:</strong> ${makeChip('patient', req.patient_pin, req.patient ? req.patient.name : req.patient_pin)}</div>
              <div><strong>Service Type:</strong> ${escapeHtml(req.service_type)}</div>
              <div><strong>Requested Date:</strong> ${escapeHtml(req.requested_at || '—')}</div>
              <div><strong>Assigned Staff:</strong> ${allStaffChips}</div>
              <div><strong>Scheduled Date:</strong> ${escapeHtml(req.scheduled_at || '—')}</div>
              <div><strong>Receipt Number:</strong> ${req.receipt_number ? makeChip('receipt', req.receipt_number) : '<span style="color:#ef4444;">Missing</span>'}</div>
              <div><strong>Payment Method:</strong> ${escapeHtml(req.payment_method || 'Cash')}</div>
              <div><strong>Total Amount:</strong> <span style="color:#28a848; font-weight:700;">${formatMoney(req.total_amount)}</span></div>
              <div><strong>Discount:</strong> ${req.discount_pct}% ${req.discount_reason ? `(${escapeHtml(req.discount_reason)})` : ''}</div>
            </div>
            ${req.notes ? `<div style="margin-top:10px; font-size:12px; background:#f5f9fc; padding:8px; border-radius:6px;"><strong>Notes:</strong> ${escapeHtml(req.notes)}</div>` : ''}
          </div>
          <form id="drawerRequestEditForm" style="display:none; margin-top:12px;" onsubmit="window.saveRequestDrawerEdit(event, '${escapeHtml(req.id)}')">
            <div class="drawer-meta-grid" style="gap:10px;">
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Channel</label><select id="editReqChannel" class="form-input" style="width:100%; padding:6px;">${channelOpts}</select></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Priority</label><select id="editReqPriority" class="form-input" style="width:100%; padding:6px;"><option value="routine" ${req.priority !== 'urgent' ? 'selected' : ''}>🟢 Routine</option><option value="urgent" ${req.priority === 'urgent' ? 'selected' : ''}>🔴 Urgent</option></select></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Service Type</label><select id="editReqServiceType" class="form-input" style="width:100%; padding:6px;">${stOpts}</select></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Requested Date</label><input type="date" id="editReqRequestedAt" class="form-input" style="width:100%; padding:6px;" value="${escapeHtml((req.requested_at || '').slice(0, 10))}" /></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Assigned Staff (Primary)</label><select id="editReqStaffId" class="form-input" style="width:100%; padding:6px;"><option value="">Unassigned</option>${(state.staffMaster || []).map(s => `<option value="${escapeHtml(s.id)}" ${String(req.assigned_staff_id || '') === String(s.id) ? 'selected' : ''}>${escapeHtml(s.name)} (${escapeHtml(s.id)})</option>`).join('')}</select></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Additional Staff (Ctrl+Click for multiple)</label><select id="editReqAdditionalStaff" multiple class="form-input" style="width:100%; padding:4px; min-height:68px;">${additionalStaffOptions}</select></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Scheduled Date</label><input type="date" id="editReqScheduledAt" class="form-input" style="width:100%; padding:6px;" value="${escapeHtml((req.scheduled_at || '').slice(0, 10))}" /></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Receipt Number</label><input type="text" id="editReqReceipt" class="form-input" style="width:100%; padding:6px;" value="${escapeHtml(req.receipt_number || '')}" placeholder="e.g. 175-WCS27566" /></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Payment Method</label><select id="editReqPayment" class="form-input" style="width:100%; padding:6px;">${payOpts}</select></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Total Amount (EGP)</label><input type="number" step="0.01" id="editReqAmount" class="form-input" style="width:100%; padding:6px;" value="${Number(req.total_amount || 0)}" /></div>
              <div><label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Discount (%)</label><input type="number" step="0.1" min="0" max="100" id="editReqDiscountPct" class="form-input" style="width:100%; padding:6px;" value="${Number(req.discount_pct || 0)}" /></div>
            </div>
            <div style="margin-top:10px;">
              <label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Discount Reason</label>
              <input type="text" id="editReqDiscountReason" class="form-input" style="width:100%; padding:6px;" value="${escapeHtml(req.discount_reason || '')}" />
            </div>
            <div style="margin-top:10px;">
              <label style="font-size:11px; font-weight:700; display:block; margin-bottom:3px;">Notes</label>
              <textarea id="editReqNotes" class="form-input" rows="2" style="width:100%; padding:6px;">${escapeHtml(req.notes || '')}</textarea>
            </div>
            <div style="display:flex; gap:8px; margin-top:12px;">
              <button type="submit" class="btn-primary" style="flex:1; padding:8px 14px; font-weight:700; border-radius:6px; cursor:pointer;">💾 Save Changes</button>
              <button type="button" class="btn-secondary" onclick="window.toggleRequestDrawerEdit()" style="padding:8px 14px; font-weight:600; border-radius:6px; cursor:pointer;">Cancel</button>
            </div>
          </form>
        </div>

        <div class="drawer-card">
          <h4>Pre-List Service Lines (${(req.items || []).length} items)</h4>
          <table class="drawer-table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Procedure Name</th>
                <th>Qty</th>
                <th>Unit Price</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              ${(req.items || []).map(it => `
                <tr>
                  <td>${makeChip('service', it.service_code)}</td>
                  <td>${escapeHtml(it.service_name)}</td>
                  <td>${it.qty}</td>
                  <td>${formatMoney(it.unit_price)}</td>
                  <td style="font-weight:700;">${formatMoney(it.line_total)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>

        ${req.package_id ? (() => {
          const pkgSibs = req.package_siblings || [];
          const pkgDone = pkgSibs.length;
          const pkgTot = Math.max(pkgDone, Number(req.package_total_sessions || 1));
          const pkgRem = Math.max(0, pkgTot - pkgDone);
          const remBadge = pkgRem > 0
            ? `<span style="background:#fef3c7; color:#92400e; border:1px solid #fcd34d; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:800; margin-left:6px;">${pkgRem} Remaining</span>`
            : `<span style="background:#dcfce7; color:#166534; border:1px solid #86efac; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:800; margin-left:6px;">Complete ✓</span>`;
          return `
          <div class="drawer-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
              <h4>📦 Linked Package Visits (${pkgDone} / ${pkgTot}) ${remBadge}</h4>
              <span style="font-size:11px; color:#5c6b77;">Package: <code>${escapeHtml(req.package_id)}</code> • Full Package: <strong>${formatMoney(req.package_total_amount || 0)}</strong></span>
            </div>
            <div style="display:flex; flex-wrap:wrap; gap:6px; margin-top:8px;">
              ${pkgSibs.map(sib => `
                <button type="button" onclick="window.openUniversalDetailDrawer('request', '${escapeHtml(sib.id)}')" style="padding:4px 8px; border-radius:6px; font-size:11px; cursor:pointer; border:1px solid ${sib.id === req.id ? '#10a0d8' : '#cbd5e1'}; background:${sib.id === req.id ? '#e0f2fe' : '#f8fafc'}; color:${sib.id === req.id ? '#0369a1' : '#1e293b'}; font-weight:${sib.id === req.id ? '700' : '600'};">
                  #${sib.package_seq}/${sib.package_total_sessions} • ${escapeHtml(sib.scheduled_at || '—')} (${formatMoney(sib.total_amount)})
                </button>
              `).join('')}
            </div>
          </div>
        `;
        })() : ''}

        <div class="drawer-card">
          <h4>Lifecycle Timeline Audit (${(req.events || []).length} events)</h4>
          <div class="timeline-container">
            ${(req.events || []).map(ev => `
              <div class="timeline-item">
                <div class="timeline-dot"></div>
                <div class="timeline-content">
                  <div style="display:flex; justify-content:space-between; font-size:11px; color:#5c6c7b;">
                    <strong>${escapeHtml(ev.event_type.toUpperCase())} ${ev.to_status ? `→ ${ev.to_status.toUpperCase()}` : ''}</strong>
                    <span>${escapeHtml(ev.created_str)}</span>
                  </div>
                  <div style="font-size:12px; margin-top:2px;">${escapeHtml(ev.user_note)}</div>
                </div>
              </div>
            `).join('')}
          </div>
        </div>

        <div style="margin-top:16px;">
          <button type="button" class="btn-danger" onclick="window.deleteRequestRecord('${req.id}')" style="width:100%; padding:10px 16px; font-weight:700; border-radius:8px; display:flex; align-items:center; justify-content:center; gap:8px; cursor:pointer; background:#dc2626; color:#ffffff; border:none;">
            🗑️ Delete Request Record
          </button>
        </div>
      `;
    } else if (entity_type === 'visit') {
      const v = data.visit;
      const addStaff = Array.isArray(data.additional_staff) ? data.additional_staff : [];
      const sameDayVisits = Array.isArray(data.same_day_visits) ? data.same_day_visits : [];
      const seenStaffIds = new Set(addStaff.map(s => String(s.id || '').trim()));
      const extraChips = [];
      addStaff.forEach(s => {
        extraChips.push(makeChip('staff', s.id, s.name || s.id));
      });
      sameDayVisits.forEach(sv => {
        const sid = String(sv.doctor_id || '').trim();
        if (sid && !seenStaffIds.has(sid)) {
          seenStaffIds.add(sid);
          extraChips.push(`${makeChip('staff', sv.doctor_id, sv.doctor_name || sv.doctor_id)} ${makeChip('visit', sv.id, `#${sv.id}`)}`);
        }
      });
      const coPerformersHtml = extraChips.length > 0
        ? `<div style="display:flex; align-items:center; flex-wrap:wrap; gap:6px; margin-top:4px;">${extraChips.join('')}</div>`
        : '';
      headerTitle = `🗓️ Clinical Visit #${escapeHtml(v.id)}`;
      bodyHtml = `
        <div class="drawer-card">
          <h4>Visit Record Details</h4>
          <div class="drawer-meta-grid">
            <div><strong>Visit ID:</strong> #${v.id}</div>
            <div><strong>Visit Date:</strong> ${escapeHtml(v.visit_date)}</div>
            <div><strong>Service:</strong> ${escapeHtml(v.service_name || v.service_type)}</div>
            <div><strong>Service Code:</strong> ${makeChip('service', v.service_code)}</div>
            <div><strong>Patient:</strong> ${makeChip('patient', v.patient_pin, data.patient ? data.patient.name : v.patient_pin)}</div>
            <div><strong>Attending Clinician:</strong> ${makeChip('staff', v.doctor_id, data.staff ? data.staff.name : v.doctor_id)}</div>
            ${extraChips.length > 0 ? `<div><strong>${extraChips.length === 1 ? 'Second Performer:' : 'Additional Performers:'}</strong>${coPerformersHtml}</div>` : ''}
            <div><strong>Receipt Number:</strong> ${makeChip('receipt', v.receipt_number)}</div>
            <div><strong>Payment Method:</strong> ${escapeHtml(v.payment_method)}</div>
            <div><strong>Amount:</strong> <span style="color:#28a848; font-weight:700;">${formatMoney(v.amount)}</span></div>
            <div><strong>Duty Status:</strong> ${escapeHtml(v.duty_status || 'Completed')}</div>
            <div><strong>Linked Request:</strong> ${v.request_id ? makeChip('request', v.request_id) : '—'}</div>
          </div>
          ${v.notes ? `<div style="margin-top:10px; font-size:12px; background:#f5f9fc; padding:8px; border-radius:6px;"><strong>Clinical Notes:</strong> ${escapeHtml(v.notes)}</div>` : ''}
        </div>

        <div style="margin-top:16px; display:flex; gap:10px; align-items:center;">
          <button type="button" onclick="window.closeUniversalDetailDrawer(); if(typeof openEditVisitModal==='function') openEditVisitModal(${v.id});" style="flex:1; padding:10px 16px; font-weight:700; border-radius:8px; display:flex; align-items:center; justify-content:center; gap:8px; cursor:pointer; background:#0c78a6; color:#ffffff; border:none;">
            ✏️ Edit Visit Record
          </button>
          <button type="button" class="btn-danger" onclick="window.deleteVisitRecord('${v.id}')" style="padding:10px 14px; font-weight:700; border-radius:8px; display:flex; align-items:center; justify-content:center; gap:6px; cursor:pointer; background:#fff1f2; color:#dc2626; border:1px solid #fecdd3;">
            🗑️ Delete
          </button>
        </div>
      `;
    }

    drawer.innerHTML = `
      <div class="drawer-header">
        <h3>${headerTitle}</h3>
        <button type="button" class="drawer-close-btn" onclick="window.closeUniversalDetailDrawer()">&times;</button>
      </div>
      <div class="drawer-body">
        ${bodyHtml}
      </div>
    `;
  }

  /* ==========================================================================
   * 6. EXPANDED DASHBOARD ANALYTICS
   * ========================================================================== */

  async function renderExpandedDashboardAnalytics() {
    const dashboardContainer = document.getElementById('mode-view-physio_dashboard');
    if (!dashboardContainer) return;

    let analyticsWidget = document.getElementById('requestAnalyticsDashboardSection');
    if (!analyticsWidget) {
      analyticsWidget = document.createElement('div');
      analyticsWidget.id = 'requestAnalyticsDashboardSection';
      analyticsWidget.className = 'dashboard-analytics-section';
      dashboardContainer.insertBefore(analyticsWidget, dashboardContainer.firstChild);
    }

    try {
      const res = await fetch('/api/requests/analytics');
      const data = await res.json();
      if (data.status !== 'success') return;

      const f = data.funnel || {};
      const fin = data.financials || {};
      const aging = data.backlog_aging || {};
      const pareto = data.not_done_pareto || [];
      window._lastAnalyticsData = data;

      const clickHint = 'cursor:pointer; transition:transform 0.12s ease, box-shadow 0.12s ease;';
      analyticsWidget.innerHTML = `
        <div class="analytics-card-grid">
          <!-- Card 1: Request Funnel & Conversion -->
          <div class="dash-card">
            <div class="dash-card-header">
              <h4><span>📈</span> Request Intake-to-Completion Funnel</h4>
              <span class="badge-pill pill-primary">Conversion: <strong>${f.conversion_rate}%</strong></span>
            </div>
            <div class="funnel-bars-container">
              <div class="funnel-step" style="${clickHint}" onclick="window.openAnalyticsDrilldown('funnel', 'all')" title="Click to inspect all requests">
                <span class="funnel-lbl">Total Requests:</span>
                <div class="funnel-bar-bg"><div class="funnel-bar-fill" style="width:100%; background:#0284c7;"></div></div>
                <span class="funnel-val">${f.total}</span>
              </div>
              <div class="funnel-step" style="${clickHint}" onclick="window.openAnalyticsDrilldown('funnel', 'arranging')" title="Click to inspect arranging backlog">
                <span class="funnel-lbl">Arranging Backlog:</span>
                <div class="funnel-bar-bg"><div class="funnel-bar-fill" style="width:${f.total ? Math.round(f.arranging/f.total*100) : 0}%; background:#f59e0b;"></div></div>
                <span class="funnel-val">${f.arranging}</span>
              </div>
              <div class="funnel-step" style="${clickHint}" onclick="window.openAnalyticsDrilldown('funnel', 'done')" title="Click to inspect completed requests">
                <span class="funnel-lbl">Completed Done:</span>
                <div class="funnel-bar-bg"><div class="funnel-bar-fill" style="width:${f.total ? Math.round(f.done/f.total*100) : 0}%; background:#28a848;"></div></div>
                <span class="funnel-val" style="color:#28a848; font-weight:700;">${f.done}</span>
              </div>
              <div class="funnel-step" style="${clickHint}" onclick="window.openAnalyticsDrilldown('funnel', 'not_done')" title="Click to inspect Not-Done requests">
                <span class="funnel-lbl">Not Done / Lost:</span>
                <div class="funnel-bar-bg"><div class="funnel-bar-fill" style="width:${f.total ? Math.round(f.not_done/f.total*100) : 0}%; background:#ef4444;"></div></div>
                <span class="funnel-val" style="color:#ef4444; font-weight:700;">${f.not_done}</span>
              </div>
            </div>
          </div>

          <!-- Card 2: Financial Pipeline Tracking -->
          <div class="dash-card">
            <div class="dash-card-header">
              <h4><span>💰</span> Home Care Revenue Pipeline</h4>
              <span class="badge-pill pill-success">EGP Tariff 2026</span>
            </div>
            <div class="revenue-tri-grid">
              <div class="rev-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('revenue', 'booked')" title="Click to inspect booked requests by tariff">
                <span class="rev-tile-lbl">Booked Tariff</span>
                <span class="rev-tile-val" style="color:#0284c7;">${formatMoney(fin.booked_egp)}</span>
              </div>
              <div class="rev-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('revenue', 'collected')" title="Click to inspect collected &amp; done requests">
                <span class="rev-tile-lbl">Collected &amp; Done</span>
                <span class="rev-tile-val" style="color:#28a848;">${formatMoney(fin.collected_egp)}</span>
              </div>
              <div class="rev-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('revenue', 'lost')" title="Click to inspect lost Not-Done revenue">
                <span class="rev-tile-lbl">Lost to Not-Done</span>
                <span class="rev-tile-val" style="color:#ef4444;">${formatMoney(fin.lost_egp)}</span>
              </div>
            </div>
          </div>

          <!-- Card 3: Backlog Aging Tracker -->
          <div class="dash-card">
            <div class="dash-card-header">
              <h4><span>⏳</span> Backlog Aging (Arranging Requests)</h4>
              <span class="badge-pill pill-secondary">SLA Tracking</span>
            </div>
            <div class="aging-tiles-row">
              <div class="aging-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('aging', 'under_4h')" title="Click to view &lt; 4 Hours requests">
                <span class="aging-time">&lt; 4 Hours</span>
                <span class="aging-count">${aging.under_4h ? aging.under_4h.count : 0}</span>
                <span class="aging-meta">🟢 On Track</span>
              </div>
              <div class="aging-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('aging', '4_to_24h')" title="Click to view 4 - 24 Hours requests">
                <span class="aging-time">4 - 24 Hours</span>
                <span class="aging-count">${aging['4_to_24h'] ? aging['4_to_24h'].count : 0}</span>
                <span class="aging-meta">🟡 Attention</span>
              </div>
              <div class="aging-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('aging', '1_to_3d')" title="Click to view 1 - 3 Days requests">
                <span class="aging-time">1 - 3 Days</span>
                <span class="aging-count">${aging['1_to_3d'] ? aging['1_to_3d'].count : 0}</span>
                <span class="aging-meta">🟠 Delayed</span>
              </div>
              <div class="aging-tile" style="${clickHint}" onclick="window.openAnalyticsDrilldown('aging', 'over_3d')" title="Click to view &gt; 3 Days critical requests">
                <span class="aging-time">&gt; 3 Days</span>
                <span class="aging-count" style="color:#ef4444;">${aging.over_3d ? aging.over_3d.count : 0}</span>
                <span class="aging-meta" style="color:#ef4444;">🔴 Critical</span>
              </div>
            </div>
          </div>

          <!-- Card 4: Not-Done Pareto Analysis -->
          <div class="dash-card">
            <div class="dash-card-header">
              <h4><span>📊</span> Not-Done Pareto Root Causes</h4>
              <span class="badge-pill pill-danger">${pareto.length} Failure Categories</span>
            </div>
            <div class="pareto-list" style="max-height:160px; overflow-y:auto;">
              ${pareto.length ? pareto.map(p => `
                <div class="pareto-item" style="${clickHint} padding:4px 6px; border-radius:6px;" onclick="window.openAnalyticsDrilldown('pareto', '${escapeHtml(p.reason).replace(/'/g, "\\'")}', '${escapeHtml(p.stage || '').replace(/'/g, "\\'")}')" title="Click to inspect requests with this root cause">
                  <div style="display:flex; justify-content:space-between; font-size:12px;">
                    <span><strong>${escapeHtml(p.reason)}</strong> <em style="font-size:10px; color:#5c6c7b;">(${p.category} • ${p.stage})</em></span>
                    <span><strong>${p.count}</strong> (${p.percentage}%)</span>
                  </div>
                  <div class="pareto-bar-bg">
                    <div class="pareto-bar-fill" style="width:${p.percentage}%;"></div>
                  </div>
                </div>
              `).join('') : '<p style="color:#5c6c7b; font-size:12px; padding:16px;">Zero failure events recorded.</p>'}
            </div>
          </div>
        </div>
      `;
    } catch (e) {
      console.error('Error rendering expanded dashboard analytics:', e);
    }
  }

  let _drilldownItems = [];
  let _drilldownTitle = '';
  let _drilldownTargetTab = '';

  window.openAnalyticsDrilldown = async function (kind, param1, param2) {
    if (!state.requests || state.requests.length === 0) {
      await loadRequests();
    }
    const all = state.requests || [];
    let filtered = [];
    let title = 'Analytics Drill-Down';
    let targetTab = '';

    if (kind === 'funnel') {
      if (param1 === 'all') {
        title = '📈 All Home Care Requests';
        filtered = all;
        targetTab = 'requests';
      } else if (param1 === 'arranging') {
        title = '🗓️ Arranging Backlog Requests';
        filtered = all.filter(r => r.status === 'arranging');
        targetTab = 'arrangement';
      } else if (param1 === 'done') {
        title = '✅ Completed Done Requests';
        filtered = all.filter(r => r.status === 'done');
        targetTab = 'physio_home';
      } else if (param1 === 'not_done') {
        title = '❌ Not-Done / Lost Requests';
        filtered = all.filter(r => r.status === 'not_done');
        targetTab = 'not_done';
      }
    } else if (kind === 'revenue') {
      if (param1 === 'booked') {
        title = '💰 Booked Tariff Pipeline';
        filtered = all.filter(r => r.status === 'arranging' || r.status === 'done').sort((a, b) => Number(b.total_amount || 0) - Number(a.total_amount || 0));
        targetTab = 'arrangement';
      } else if (param1 === 'collected') {
        title = '💵 Collected & Done Requests';
        filtered = all.filter(r => r.status === 'done').sort((a, b) => Number(b.total_amount || 0) - Number(a.total_amount || 0));
        targetTab = 'physio_home';
      } else if (param1 === 'lost') {
        title = '📉 Lost to Not-Done Revenue';
        filtered = all.filter(r => r.status === 'not_done').sort((a, b) => Number(b.total_amount || 0) - Number(a.total_amount || 0));
        targetTab = 'not_done';
      }
    } else if (kind === 'aging') {
      const labels = {
        under_4h: '⏳ Backlog Aging: < 4 Hours (On Track)',
        '4_to_24h': '⏳ Backlog Aging: 4 – 24 Hours (Attention)',
        '1_to_3d': '⏳ Backlog Aging: 1 – 3 Days (Delayed)',
        over_3d: '🔴 Backlog Aging: > 3 Days (Critical)'
      };
      title = labels[param1] || '⏳ Backlog Aging';
      const bucket = window._lastAnalyticsData?.backlog_aging?.[param1];
      const idSet = new Set(bucket?.ids || []);
      filtered = all.filter(r => idSet.has(String(r.id)));
      targetTab = 'arrangement';
    } else if (kind === 'pareto') {
      title = `📊 Not-Done Root Cause: ${param1}${param2 ? ` (${param2})` : ''}`;
      filtered = all.filter(r =>
        r.status === 'not_done' &&
        String(r.not_done_reason || '').trim() === String(param1 || '').trim() &&
        (!param2 || String(r.not_done_stage || '').trim() === String(param2 || '').trim())
      );
      targetTab = 'not_done';
    }

    _drilldownItems = filtered;
    _drilldownTitle = title;
    _drilldownTargetTab = targetTab;

    let modal = document.getElementById('analyticsDrilldownModal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'analyticsDrilldownModal';
      modal.className = 'version-modal';
      modal.style.display = 'none';
      modal.innerHTML = `
        <div class="version-box" style="max-width:900px; width:95%; max-height:86vh; display:flex; flex-direction:column;">
          <div class="version-box-header">
            <div>
              <h3 id="drilldownModalTitle" style="font-size:15px; font-weight:800; color:var(--text); margin:0;"></h3>
              <p id="drilldownModalSub" style="font-size:11.5px; color:var(--muted); margin:2px 0 0 0;"></p>
            </div>
            <div style="display:flex; align-items:center; gap:8px;">
              <button type="button" id="drilldownJumpBtn" class="secondary" style="font-size:11.5px; padding:5px 10px; font-weight:700;"></button>
              <button type="button" class="icon-btn" onclick="window.closeAnalyticsDrilldown()" aria-label="Close">✕</button>
            </div>
          </div>
          <div style="padding:12px 16px; border-bottom:1px solid var(--border); background:#f8fafc;">
            <input type="text" id="drilldownSearchInput" oninput="window.renderAnalyticsDrilldownRows()" placeholder="🔍 Filter by Request ID, Patient, Service, Phone, or Notes..." class="physio-input" style="width:100%;" />
          </div>
          <div style="padding:12px 16px; overflow-y:auto; flex:1;">
            <table class="drawer-table" style="width:100%;">
              <thead>
                <tr>
                  <th>Request</th>
                  <th>Date</th>
                  <th>Patient</th>
                  <th>Service</th>
                  <th>Status</th>
                  <th>Amount</th>
                  <th>Details / Reason</th>
                </tr>
              </thead>
              <tbody id="drilldownTableBody"></tbody>
            </table>
          </div>
        </div>
      `;
      modal.addEventListener('click', (e) => {
        if (e.target === modal) window.closeAnalyticsDrilldown();
      });
      document.body.appendChild(modal);
    }

    document.getElementById('drilldownSearchInput').value = '';
    const jumpBtn = document.getElementById('drilldownJumpBtn');
    const tabLabels = {
      requests: 'Open Requests Received →',
      arrangement: 'Open Ongoing Arrangement →',
      not_done: 'Open Not Done Sheet →',
      physio_home: 'Open Service Sheets →'
    };
    if (targetTab && typeof window.switchMode === 'function') {
      jumpBtn.style.display = 'inline-flex';
      jumpBtn.textContent = tabLabels[targetTab] || 'Open Tab →';
      jumpBtn.onclick = () => {
        window.closeAnalyticsDrilldown();
        window.switchMode(targetTab);
      };
    } else {
      jumpBtn.style.display = 'none';
    }

    window.renderAnalyticsDrilldownRows();
    modal.style.display = 'flex';
  };

  window.renderAnalyticsDrilldownRows = function () {
    const q = (document.getElementById('drilldownSearchInput')?.value || '').trim().toLowerCase();
    const rows = _drilldownItems.filter(r => {
      if (!q) return true;
      const hay = `${r.id} ${r.patient_pin} ${r.patient_name || ''} ${r.caller_name || ''} ${r.caller_phone || ''} ${r.service_type || ''} ${r.status || ''} ${r.not_done_reason || ''} ${r.notes || ''}`.toLowerCase();
      return hay.includes(q);
    });
    const totalAmt = rows.reduce((acc, r) => acc + Number(r.total_amount || 0), 0);
    document.getElementById('drilldownModalTitle').textContent = _drilldownTitle;
    document.getElementById('drilldownModalSub').textContent = `${rows.length} record(s) • Total Tariff: ${formatMoney(totalAmt)}`;

    const tbody = document.getElementById('drilldownTableBody');
    if (!tbody) return;
    if (rows.length === 0) {
      tbody.innerHTML = '<tr><td colspan="7" style="text-align:center; padding:24px; color:#5c6c7b;">No matching records in this category.</td></tr>';
      return;
    }
    tbody.innerHTML = rows.slice(0, 250).map(r => `
      <tr>
        <td>${makeChip('request', r.id)}</td>
        <td style="white-space:nowrap; font-size:11.5px;">${escapeHtml(r.requested_at || r.received_at || '—')}</td>
        <td>${makeChip('patient', r.patient_pin, r.patient_name || r.caller_name || r.patient_pin)}</td>
        <td style="font-size:11.5px;">${escapeHtml(r.service_type || '—')}</td>
        <td><span class="badge-pill">${escapeHtml(r.status)}</span></td>
        <td style="font-weight:700; white-space:nowrap;">${formatMoney(r.total_amount)}</td>
        <td style="font-size:11.5px; color:#475569; max-width:260px;">${escapeHtml(r.not_done_reason ? `${r.not_done_reason}${r.not_done_note ? ' — ' + r.not_done_note : ''}` : (r.notes || '—'))}</td>
      </tr>
    `).join('');
  };

  window.closeAnalyticsDrilldown = function () {
    const modal = document.getElementById('analyticsDrilldownModal');
    if (modal) modal.style.display = 'none';
  };

  /* ==========================================================================
   * 7. EVENT HANDLERS & USER INTERACTIONS
   * ========================================================================== */

  function selectServiceTypeIntake(serviceType) {
    state.selectedServiceType = serviceType;
    state.selectedServices.clear();
    loadPrelist(serviceType).then(() => {
      renderRequestsReceivedView();
    });
  }

  function handlePatientSelected(pin) {
    const cleanPin = String(pin).trim();
    const pat = state.patientsList.find(p => p.pin === cleanPin);
    const badge = document.getElementById('selectedPatientBadge');
    if (badge) {
      if (pat) {
        badge.style.display = 'block';
        badge.innerHTML = `👤 <strong>${escapeHtml(pat.name)}</strong> • ${escapeHtml(pat.phone || 'No phone')} • District: <strong>${escapeHtml(pat.district || 'Alexandria')}</strong> • Sessions Target: ${pat.target_sessions || 0}`;
      } else {
        badge.style.display = 'none';
      }
    }
  }

  function togglePrelistService(code, isChecked) {
    if (isChecked) {
      const item = state.prelist.starred.find(s => s.code === code) || state.prelist.all_services.find(s => s.code === code);
      if (item) {
        state.selectedServices.set(code, {
          code: item.code,
          name: item.smart_name || item.name,
          unit_price: Number(item.cash_26) || 0,
          qty: 1
        });
      }
    } else {
      state.selectedServices.delete(code);
    }
    calculateVisitAmount();
    renderRequestsReceivedView();
  }

  function updatePrelistServiceQty(code, qty) {
    const q = Math.max(1, parseInt(qty, 10) || 1);
    if (state.selectedServices.has(code)) {
      state.selectedServices.get(code).qty = q;
    }
    calculateVisitAmount();
  }

  function applyPrelistBundle(bundleName) {
    const bundle = state.prelist.bundles.find(b => b.bundle_name === bundleName);
    if (!bundle) return;
    state.selectedServices.clear();
    for (const it of bundle.items) {
      state.selectedServices.set(it.service_code, {
        code: it.service_code,
        name: it.service_name,
        unit_price: Number(it.unit_price) || 0,
        qty: Number(it.qty) || 1
      });
    }
    calculateVisitAmount();
    renderRequestsReceivedView();
    notify(`Applied bundle: "${bundleName}"`, 'success');
  }

  function addExtraCatalogService() {
    const sel = document.getElementById('extraCatalogSelect');
    if (!sel || !sel.value) return;
    const code = sel.value;
    const item = state.prelist.all_services.find(s => s.code === code);
    if (item) {
      state.selectedServices.set(code, {
        code: item.code,
        name: item.smart_name || item.name,
        unit_price: Number(item.cash_26) || 0,
        qty: 1
      });
      calculateVisitAmount();
      renderRequestsReceivedView();
      notify(`Added procedure ${code}`, 'info');
    }
  }

  function handleDiscountChange(val) {
    state.discountPct = Math.max(0, Math.min(100, parseFloat(val) || 0));
    calculateVisitAmount();
  }

  function handleDiscountReasonChange(val) {
    state.discountReason = String(val || '').trim();
  }

  function calculateVisitAmount() {
    let subtotal = 0;
    for (const it of state.selectedServices.values()) {
      subtotal += (it.unit_price * it.qty);
    }

    const discountAmount = subtotal * (state.discountPct / 100);
    const total = Math.max(0, subtotal - discountAmount);

    const subEl = document.getElementById('calcSubtotal');
    const discEl = document.getElementById('calcDiscountAmount');
    const totBadge = document.getElementById('calcTotalBadge');

    if (subEl) subEl.textContent = formatMoney(subtotal);
    if (discEl) discEl.textContent = `- ${formatMoney(discountAmount)}`;
    if (totBadge) totBadge.textContent = formatMoney(total);

    return { subtotal, discountAmount, total };
  }

  async function handleRequestFormSubmit(event) {
    event.preventDefault();

    const patientPin = (document.getElementById('reqPatientInput')?.value || '').trim();
    if (!patientPin) {
      notify('Patient PIN is required.', 'error');
      return;
    }

    if (state.discountPct > 0 && !state.discountReason) {
      notify('Please provide a reason for the discount.', 'error');
      document.getElementById('reqDiscountReason')?.focus();
      return;
    }

    const channel = document.getElementById('reqChannel')?.value || 'Call Center';
    const priority = document.querySelector('input[name="reqPriority"]:checked')?.value || 'routine';
    const callerName = document.getElementById('reqCallerName')?.value || '';
    const callerPhone = document.getElementById('reqCallerPhone')?.value || '';
    const requestedDate = document.getElementById('reqDate')?.value || '';
    const requestedTime = document.getElementById('reqTime')?.value || '';
    const notes = document.getElementById('reqNotes')?.value || '';

    const { total } = calculateVisitAmount();

    const items = Array.from(state.selectedServices.values()).map(it => ({
      service_code: it.code,
      service_name: it.name,
      qty: it.qty,
      unit_price: it.unit_price
    }));

    const payload = {
      patient_pin: patientPin,
      channel: channel,
      priority: priority,
      caller_name: callerName,
      caller_phone: callerPhone,
      service_type: state.selectedServiceType,
      requested_at: `${requestedDate} ${requestedTime}`.trim(),
      notes: notes,
      status: 'arranging', // Submitted directly to Ongoing Arrangement
      items: items,
      discount_pct: state.discountPct,
      discount_reason: state.discountReason,
      total_amount: total
    };

    try {
      const res = await fetch('/api/requests', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.status === 'success') {
        notify(`Request #${data.request.id} created and transferred to Ongoing Arrangement!`, 'success');
        resetIntakeForm();
        await loadRequests();
        renderRequestsReceivedView();
        // Prompt user or switch mode
        if (typeof window.switchMode === 'function') {
          window.switchMode('arrangement');
        }
      } else {
        notify(data.message || 'Error creating request', 'error');
      }
    } catch (err) {
      notify(`Submission failed: ${err.message}`, 'error');
    }
  }

  function resetIntakeForm() {
    state.selectedServices.clear();
    state.discountPct = 0;
    state.discountReason = '';
    const form = document.getElementById('newRequestForm');
    if (form) form.reset();
    const badge = document.getElementById('selectedPatientBadge');
    if (badge) badge.style.display = 'none';
    calculateVisitAmount();
    renderRequestsReceivedView();
  }

  /* Quick Actions & Inline Updates in Ongoing Arrangement */

  async function quickTransferToArrangement(reqId) {
    try {
      const res = await fetch(`/api/requests/${reqId}/transition`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ to_status: 'arranging' })
      });
      const data = await res.json();
      if (data.status === 'success') {
        notify(`Request #${reqId} transferred to Ongoing Arrangement!`, 'success');
        await loadRequests();
        renderRequestsReceivedView();
      }
    } catch (e) {
      notify(`Transfer failed: ${e.message}`, 'error');
    }
  }

  function handleInlineStaffChange(reqId, staffId) {
    const req = state.requests.find(r => r.id === reqId);
    if (req) req.assigned_staff_id = staffId;
  }

  function handleInlineDateChange(reqId, val) {
    const req = state.requests.find(r => r.id === reqId);
    if (req) req.scheduled_at = val;
  }

  function handleInlineReceiptChange(reqId, val) {
    const req = state.requests.find(r => r.id === reqId);
    if (req) {
      req.receipt_number = val;
      // live check if duplicate receipt exists
      fetch(`/api/visits/duplicate-receipt-check?receipt_number=${encodeURIComponent(val)}&exclude_id=${req.visit_id || 0}`)
        .then(r => r.json())
        .then(d => {
          req.is_duplicate_receipt = Boolean(d.is_duplicate);
          const row = document.getElementById(`arrRow-${reqId}`);
          if (row) {
            renderOngoingArrangementView();
          }
        });
    }
  }

  function handleInlinePayChange(reqId, val) {
    const req = state.requests.find(r => r.id === reqId);
    if (req) req.payment_method = val;
  }

  async function completeAndMarkDone(reqId) {
    const staffId = document.getElementById(`staffSelect-${reqId}`)?.value || '';
    const schedDate = document.getElementById(`dateInput-${reqId}`)?.value || '';
    const receiptNum = document.getElementById(`rcptInput-${reqId}`)?.value || '';
    const payMethod = document.getElementById(`paySelect-${reqId}`)?.value || 'Cash';

    if (!staffId || staffId === '0' || staffId.includes('UNASSIGNED') || staffId.includes('PENDING')) {
      notify('Staff member must be assigned before marking a visit as Done.', 'error');
      document.getElementById(`staffSelect-${reqId}`)?.focus();
      return;
    }

    if (!schedDate) {
      notify('Scheduled date is mandatory before marking a visit as Done.', 'error');
      document.getElementById(`dateInput-${reqId}`)?.focus();
      return;
    }

    if (!receiptNum.trim()) {
      notify('Receipt number is mandatory to mark Done.', 'error');
      document.getElementById(`rcptInput-${reqId}`)?.focus();
      return;
    }

    const payload = {
      to_status: 'done',
      assigned_staff_id: staffId,
      scheduled_at: schedDate,
      receipt_number: receiptNum.trim(),
      payment_method: payMethod
    };

    try {
      const res = await fetch(`/api/requests/${reqId}/transition`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.status === 'success') {
        if (data.request && data.request.duplicate_receipt_warning) {
          notify(`Marked Done! ⚠️ Note: ${data.request.duplicate_receipt_warning}`, 'info');
        } else {
          notify(`Visit completed and transferred to Service Sheet!`, 'success');
        }
        await loadRequests();
        renderOngoingArrangementView();
      } else {
        notify(data.message || 'Validation error marking visit Done', 'error');
      }
    } catch (e) {
      notify(`Operation failed: ${e.message}`, 'error');
    }
  }

  async function confirmAllCompleteLegacyRows() {
    if (!confirm('Confirm all legacy rows that already have complete staff, date, and receipt? This will mark them Done in one click.')) {
      return;
    }

    try {
      const res = await fetch('/api/requests/confirm-complete-legacy', { method: 'POST' });
      const data = await res.json();
      if (data.status === 'success') {
        notify(`Confirmed ${data.confirmed_count} complete legacy visits!`, 'success');
        await loadRequests();
        renderOngoingArrangementView();
      } else {
        notify(data.message || 'Error executing bulk confirmation', 'error');
      }
    } catch (e) {
      notify(`Bulk action failed: ${e.message}`, 'error');
    }
  }

  /* Not Done Modals & Handlers */

  function promptIntakeNotDone() {
    promptNotDoneModal('', 'intake');
  }

  function promptRowNotDone(reqId, stage = 'arrangement') {
    promptNotDoneModal(reqId, stage);
  }

  function promptNotDoneModal(reqId, stage) {
    let modal = document.getElementById('notDoneModal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'notDoneModal';
      modal.className = 'custom-modal';
      document.body.appendChild(modal);
    }

    modal.innerHTML = `
      <div class="modal-dialog">
        <div class="modal-header" style="background:#fef2f2; border-bottom:1px solid #fee2e2;">
          <h3 style="color:#991b1b; margin:0;">✖ Mark Request as Not Done</h3>
          <button type="button" class="modal-close" onclick="window.closeNotDoneModal()">&times;</button>
        </div>
        <div class="modal-body" style="padding:16px;">
          <p style="font-size:13px; color:#5c6c7b; margin-top:0;">
            Please select the mandatory reason why this visit cannot be fulfilled (${stage.toUpperCase()} stage):
          </p>
          <div class="form-group">
            <label>Select Failure Reason <span class="req-star">*</span></label>
            <select id="modalNotDoneReasonSelect" class="form-select" style="font-size:13px;" required>
              <option value="">— Select categorized reason —</option>
              ${renderNotDoneReasonOptions()}
            </select>
          </div>
          <div class="form-group" style="margin-top:12px;">
            <label>Detailed Note / Incident Explanation</label>
            <textarea id="modalNotDoneNote" class="form-textarea" rows="3" placeholder="Provide any additional clinical or operational details..."></textarea>
          </div>
        </div>
        <div class="modal-footer" style="padding:12px 16px; background:#f9fafb; display:flex; justify-content:flex-end; gap:8px;">
          <button type="button" class="btn-secondary" onclick="window.closeNotDoneModal()">Cancel</button>
          <button type="button" class="btn-danger" onclick="window.submitNotDoneReason('${reqId}', '${stage}')">Confirm Not Done</button>
        </div>
      </div>
    `;

    modal.classList.add('open');
  }

  function renderNotDoneReasonOptions() {
    const cats = {};
    for (const r of state.notDoneReasons) {
      cats[r.category] = cats[r.category] || [];
      cats[r.category].push(r.reason_text);
    }
    return Object.keys(cats).map(cat => `
      <optgroup label="${escapeHtml(cat)}">
        ${cats[cat].map(txt => `<option value="${escapeHtml(txt)}">${escapeHtml(txt)}</option>`).join('')}
      </optgroup>
    `).join('');
  }

  function closeNotDoneModal() {
    const m = document.getElementById('notDoneModal');
    if (m) m.classList.remove('open');
  }

  async function submitNotDoneReason(reqId, stage) {
    const reason = document.getElementById('modalNotDoneReasonSelect')?.value || '';
    const note = document.getElementById('modalNotDoneNote')?.value || '';

    if (!reason) {
      notify('Please select a valid Not-Done reason.', 'error');
      return;
    }

    if (!reqId) {
      // It's from the intake form directly before saving
      const patientPin = (document.getElementById('reqPatientInput')?.value || '').trim();
      if (!patientPin) {
        notify('Patient PIN is required even when marking Not Done at intake.', 'error');
        return;
      }
      const channel = document.getElementById('reqChannel')?.value || 'Call Center';
      const { total } = calculateVisitAmount();

      const payload = {
        patient_pin: patientPin,
        channel: channel,
        service_type: state.selectedServiceType,
        status: 'not_done',
        not_done_reason: reason,
        not_done_stage: 'intake',
        not_done_note: note,
        total_amount: total
      };

      try {
        const res = await fetch('/api/requests', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        closeNotDoneModal();
        notify(`Request marked Not Done: "${reason}" and logged to Not Done sheet.`, 'info');
        resetIntakeForm();
        await loadRequests();
        renderRequestsReceivedView();
      } catch (e) {
        notify(`Failed: ${e.message}`, 'error');
      }
    } else {
      // Existing request transition
      try {
        const res = await fetch(`/api/requests/${reqId}/transition`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            to_status: 'not_done',
            not_done_reason: reason,
            not_done_stage: stage,
            not_done_note: note
          })
        });
        const data = await res.json();
        closeNotDoneModal();
        notify(`Request #${reqId} moved to Not Done sheet.`, 'info');
        await loadRequests();
        renderOngoingArrangementView();
        renderNotDoneSheetView();
      } catch (e) {
        notify(`Failed: ${e.message}`, 'error');
      }
    }
  }

  async function reopenRequest(reqId) {
    try {
      const res = await fetch(`/api/requests/${reqId}/transition`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ to_status: 'reopen' })
      });
      const data = await res.json();
      if (data.status === 'success') {
        notify(`Request #${reqId} reopened and returned to Ongoing Arrangement!`, 'success');
        await loadRequests();
        renderNotDoneSheetView();
        if (typeof window.switchMode === 'function') {
          window.switchMode('arrangement');
        }
      }
    } catch (e) {
      notify(`Reopen failed: ${e.message}`, 'error');
    }
  }

  /* Filter helpers */
  function setArrangementFilter(key, val) {
    if (key === 'is_legacy') {
      state.activeFilter.is_legacy = val === '' ? null : parseInt(val, 10);
    } else {
      state.activeFilter[key] = val;
    }
    renderOngoingArrangementView();
  }

  function clearArrangementFilters() {
    state.activeFilter = { status: '', service_type: 'all', is_legacy: null, search: '', missing_data: '' };
    renderOngoingArrangementView();
  }

  function filterRequestsQueue(query) {
    const q = (query || '').toLowerCase();
    const rows = document.querySelectorAll('#requestsQueueTbody tr');
    rows.forEach(r => {
      const text = r.textContent.toLowerCase();
      r.style.display = text.includes(q) ? '' : 'none';
    });
  }

  async function deleteRequestRecord(reqId) {
    if (!reqId) return;
    const isLegacy = String(reqId).startsWith('REQ-LEG-');
    const msg = isLegacy 
      ? `Are you sure you want to permanently delete legacy visit request ${reqId}?\n\nThis will remove the request and its underlying clinical visit record from the database. This action cannot be undone.`
      : `Are you sure you want to permanently delete request ${reqId}?\n\nThis will remove the request and its pre-list lines. This action cannot be undone.`;
    
    if (!confirm(msg)) return;

    try {
      const res = await fetch(`/api/requests/${encodeURIComponent(reqId)}`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ delete_linked_visit: true })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Failed to delete record: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`🗑️ Record ${reqId} deleted successfully.`, 'info');
      closeUniversalDetailDrawer();
      await loadRequests();
      renderRequestsReceivedView();
      renderOngoingArrangementView();
      renderNotDoneSheetView();
      if (typeof window.refreshVisitsData === 'function') {
        window.refreshVisitsData();
      }
    } catch (err) {
      console.error('Delete request error:', err);
      notify(`Error deleting record: ${err.message}`, 'error');
    }
  }

  async function deleteVisitRecord(visitId) {
    if (!visitId) return;
    if (!confirm(`Are you sure you want to permanently delete clinical visit #${visitId}?\n\nThis will permanently delete the visit session and any linked requests. This action cannot be undone.`)) return;

    try {
      const res = await fetch('/api/visits/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ visit_id: visitId, service_type: 'all' })
      });
      const data = await res.json();
      if (!res.ok || data.status === 'error') {
        notify(`Failed to delete visit: ${data.message || 'Server error'}`, 'error');
        return;
      }
      notify(`🗑️ Visit #${visitId} deleted successfully.`, 'info');
      closeUniversalDetailDrawer();
      await loadRequests();
      renderRequestsReceivedView();
      renderOngoingArrangementView();
      renderNotDoneSheetView();
      if (typeof window.refreshVisitsData === 'function') {
        window.refreshVisitsData();
      }
    } catch (err) {
      console.error('Delete visit error:', err);
      notify(`Error deleting visit: ${err.message}`, 'error');
    }
  }

  function promptAddNewPatientModal() {
    const pin = prompt('Enter New Patient PIN (e.g. 30099999):');
    if (!pin || !pin.trim()) return;
    const name = prompt('Enter Patient Full Name:');
    if (!name || !name.trim()) return;
    const phone = prompt('Enter Patient Phone Number:') || '';
    const district = prompt('Enter Alexandria District (e.g. Smouha, Miami, Loran):') || 'Alexandria';

    fetch('/api/visits/add-patient', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pin: pin.trim(), name: name.trim(), phone: phone.trim(), district: district.trim(), target_sessions: 10 })
    }).then(r => r.json()).then(d => {
      notify(`Patient "${name}" added successfully!`, 'success');
      loadStaffAndPatients().then(() => {
        const inp = document.getElementById('reqPatientInput');
        if (inp) {
          inp.value = pin.trim();
          handlePatientSelected(pin.trim());
        }
      });
    });
  }

  /* ==========================================================================
   * 8. COMMAND PALETTE (CTRL+K) UNIVERSAL QUICK JUMP
   * ========================================================================== */

  let cmdPaletteSelectedIndex = 0;
  let cmdCurrentMatches = [];

  function openCommandPalette() {
    let modal = document.getElementById('cmdPaletteModal');
    if (!modal) {
      modal = document.createElement('div');
      modal.id = 'cmdPaletteModal';
      modal.className = 'cmd-palette-backdrop';
      modal.innerHTML = `
        <div class="cmd-palette-window" onclick="event.stopPropagation()">
          <div class="cmd-palette-header">
            <span style="font-size:18px;">🔍</span>
            <input type="text" id="cmdPaletteInput" class="cmd-palette-input" placeholder="Search patients, clinicians, catalog services, receipts, requests..." autocomplete="off">
            <kbd class="cmd-kbd" onclick="window.closeCommandPalette()" style="cursor:pointer;" title="Press Esc to close">ESC</kbd>
          </div>
          <div id="cmdPaletteResults" class="cmd-palette-results">
            <!-- Results will be injected here -->
          </div>
          <div class="cmd-palette-footer">
            <span>Use <kbd class="cmd-kbd">↑</kbd> <kbd class="cmd-kbd">↓</kbd> to navigate, <kbd class="cmd-kbd">↵ Enter</kbd> to view details</span>
            <span>Home Care Universal Search</span>
          </div>
        </div>
      `;
      modal.onclick = closeCommandPalette;
      document.body.appendChild(modal);

      const input = modal.querySelector('#cmdPaletteInput');
      input.addEventListener('input', function() {
        handleCommandPaletteSearch(this.value);
      });
      input.addEventListener('keydown', function(e) {
        handleCommandPaletteKeydown(e);
      });
    }

    modal.style.display = 'flex';
    state.cmdPaletteOpen = true;
    const inp = document.getElementById('cmdPaletteInput');
    if (inp) {
      inp.value = '';
      inp.focus();
      handleCommandPaletteSearch('');
    }
  }

  function closeCommandPalette() {
    const modal = document.getElementById('cmdPaletteModal');
    if (modal) modal.style.display = 'none';
    state.cmdPaletteOpen = false;
    cmdPaletteSelectedIndex = 0;
  }

  function handleCommandPaletteSearch(query) {
    const q = (query || '').trim().toLowerCase();
    const container = document.getElementById('cmdPaletteResults');
    if (!container) return;

    cmdCurrentMatches = [];

    // 1. Patients search (from state.patientsList)
    if (state.patientsList && state.patientsList.length) {
      state.patientsList.forEach(p => {
        if (!q || p.name.toLowerCase().includes(q) || String(p.pin).toLowerCase().includes(q) || (p.phone && p.phone.includes(q))) {
          cmdCurrentMatches.push({
            type: 'patient',
            id: p.pin,
            icon: '👤',
            title: p.name,
            sub: `Patient PIN: ${p.pin} • District: ${p.district || 'Alexandria'}${p.phone ? ' • Tel: ' + p.phone : ''}`,
            badge: 'Patient'
          });
        }
      });
    }

    // 2. Staff Clinicians (from state.staffMaster)
    if (state.staffMaster && state.staffMaster.length) {
      state.staffMaster.forEach(s => {
        if (!q || s.name.toLowerCase().includes(q) || String(s.id).toLowerCase().includes(q) || (s.position && s.position.toLowerCase().includes(q))) {
          cmdCurrentMatches.push({
            type: 'staff',
            id: s.id,
            icon: '🩺',
            title: s.name,
            sub: `${s.position || 'Clinician'} • Department: ${s.service_type || 'General'} • ID #${s.id}`,
            badge: 'Staff'
          });
        }
      });
    }

    // 3. Catalog Services (from state.prelist.all_services)
    if (state.prelist && state.prelist.all_services && state.prelist.all_services.length) {
      state.prelist.all_services.forEach(srv => {
        if (!q || srv.name.toLowerCase().includes(q) || srv.code.toLowerCase().includes(q) || (srv.category && srv.category.toLowerCase().includes(q))) {
          cmdCurrentMatches.push({
            type: 'service',
            id: srv.code,
            icon: '💉',
            title: srv.name,
            sub: `Service Code: ${srv.code} • ${formatMoney(srv.unit_price)} • Category: ${srv.category || srv.service_type}`,
            badge: 'Service'
          });
        }
      });
    }

    // 4. Requests and Receipts (from state.requests)
    if (state.requests && state.requests.length) {
      state.requests.forEach(r => {
        const matchesReq = !q || r.id.toLowerCase().includes(q) || (r.patient_name && r.patient_name.toLowerCase().includes(q)) || (r.staff_name && r.staff_name.toLowerCase().includes(q));
        const matchesRcpt = r.receipt_number && (!q || r.receipt_number.toLowerCase().includes(q));
        if (matchesReq) {
          cmdCurrentMatches.push({
            type: 'request',
            id: r.id,
            icon: '📋',
            title: `${r.id} — ${r.patient_name || r.patient_pin}`,
            sub: `Status: ${r.status} • Service: ${r.service_type} • Total: ${formatMoney(r.total_amount)}`,
            badge: 'Request'
          });
        }
        if (matchesRcpt && r.receipt_number) {
          cmdCurrentMatches.push({
            type: 'receipt',
            id: r.receipt_number,
            icon: '🧾',
            title: `Receipt #${r.receipt_number}`,
            sub: `Visit/Request: ${r.id} • Patient: ${r.patient_name || r.patient_pin} • Paid: ${formatMoney(r.total_amount)}`,
            badge: 'Receipt'
          });
        }
      });
    }

    // Limit to top 25 matches for blazing UI performance
    const matchesToShow = cmdCurrentMatches.slice(0, 25);
    cmdPaletteSelectedIndex = 0;

    if (!matchesToShow.length) {
      container.innerHTML = `
        <div style="text-align:center; padding:32px 16px; color:#64748b;">
          <span style="font-size:28px; display:block; margin-bottom:8px;">🔍</span>
          No matches found for "<strong>${escapeHtml(query)}</strong>". Try searching for a patient name, PIN, staff name, or receipt number.
        </div>
      `;
      return;
    }

    container.innerHTML = matchesToShow.map((m, idx) => `
      <div class="cmd-result-item ${idx === 0 ? 'selected' : ''}" data-idx="${idx}" onclick="window.selectCommandPaletteItem(${idx})">
        <div class="cmd-result-left">
          <span style="font-size:18px;">${m.icon}</span>
          <div>
            <div class="cmd-result-title">${escapeHtml(m.title)}</div>
            <div class="cmd-result-sub">${escapeHtml(m.sub)}</div>
          </div>
        </div>
        <span class="badge-pill" style="font-size:10.5px; padding:2px 8px; background:#f1f5f9; color:#475569; border:1px solid #e2e8f0;">
          ${m.badge}
        </span>
      </div>
    `).join('');
  }

  function handleCommandPaletteKeydown(e) {
    const items = document.querySelectorAll('.cmd-result-item');
    if (!items.length) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      cmdPaletteSelectedIndex = (cmdPaletteSelectedIndex + 1) % items.length;
      updateCmdPaletteSelection(items);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      cmdPaletteSelectedIndex = (cmdPaletteSelectedIndex - 1 + items.length) % items.length;
      updateCmdPaletteSelection(items);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      selectCommandPaletteItem(cmdPaletteSelectedIndex);
    } else if (e.key === 'Escape') {
      closeCommandPalette();
    }
  }

  function updateCmdPaletteSelection(items) {
    items.forEach((item, idx) => {
      if (idx === cmdPaletteSelectedIndex) {
        item.classList.add('selected');
        item.scrollIntoView({ block: 'nearest' });
      } else {
        item.classList.remove('selected');
      }
    });
  }

  function selectCommandPaletteItem(index) {
    if (!cmdCurrentMatches || !cmdCurrentMatches[index]) return;
    const target = cmdCurrentMatches[index];
    closeCommandPalette();
    openUniversalDetailDrawer(target.type, target.id);
  }

  // Keyboard shortcut: Ctrl+K / Cmd+K opens Command Palette, Escape closes drawers and modals
  window.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && e.key && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      openCommandPalette();
    } else if (e.key === 'Escape') {
      closeUniversalDetailDrawer();
      closeNotDoneModal();
      closeCommandPalette();
    }
  });

  // Export module to window
  window.RequestWorkflow = {
    init: initRequestWorkflow,
    renderRequestsReceived: renderRequestsReceivedView,
    renderOngoingArrangement: renderOngoingArrangementView,
    renderServiceSheets: renderServiceSheetsView,
    renderNotDoneSheet: renderNotDoneSheetView,
    renderDashboardAnalytics: renderExpandedDashboardAnalytics,
    openDrawer: openUniversalDetailDrawer,
    closeDrawer: closeUniversalDetailDrawer,
    openCommandPalette: openCommandPalette,
    closeCommandPalette: closeCommandPalette
  };

  // Expose global callback handlers
  window.openUniversalDetailDrawer = openUniversalDetailDrawer;
  window.closeUniversalDetailDrawer = closeUniversalDetailDrawer;
  window.openCommandPalette = openCommandPalette;
  window.closeCommandPalette = closeCommandPalette;
  window.selectCommandPaletteItem = selectCommandPaletteItem;
  window.selectServiceTypeIntake = selectServiceTypeIntake;
  window.handlePatientSelected = handlePatientSelected;
  window.togglePrelistService = togglePrelistService;
  window.updatePrelistServiceQty = updatePrelistServiceQty;
  window.applyPrelistBundle = applyPrelistBundle;
  window.addExtraCatalogService = addExtraCatalogService;
  window.handleDiscountChange = handleDiscountChange;
  window.handleDiscountReasonChange = handleDiscountReasonChange;
  window.handleRequestFormSubmit = handleRequestFormSubmit;
  window.resetIntakeForm = resetIntakeForm;
  window.quickTransferToArrangement = quickTransferToArrangement;
  window.handleInlineStaffChange = handleInlineStaffChange;
  window.handleInlineDateChange = handleInlineDateChange;
  window.handleInlineReceiptChange = handleInlineReceiptChange;
  window.handleInlinePayChange = handleInlinePayChange;
  window.completeAndMarkDone = completeAndMarkDone;
  window.confirmAllCompleteLegacyRows = confirmAllCompleteLegacyRows;
  window.promptIntakeNotDone = promptIntakeNotDone;
  window.promptRowNotDone = promptRowNotDone;
  window.closeNotDoneModal = closeNotDoneModal;
  window.submitNotDoneReason = submitNotDoneReason;
  window.reopenRequest = reopenRequest;
  window.setArrangementFilter = setArrangementFilter;
  window.clearArrangementFilters = clearArrangementFilters;
  window.filterRequestsQueue = filterRequestsQueue;
  window.promptAddNewPatientModal = promptAddNewPatientModal;
  window.deleteRequestRecord = deleteRequestRecord;
  window.deleteVisitRecord = deleteVisitRecord;
  window.toggleSelectAllArrangement = toggleSelectAllArrangement;
  window.toggleRowSelection = toggleRowSelection;
  window.clearArrangementSelection = clearArrangementSelection;
  window.changeArrangementPage = changeArrangementPage;
  window.changeArrangementPageSize = changeArrangementPageSize;
  window.setQuickPreset = setQuickPreset;
  window.applyBulkStaff = applyBulkStaff;
  window.applyBulkDate = applyBulkDate;
  window.applyBulkPayment = applyBulkPayment;
  window.applyBulkOfflineVerify = applyBulkOfflineVerify;
  window.applyBulkDelete = applyBulkDelete;
  window.updateNavBadges = updateNavBadges;
  window.renderServiceSheetsView = renderServiceSheetsView;
  window.setServiceSheetsServiceFilter = setServiceSheetsServiceFilter;
  window.setServiceSheetsSearchFilter = setServiceSheetsSearchFilter;
  window.setServiceSheetsSortFilter = setServiceSheetsSortFilter;
  window.clearServiceSheetsFilters = clearServiceSheetsFilters;
  window.changeServiceSheetsPage = changeServiceSheetsPage;
  window.changeServiceSheetsPageSize = changeServiceSheetsPageSize;

  window.toggleRequestDrawerEdit = function () {
    const readView = document.getElementById('drawerRequestReadView');
    const editForm = document.getElementById('drawerRequestEditForm');
    const btn = document.getElementById('btnToggleReqEdit');
    if (!readView || !editForm) return;
    const isEditing = editForm.style.display !== 'none';
    editForm.style.display = isEditing ? 'none' : 'block';
    readView.style.display = isEditing ? 'block' : 'none';
    if (btn) btn.textContent = isEditing ? '✏️ Edit Request' : '👁️ View';
  };

  window.saveRequestDrawerEdit = async function (ev, reqId) {
    if (ev) ev.preventDefault();
    const payload = {
      channel: document.getElementById('editReqChannel')?.value || 'Walk-in',
      priority: document.getElementById('editReqPriority')?.value || 'routine',
      service_type: document.getElementById('editReqServiceType')?.value || 'physio',
      requested_at: document.getElementById('editReqRequestedAt')?.value || '',
      assigned_staff_id: document.getElementById('editReqStaffId')?.value || '',
      additional_staff_ids: Array.from(document.getElementById('editReqAdditionalStaff')?.selectedOptions || []).map(o => o.value),
      scheduled_at: document.getElementById('editReqScheduledAt')?.value || '',
      receipt_number: document.getElementById('editReqReceipt')?.value || '',
      payment_method: document.getElementById('editReqPayment')?.value || 'Cash',
      total_amount: document.getElementById('editReqAmount')?.value || 0,
      discount_pct: document.getElementById('editReqDiscountPct')?.value || 0,
      discount_reason: document.getElementById('editReqDiscountReason')?.value || '',
      notes: document.getElementById('editReqNotes')?.value || ''
    };
    try {
      const res = await fetch(`/api/requests/${encodeURIComponent(reqId)}/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.status === 'success') {
        await loadRequests();
        if (document.getElementById('mode-view-arrangement')?.style.display !== 'none') renderOngoingArrangementView();
        if (document.getElementById('mode-view-physio_home')?.style.display !== 'none') renderServiceSheetsView();
        if (document.getElementById('mode-view-not_done')?.style.display !== 'none') renderNotDoneSheetView();
        await openUniversalDetailDrawer('request', reqId);
      } else {
        alert(data.message || 'Failed to update request.');
      }
    } catch (e) {
      alert('Network error while saving request changes.');
    }
  };

})(window, document);
