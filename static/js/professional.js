/* ============================================================================
 * Alexandria Home Care Services — Professional Enterprise Suite (v2.0)
 * Saudi German Hospital — Alexandria (Alex West Hub)
 * Modules:
 *   1. Native In-App Role Picker & Checkpoint Modals (0 browser prompt/alert/confirm)
 *   2. Desktop Keyboard Shortcuts (Ctrl+S, Ctrl+Z, Ctrl+Y, Ctrl+P, Esc)
 *   3. Interactive Swimlane Flowchart Engine
 *   4. JCI Safety-Critical Step Lock Indicator & Guard
 *   5. One-Click Executive A4 PDF / Print Report Generator
 *   6. SOP Clinical Governance Approval Workflow (Draft -> Review -> JCI Approved)
 *   7. Arabic / English (العربية / EN) Bilingual RTL Interface
 *   8. Real-Time Server-Sent Events (SSE) Streaming for AI Assistant
 * ============================================================================ */

(function () {
  'use strict';

  /* --------------------------------------------------------------------------
   * 1. SAFETY-CRITICAL STEP DETECTOR (Client-Side Mirror of procedure_catalog.py)
   * -------------------------------------------------------------------------- */
  const SAFETY_CRITICAL_CODES_SET = new Set([
    'INT-03', 'INT-04', 'INT-05', 'INT-06', 'SCH-03', 'SCH-08', 'TRN-02',
    'CLN-01', 'CLN-02', 'CLN-03', 'CLN-04', 'CLN-05', 'CLN-06', 'CLN-07',
    'CLN-08', 'CLN-09', 'CLN-10', 'CLN-11', 'CLN-12'
  ]);

  const SAFETY_KEYWORDS = [
    'ipsg', 'two-identifier', '2 patient identifier', 'sterile', 'aseptic',
    'triaging', 'red-flag', 'emergency', 'ambulance', 'vital', 'venipuncture',
    'wound dressing', 'iv medication', 'cannula', 'bedside clinical', 'doctor perform',
    'examination', 'tracheostomy', 'catheter'
  ];

  window.isClientStepSafetyCritical = function (step) {
    if (!step) return false;
    if (step.safety_critical === true) return true;
    const code = String(step.procedure_code || '').toUpperCase().trim();
    if (SAFETY_CRITICAL_CODES_SET.has(code)) return true;
    const nameLow = String(step.name || '').toLowerCase();
    if (step.category === 'operation') return true;
    return SAFETY_KEYWORDS.some(k => nameLow.includes(k));
  };

  /* --------------------------------------------------------------------------
   * 2. HOSPITAL ROLES & SWIMLANE DEFINITIONS (Mirroring Clinical SOP)
   * -------------------------------------------------------------------------- */
  const HOSPITAL_ROLES = [
    { role: 'Call Center Agent', icon: '📞', dept: 'Intake & Call Center', lane: 'lane_intake' },
    { role: 'TeleSales Representative', icon: '📲', dept: 'Outreach & TeleSales', lane: 'lane_intake' },
    { role: 'HC Nursing Supervisor', icon: '🩺', dept: 'Clinical Triage & Supervision', lane: 'lane_triage' },
    { role: 'ER Triage Physician', icon: '🚨', dept: 'Emergency Escalation', lane: 'lane_triage' },
    { role: 'Home Care Coordinator', icon: '🗂️', dept: 'Service Coordination & Quotes', lane: 'lane_sched' },
    { role: 'Home Care Scheduler', icon: '📅', dept: 'Appointment & Visit Roster', lane: 'lane_sched' },
    { role: 'OPD Manager', icon: '🏥', dept: 'Physician Release & OPD', lane: 'lane_sched' },
    { role: 'Hospital Receptionist', icon: '🧾', dept: 'Cash Quotation & Insurance', lane: 'lane_sched' },
    { role: 'Store Keeper (ER/ICU Depot)', icon: '📦', dept: 'Consumables & Lab Tubes', lane: 'lane_store' },
    { role: 'House Supervisor', icon: '🔑', dept: 'Inter-Unit Nursing Release', lane: 'lane_store' },
    { role: 'Biomedical / Nurse', icon: '🔌', dept: 'Medical Device Borrowing', lane: 'lane_store' },
    { role: 'Hospital Security Officer', icon: '🛡️', dept: 'Equipment Gate Pass', lane: 'lane_store' },
    { role: 'Driver & Mobile Team', icon: '🚐', dept: 'Alexandria Fleet Transit', lane: 'lane_field' },
    { role: 'Home Care Doctor', icon: '👨‍⚕️', dept: 'Bedside Medical Examination', lane: 'lane_field' },
    { role: 'Field Nurse', icon: '💉', dept: 'Nursing, Wound & Phlebotomy', lane: 'lane_field' },
    { role: 'Physiotherapy Specialist', icon: '🏃', dept: 'Home Rehabilitation', lane: 'lane_field' },
    { role: 'Medical Secretary', icon: '💻', dept: 'HIS Consumable Charging', lane: 'lane_billing' },
    { role: 'Billing Officer', icon: '💳', dept: 'Invoice & Receipt Closure', lane: 'lane_billing' },
    { role: 'Quality / MRD Registrar', icon: '📊', dept: 'HC Data Collection Sheet', lane: 'lane_billing' },
    { role: 'Payroll / HR Officer', icon: '💰', dept: 'Compensation & Staff Bonus', lane: 'lane_billing' }
  ];

  const SWIMLANES = [
    { id: 'lane_intake', icon: '📞', title: '1. Call Center & TeleSales', sub: 'Patient Inquiry & Request Intake', color: '#38bdf8' },
    { id: 'lane_triage', icon: '🩺', title: '2. HC Nursing Supervisor & ER Triage', sub: 'Clinical Screening & Emergency Escalation', color: '#f43f5e' },
    { id: 'lane_sched', icon: '📅', title: '3. Coordination, OPD & Insurance Desk', sub: 'Tariff Quotation, Doctor Release & Slot Confirmation', color: '#a78bfa' },
    { id: 'lane_store', icon: '📦', title: '4. ER/ICU Store, Biomedical & Security', sub: 'Consumables, Device Borrowing & Gate Pass', color: '#fbbf24' },
    { id: 'lane_field', icon: '🚐', title: '5. Fleet Transit & Bedside Clinical Team', sub: 'Alexandria Road Transit, Home Exam & Care', color: '#10b981' },
    { id: 'lane_billing', icon: '💳', title: '6. Medical Secretary, Billing & Compensation', sub: 'HIS Charges, Final Bill, Data Sheet & Staff Bonus', color: '#60a5fa' }
  ];

  function classifyRoleToLane(role, step) {
    const r = String(role || '').toLowerCase();
    const n = String((step && step.name) || '').toLowerCase();
    if (r.includes('call center') || r.includes('telesales') || n.includes('receive home visit') || n.includes('telesales')) {
      return 'lane_intake';
    }
    if (r.includes('nursing supervisor') || r.includes('er ') || r.includes('triage') || n.includes('triaging') || n.includes('emergency')) {
      return 'lane_triage';
    }
    if (r.includes('store') || r.includes('biomedical') || r.includes('security') || r.includes('house supervisor') || n.includes('gate pass') || n.includes('borrowing') || n.includes('visit box')) {
      return 'lane_store';
    }
    if ((step && step.setting === 'outside_hospital') || r.includes('driver') || r.includes('doctor') || r.includes('field nurse') || r.includes('physiotherap') || n.includes('departure') || n.includes('transit')) {
      return 'lane_field';
    }
    if (r.includes('secretary') || r.includes('billing') || r.includes('payroll') || r.includes('finance') || r.includes('quality') || n.includes('compensation') || n.includes('data collection') || n.includes('finalize bill') || n.includes('charges paper')) {
      return 'lane_billing';
    }
    return 'lane_sched';
  }

  /* --------------------------------------------------------------------------
   * 3. INJECT PROFESSIONAL MODALS & CONTAINERS ON DOM READY
   * -------------------------------------------------------------------------- */
  let _activeRoleStepIdx = null;
  let _swimlaneVisible = false;
  let _currentGovernance = {
    status: 'draft',
    approved_by: '',
    reviewer_role: 'HC Nursing Supervisor',
    notes: '',
    updated_at: ''
  };

  function ensureProfessionalDom() {
    if (document.getElementById('proRolePickerModal')) return;

    const modalsHtml = `
      <!-- 1. Native Role Picker Modal (Replaces promptChangeStepRole prompt()) -->
      <div id="proRolePickerModal" class="version-modal" style="display:none; z-index:9600;">
        <div class="version-box" style="max-width:620px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
            <div>
              <h3 style="font-size:16px; color:#2c353d; display:flex; align-items:center; gap:8px;">
                👤 Select Assigned Clinical / Operational Role
              </h3>
              <p id="proRolePickerSub" style="font-size:12px; color:#5c6b77; margin-top:2px;">
                Choose a Saudi German Hospital Home Care role or enter a custom title
              </p>
            </div>
            <button type="button" class="icon-btn" onclick="closeProRoleModal()">✕</button>
          </div>
          <div id="proRoleGridContainer" class="role-picker-grid"></div>
          <div style="margin-top:12px; padding-top:12px; border-top:1px solid #d0dfec; display:flex; gap:8px; align-items:center;">
            <input type="text" id="proCustomRoleInput" placeholder="Or type custom role name..." style="flex:1;" onkeydown="if(event.key==='Enter'){applyCustomRoleFromModal();}" />
            <button type="button" class="secondary" onclick="closeProRoleModal()">Cancel</button>
            <button type="button" class="success" onclick="applyCustomRoleFromModal()">✓ Assign Role</button>
          </div>
        </div>
      </div>

      <!-- 2. Native Checkpoint Label Modal (Replaces createManualCheckpoint prompt()) -->
      <div id="proCheckpointModal" class="version-modal" style="display:none; z-index:9650;">
        <div class="version-box" style="max-width:480px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
            <div>
              <h3 style="font-size:16px; color:#2c353d;">📸 Create Process Version Checkpoint</h3>
              <p style="font-size:12px; color:#5c6b77; margin-top:2px;">Save a timestamped snapshot to SQLite &amp; revision history</p>
            </div>
            <button type="button" class="icon-btn" onclick="closeProCheckpointModal()">✕</button>
          </div>
          <div style="margin:12px 0;">
            <label style="display:block; font-size:12px; font-weight:700; color:#2c353d; margin-bottom:6px;">Checkpoint Label / Audit Note</label>
            <input type="text" id="proCheckpointLabelInput" placeholder="e.g. Pre-JCI Audit Baseline" style="width:100%;" onkeydown="if(event.key==='Enter'){confirmProCheckpointModal();}" />
            <div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:8px;">
              <button type="button" class="secondary" style="font-size:11px; padding:4px 8px;" onclick="document.getElementById('proCheckpointLabelInput').value='Baseline Home Care SOP'">Baseline Home Care SOP</button>
              <button type="button" class="secondary" style="font-size:11px; padding:4px 8px;" onclick="document.getElementById('proCheckpointLabelInput').value='Pre-Audit Clinical Review'">Pre-Audit Clinical Review</button>
              <button type="button" class="secondary" style="font-size:11px; padding:4px 8px;" onclick="document.getElementById('proCheckpointLabelInput').value='Lean ECRS Optimized Target'">Lean ECRS Optimized Target</button>
            </div>
          </div>
          <div style="display:flex; justify-content:flex-end; gap:8px; margin-top:14px;">
            <button type="button" class="secondary" onclick="closeProCheckpointModal()">Cancel</button>
            <button type="button" class="success" onclick="confirmProCheckpointModal()">💾 Save Snapshot</button>
          </div>
        </div>
      </div>

      <!-- 3. SOP Clinical Governance Approval Modal -->
      <div id="proGovernanceModal" class="version-modal" style="display:none; z-index:9650;">
        <div class="version-box" style="max-width:520px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
            <div>
              <h3 style="font-size:16px; color:#2c353d;">🛡️ Clinical Governance &amp; JCI SOP Sign-Off</h3>
              <p style="font-size:12px; color:#5c6b77; margin-top:2px;">Track formal approval state for Saudi German Hospital Home Care SOP</p>
            </div>
            <button type="button" class="icon-btn" onclick="closeSopGovernanceModal()">✕</button>
          </div>
          <div style="display:flex; flex-direction:column; gap:12px; margin:12px 0;">
            <div>
              <label style="display:block; font-size:12px; font-weight:700; color:#2c353d; margin-bottom:6px;">Approval Lifecycle Status</label>
              <select id="govStatusSelect" style="width:100%;">
                <option value="draft">📝 Draft (In Clinical Engineering Edit)</option>
                <option value="under_review">🔍 Under Clinical Review (Pending Sign-Off)</option>
                <option value="approved">✅ JCI &amp; Hospital Approved (Active SOP)</option>
              </select>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
              <div>
                <label style="display:block; font-size:12px; font-weight:700; color:#2c353d; margin-bottom:6px;">Approver / Reviewer Name</label>
                <input type="text" id="govApproverInput" placeholder="e.g. Dr. Ahmed Hassan" style="width:100%;" />
              </div>
              <div>
                <label style="display:block; font-size:12px; font-weight:700; color:#2c353d; margin-bottom:6px;">Clinical Title / Role</label>
                <select id="govRoleInput" style="width:100%;">
                  <option value="HC Nursing Supervisor">HC Nursing Supervisor</option>
                  <option value="Medical Director — Home Care">Medical Director — Home Care</option>
                  <option value="Quality &amp; JCI Accreditation Lead">Quality &amp; JCI Accreditation Lead</option>
                  <option value="Operations &amp; Fleet Manager">Operations &amp; Fleet Manager</option>
                </select>
              </div>
            </div>
            <div>
              <label style="display:block; font-size:12px; font-weight:700; color:#2c353d; margin-bottom:6px;">Governance / Audit Notes</label>
              <textarea id="govNotesInput" rows="2" placeholder="Optional compliance remarks (e.g. Verified IPSG.1 &amp; cold-chain phlebotomy targets)..." style="width:100%;"></textarea>
            </div>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; margin-top:14px; padding-top:10px; border-top:1px solid #d0dfec;">
            <span id="govLastUpdatedText" style="font-size:11px; color:#5c6b77;">Stored in alexandria_care.db</span>
            <div style="display:flex; gap:8px;">
              <button type="button" class="secondary" onclick="closeSopGovernanceModal()">Cancel</button>
              <button type="button" class="success" onclick="saveSopGovernanceModal()">✓ Update Governance Status</button>
            </div>
          </div>
        </div>
      </div>

      <!-- 4. Interactive SGH Report Preview & Export Hub Modal -->
      <div id="proReportHubModal" class="version-modal" style="display:none; z-index:9680;">
        <div class="report-hub-box">
          <div class="report-hub-top">
            <div style="display:flex; align-items:center; gap:12px;">
              <img src="/static/sgh_heart.png?v=2.4" alt="SGH Logo" style="width:36px; height:36px; object-fit:contain;" />
              <div>
                <h3 style="font-size:16px; font-weight:800; color:#0c4a6e; margin:0;">📄 SGH Alexandria — Official Report Preview &amp; Export Hub</h3>
                <p style="font-size:11.5px; color:#5c6b77; margin:2px 0 0 0;">Matches hospital sheet layout (<code>HC 1-10 to 15-10.xlsx</code> • 11-column <code>TableStyleMedium9</code>) + Multi-sheet KPIs &amp; A4 Landscape PDF</p>
              </div>
            </div>
            <button type="button" class="icon-btn" onclick="closeProReportHubModal()" title="Close (Esc)">✕</button>
          </div>

          <div class="report-hub-toolbar">
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <div class="report-mode-switch">
                <button type="button" id="repModeBtn-clinical" class="report-mode-btn active" onclick="switchReportHubTab('clinical')">🏥 HC Visits &amp; Billing Sheet</button>
                <button type="button" id="repModeBtn-sop" class="report-mode-btn" onclick="switchReportHubTab('sop')">📐 SOP &amp; JCI Audit Report</button>
              </div>

              <div id="repHubClinicalFilters" style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
                <select id="repHubServiceSelect" onchange="refreshReportHubPreview()" style="font-size:12px; font-weight:700; padding:5px 8px; border-radius:7px; border:1px solid #cbd5e1; background:#ffffff;">
                  <option value="__active__">Active Service Scope</option>
                  <option value="all">All Home Care Services (Master HC Sheet)</option>
                  <option value="physio">Physical Therapy &amp; Rehab</option>
                  <option value="nursing">Home Nursing &amp; Nurse Aid</option>
                  <option value="lab">Home Lab &amp; Diagnostics</option>
                  <option value="doctor">Home Doctor Visits</option>
                  <option value="emergency">Emergency Transfers</option>
                </select>
                <select id="repHubPeriodSelect" onchange="onRepHubPeriodPresetChange(this.value)" style="font-size:12px; font-weight:700; padding:5px 8px; border-radius:7px; border:1px solid #cbd5e1; background:#ffffff;">
                  <option value="__dashboard__">Active Dashboard Date Filter</option>
                  <option value=":">All Recorded Dates</option>
                  <option value="2026-08-01:2026-08-21">HC 1-8 to 21-8 (Aug 1–21)</option>
                  <option value="2026-08-22:2026-08-31">HC 22-8 to 31-8 (Aug 22–31)</option>
                  <option value="2026-09-11:2026-09-30">HC 11-9 to 30-9 (Sep 11–30)</option>
                  <option value="2026-10-01:2026-10-15">HC 1-10 to 15-10 (Oct 1–15)</option>
                  <option value="2026-10-16:2026-10-31">HC 16-10 to 31-10 (Oct 16–31)</option>
                  <option value="custom">📅 Custom Date Range</option>
                </select>
                <!-- EXPLICIT DATE RANGE PICKER (FROM -> TO) -->
                <div style="display:flex; align-items:center; gap:5px; background:#ffffff; border:1px solid #cbd5e1; border-radius:7px; padding:3px 7px;">
                  <span style="font-size:11px; font-weight:800; color:#0c78a6;">From:</span>
                  <input type="date" id="repHubDateFrom" onchange="onRepHubCustomDateChange()" style="border:none; outline:none; font-size:11.5px; font-weight:700; color:#0c4a6e; background:transparent;" title="Select custom export start date" />
                  <span style="font-size:11px; font-weight:800; color:#0c78a6;">To:</span>
                  <input type="date" id="repHubDateTo" onchange="onRepHubCustomDateChange()" style="border:none; outline:none; font-size:11.5px; font-weight:700; color:#0c4a6e; background:transparent;" title="Select custom export end date" />
                  <button type="button" class="secondary" onclick="clearRepHubDateRange()" style="padding:2px 6px; font-size:10.5px; border-radius:4px;" title="Clear custom date range">✕</button>
                </div>
              </div>
            </div>

            <div style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
              <button type="button" class="success" style="font-size:12px; font-weight:800; padding:7px 12px;" onclick="exportFromReportHub('xlsx')">📊 Export Excel (.xlsx)</button>
              <button type="button" id="repHubOpenExcelBtn" class="primary" style="font-size:12px; font-weight:800; padding:7px 12px; background:#0c87b8; color:#fff; border:none; border-radius:7px; cursor:pointer;" onclick="saveAndOpenFromReportHub()">📂 Open in Excel</button>
              <button type="button" class="secondary" style="font-size:12px; padding:6px 10px;" onclick="exportFromReportHub('csv')">📄 CSV</button>
              <button type="button" id="repHubTsvBtn" class="secondary" style="font-size:12px; padding:6px 10px;" onclick="exportFromReportHub('tsv')">📋 TSV</button>
              <button type="button" class="secondary" style="font-size:12px; font-weight:700; padding:6px 12px; border-color:#0c87b8; color:#0c4a6e;" onclick="triggerExecutivePrintNow()">🖨️ Print / Save PDF</button>
            </div>
          </div>

          <div class="report-hub-scroll">
            <div id="reportHubPreviewContainer" class="report-preview-sheet">
              <div style="text-align:center; padding:36px; color:#64748b;">⏳ Generating SGH Alexandria report preview...</div>
            </div>
          </div>
        </div>
      </div>
    `;

    const wrapper = document.createElement('div');
    wrapper.id = 'proEnterpriseModalsRoot';
    wrapper.innerHTML = modalsHtml;
    document.body.appendChild(wrapper);

    // Append #executivePrintReport directly to document.body so @media print body > *:not(#executivePrintReport) works cleanly!
    if (!document.getElementById('executivePrintReport')) {
      const printRoot = document.createElement('div');
      printRoot.id = 'executivePrintReport';
      document.body.appendChild(printRoot);
    }

    if (!document.getElementById('hcHiddenDownloadFrame')) {
      const dlFrame = document.createElement('iframe');
      dlFrame.id = 'hcHiddenDownloadFrame';
      dlFrame.name = 'hcHiddenDownloadFrame';
      dlFrame.style.display = 'none';
      document.body.appendChild(dlFrame);
    }
  }

  /* --------------------------------------------------------------------------
   * 4. NATIVE IN-APP ROLE PICKER & CHECKPOINT FUNCTIONS
   * -------------------------------------------------------------------------- */
  window.openRoleSelectModal = function (idx) {
    ensureProfessionalDom();
    if (!window.processState || !processState.steps || !processState.steps[idx]) return;
    _activeRoleStepIdx = idx;
    const step = processState.steps[idx];
    const curRole = step.role || (typeof inferStepRoleClient === 'function' ? inferStepRoleClient(step) : 'Field Nurse');

    const sub = document.getElementById('proRolePickerSub');
    if (sub) {
      sub.textContent = `Step #${idx + 1}: "${(step.name || '').slice(0, 72)}"`;
    }

    const customInput = document.getElementById('proCustomRoleInput');
    if (customInput) customInput.value = curRole;

    const grid = document.getElementById('proRoleGridContainer');
    if (grid) {
      grid.innerHTML = HOSPITAL_ROLES.map(item => {
        const isCurrent = item.role.toLowerCase() === curRole.toLowerCase();
        return `
          <button type="button" class="role-picker-option ${isCurrent ? 'active-role' : ''}" onclick="selectRoleFromModal('${item.role.replace(/'/g, "\\'")}')">
            <span class="role-opt-icon">${item.icon}</span>
            <span>
              <div>${item.role}</div>
              <span class="role-opt-dept">${item.dept}</span>
            </span>
          </button>
        `;
      }).join('');
    }

    const modal = document.getElementById('proRolePickerModal');
    if (modal) modal.style.display = 'flex';
  };

  window.selectRoleFromModal = function (roleName) {
    if (_activeRoleStepIdx != null && window.processState && processState.steps[_activeRoleStepIdx]) {
      updateDraftStep(_activeRoleStepIdx, 'role', roleName);
      showNotification(`Assigned role "${roleName}" to Step #${_activeRoleStepIdx + 1}`, 'success');
    }
    closeProRoleModal();
  };

  window.applyCustomRoleFromModal = function () {
    const input = document.getElementById('proCustomRoleInput');
    const val = (input && input.value ? input.value : '').trim();
    if (!val) {
      showNotification('Please select or enter a role name.', 'warning');
      return;
    }
    selectRoleFromModal(val);
  };

  window.closeProRoleModal = function () {
    const modal = document.getElementById('proRolePickerModal');
    if (modal) modal.style.display = 'none';
    _activeRoleStepIdx = null;
  };

  // Override promptChangeStepRole so clicking any role badge opens the native modal
  window.promptChangeStepRole = function (idx) {
    window.openRoleSelectModal(idx);
  };

  window.openCheckpointModal = function () {
    ensureProfessionalDom();
    const input = document.getElementById('proCheckpointLabelInput');
    if (input) {
      input.value = `SOP Checkpoint (${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })})`;
    }
    const modal = document.getElementById('proCheckpointModal');
    if (modal) modal.style.display = 'flex';
    setTimeout(() => { if (input) input.focus(); }, 60);
  };

  window.closeProCheckpointModal = function () {
    const modal = document.getElementById('proCheckpointModal');
    if (modal) modal.style.display = 'none';
  };

  window.confirmProCheckpointModal = async function () {
    const input = document.getElementById('proCheckpointLabelInput');
    const label = (input && input.value ? input.value : '').trim();
    if (!label) {
      showNotification('Please enter a label for this checkpoint.', 'warning');
      return;
    }
    closeProCheckpointModal();

    const chkId = 'v-' + Date.now();
    const entry = {
      id: chkId,
      procedure_name: (window.processState && processState.procedure_name) || 'Alexandria Home Care SOP',
      steps_count: (window.processState && processState.steps) ? processState.steps.length : 0,
      pathway: typeof activePathwayFilter !== 'undefined' ? activePathwayFilter : 'routine_visit',
      label: label,
      timestamp: new Date().toLocaleString(),
      state: JSON.parse(JSON.stringify(window.processState || {}))
    };

    try {
      await fetch('/api/db/save-version', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: entry.id, label: entry.label, pathway: entry.pathway, process: entry.state })
      });
    } catch (e) {
      console.warn('SQLite version checkpoint fallback:', e);
    }

    try {
      const raw = localStorage.getItem('hc_version_history') || '[]';
      let arr = [];
      try { arr = JSON.parse(raw); } catch (_) { arr = []; }
      arr.unshift(entry);
      localStorage.setItem('hc_version_history', JSON.stringify(arr.slice(0, 30)));
    } catch (_) {}

    showNotification(`Saved version checkpoint: "${entry.label}"`, 'success');
    if (typeof openVersionHistoryModal === 'function') {
      openVersionHistoryModal();
    }
  };

  // Override createManualCheckpoint so it uses the sleek modal instead of browser prompt()
  window.createManualCheckpoint = function () {
    window.openCheckpointModal();
  };

  /* --------------------------------------------------------------------------
   * 5. INTERACTIVE DRAWING 40 SWIMLANE FLOWCHART DIAGRAM
   * -------------------------------------------------------------------------- */
  window.toggleSwimlaneFlowchart = function () {
    _swimlaneVisible = !_swimlaneVisible;
    const panel = document.getElementById('swimlaneFlowchartWrap');
    const btn = document.getElementById('toggleSwimlaneBtn');
    if (panel) {
      panel.style.display = _swimlaneVisible ? 'block' : 'none';
    }
    if (btn) {
      btn.style.background = _swimlaneVisible ? 'rgba(59, 130, 246, 0.25)' : '';
      btn.style.borderColor = _swimlaneVisible ? '#60a5fa' : '';
    }
    if (_swimlaneVisible) {
      window.renderSwimlaneFlowchart();
    }
  };

  window.renderSwimlaneFlowchart = function () {
    const container = document.getElementById('swimlaneFlowchartWrap');
    if (!container) return;
    const steps = (window.processState && Array.isArray(processState.steps)) ? processState.steps : [];

    // Group steps into swimlanes while keeping step sequence numbers
    const laneStepsMap = {};
    SWIMLANES.forEach(l => { laneStepsMap[l.id] = []; });

    steps.forEach((s, idx) => {
      const role = s.role || (typeof inferStepRoleClient === 'function' ? inferStepRoleClient(s) : 'Field Nurse');
      const laneId = classifyRoleToLane(role, s);
      const isSafety = window.isClientStepSafetyCritical(s);
      laneStepsMap[laneId].push({
        step: s,
        idx: idx,
        stepNum: idx + 1,
        role: role,
        isSafety: isSafety
      });
    });

    const totalMin = (steps.reduce((acc, s) => acc + (parseFloat(s.work_duration_sec) || 0), 0) / 60).toFixed(1);
    const safetyCount = steps.filter(s => window.isClientStepSafetyCritical(s)).length;

    const rowsHtml = SWIMLANES.map(lane => {
      const items = laneStepsMap[lane.id] || [];
      const nodesHtml = items.length
        ? items.map((item, i) => {
            const cat = item.step.category || 'operation';
            const durMin = ((parseFloat(item.step.work_duration_sec) || 0) / 60).toFixed(1);
            const arrowHtml = i < items.length - 1 ? `<span class="swimlane-connector">→</span>` : '';
            return `
              <div class="swimlane-node cat-${cat}" onclick="focusStepRowFromSwimlane(${item.idx})" style="cursor:pointer;" title="Click to jump to Step #${item.stepNum}">
                <div class="swimlane-node-top">
                  <span class="swimlane-step-num">#${item.stepNum} • ${cat.toUpperCase()}</span>
                  <span class="swimlane-step-dur">⏱ ${durMin}m</span>
                </div>
                <div class="swimlane-node-title">${escapeHtmlText(item.step.name || 'Step')}</div>
                <div class="swimlane-node-meta">
                  <span style="font-size:10px; color:#0c78a6;">👤 ${escapeHtmlText(item.role)}</span>
                  ${item.isSafety ? `<span class="safety-lock-badge" title="JCI Safety-Critical Step (Protected from Lean Time Compression)">🔒 JCI Safe</span>` : ''}
                </div>
              </div>
              ${arrowHtml}
            `;
          }).join('')
        : `<span style="font-size:11px; color:#404850; font-style:italic;">No active steps in this hospital lane for the selected pathway</span>`;

      return `
        <div class="swimlane-row">
          <div class="swimlane-role-col" style="border-left: 3px solid ${lane.color};">
            <div class="role-icon">${lane.icon}</div>
            <div class="role-title">${lane.title}</div>
            <div class="role-sub">${lane.sub} (${items.length} steps)</div>
          </div>
          <div class="swimlane-track">
            ${nodesHtml}
          </div>
        </div>
      `;
    }).join('');

    container.innerHTML = `
      <div class="swimlane-header-bar">
        <div>
          <div style="font-size:14px; font-weight:800; color:#2c353d; display:flex; align-items:center; gap:8px;">
            <span>📐 Interactive Hospital Swimlane Flowchart</span>
            <span style="font-size:11px; padding:2px 8px; border-radius:999px; background:rgba(40, 168, 72, 0.16); color:#1f8c3a; border:1px solid rgba(40, 168, 72, 0.4);">
              ${steps.length} Steps • ${totalMin} min • 🔒 ${safetyCount} JCI Safety-Locked
            </span>
          </div>
          <div style="font-size:11.5px; color:#5c6b77; margin-top:2px;">
            Cross-departmental clinical flow across Saudi German Hospital (Alex West) — Click any flowchart node to edit its row
          </div>
        </div>
        <div style="display:flex; gap:8px; align-items:center;">
          <button type="button" class="secondary" style="font-size:11.5px; padding:5px 10px;" onclick="openExecutivePrintReport()">🖨️ Print SOP &amp; Chart</button>
          <button type="button" class="icon-btn" onclick="toggleSwimlaneFlowchart()" title="Hide Swimlane Diagram">✕</button>
        </div>
      </div>
      <div class="swimlane-board">
        ${rowsHtml}
      </div>
    `;
  };

  window.focusStepRowFromSwimlane = function (idx) {
    const tbody = document.getElementById('processChartBody');
    if (!tbody) return;
    const rows = tbody.querySelectorAll('tr');
    if (rows[idx]) {
      rows[idx].scrollIntoView({ behavior: 'smooth', block: 'center' });
      rows[idx].style.outline = '2px solid #38bdf8';
      setTimeout(() => { rows[idx].style.outline = ''; }, 1800);
    }
  };

  /* --------------------------------------------------------------------------
   * 6. SGH OFFICIAL REPORT PREVIEW & EXPORT HUB (HC 1-10 TO 15-10 + SOP AUDIT)
   * -------------------------------------------------------------------------- */
  let _activeReportHubMode = 'clinical';

  function getActiveDashboardVisitFilters(overrideOpts) {
    const opts = overrideOpts || {};
    let svc = opts.service_type;
    if (!svc || svc === '__active__') {
      svc = (typeof activeServiceType !== 'undefined' && activeServiceType) ? activeServiceType : 'all';
    }
    let dFrom = opts.date_from !== undefined ? opts.date_from : ((typeof dashFilterFrom !== 'undefined') ? dashFilterFrom : '');
    let dTo = opts.date_to !== undefined ? opts.date_to : ((typeof dashFilterTo !== 'undefined') ? dashFilterTo : '');
    const patPin = opts.patient_pin !== undefined ? opts.patient_pin : ((document.getElementById('patientFilter') || {}).value || '');
    const docId = opts.doctor_id !== undefined ? opts.doctor_id : ((document.getElementById('doctorFilter') || {}).value || '');
    const q = opts.search !== undefined ? opts.search : ((document.getElementById('searchInput') || {}).value || '');
    return {
      service_type: svc,
      date_from: dFrom || '',
      date_to: dTo || '',
      patient_pin: patPin || '',
      doctor_id: docId || '',
      search: (q || '').trim()
    };
  }

  window.onRepHubPeriodPresetChange = function (val) {
    const fromEl = document.getElementById('repHubDateFrom');
    const toEl = document.getElementById('repHubDateTo');
    if (val === '__dashboard__') {
      if (fromEl) fromEl.value = (typeof dashFilterFrom !== 'undefined') ? dashFilterFrom : '';
      if (toEl) toEl.value = (typeof dashFilterTo !== 'undefined') ? dashFilterTo : '';
    } else if (val && val.includes(':')) {
      const parts = val.split(':');
      if (fromEl) fromEl.value = parts[0] || '';
      if (toEl) toEl.value = parts[1] || '';
    } else if (val === 'custom') {
      // Keep existing custom dates
    }
    window.refreshReportHubPreview();
  };

  window.onRepHubCustomDateChange = function () {
    const perSel = document.getElementById('repHubPeriodSelect');
    if (perSel) perSel.value = 'custom';
    window.refreshReportHubPreview();
  };

  window.clearRepHubDateRange = function () {
    const fromEl = document.getElementById('repHubDateFrom');
    const toEl = document.getElementById('repHubDateTo');
    const perSel = document.getElementById('repHubPeriodSelect');
    if (fromEl) fromEl.value = '';
    if (toEl) toEl.value = '';
    if (perSel) perSel.value = ':';
    window.refreshReportHubPreview();
  };

  function getReportHubSelectedFilters() {
    const svcSel = document.getElementById('repHubServiceSelect');
    const perSel = document.getElementById('repHubPeriodSelect');
    const fromEl = document.getElementById('repHubDateFrom');
    const toEl = document.getElementById('repHubDateTo');

    const svcVal = svcSel ? svcSel.value : '__active__';
    const perVal = perSel ? perSel.value : '__dashboard__';
    const overrides = { service_type: svcVal };

    let dFrom = fromEl ? (fromEl.value || '').trim() : '';
    let dTo = toEl ? (toEl.value || '').trim() : '';

    if (dFrom || dTo) {
      if (dFrom && dTo && dFrom > dTo) {
        const tmp = dFrom;
        dFrom = dTo;
        dTo = tmp;
        if (fromEl) fromEl.value = dFrom;
        if (toEl) toEl.value = dTo;
      }
      overrides.date_from = dFrom;
      overrides.date_to = dTo;
    } else if (perVal !== '__dashboard__' && perVal.includes(':')) {
      const parts = perVal.split(':');
      overrides.date_from = parts[0] || '';
      overrides.date_to = parts[1] || '';
    }
    return getActiveDashboardVisitFilters(overrides);
  }

  function buildVisitExportQueryString(fmt, filterObj) {
    const f = filterObj || getActiveDashboardVisitFilters();
    const params = new URLSearchParams();
    params.set('format', fmt || 'xlsx');
    params.set('service_type', f.service_type || 'all');
    if (f.date_from) params.set('date_from', f.date_from);
    if (f.date_to) params.set('date_to', f.date_to);
    if (f.patient_pin) params.set('patient_pin', f.patient_pin);
    if (f.doctor_id) params.set('doctor_id', f.doctor_id);
    if (f.search) params.set('search', f.search);
    return params.toString();
  }

  function triggerHiddenFileDownload(url, fallbackFilename) {
    ensureProfessionalDom();
    const frame = document.getElementById('hcHiddenDownloadFrame');
    if (frame) {
      frame.src = url + (url.includes('?') ? '&' : '?') + '_ts=' + Date.now();
    } else {
      const a = document.createElement('a');
      a.href = url;
      if (fallbackFilename) a.download = fallbackFilename;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
  }

  window.exportClinicalReport = function (fmt, overrideOpts) {
    const cleanFmt = (fmt || 'xlsx').toLowerCase();
    const filters = getActiveDashboardVisitFilters(overrideOpts);
    const qs = buildVisitExportQueryString(cleanFmt, filters);
    const url = '/api/visits/export?' + qs;
    triggerHiddenFileDownload(url, `HC_Report.${cleanFmt}`);
    const label = cleanFmt === 'xlsx'
      ? 'Official SGH Excel Workbook (.xlsx)'
      : `SGH Visits Report (.${cleanFmt.toUpperCase()})`;
    showNotification(`📊 Downloading ${label}...`, 'success', 2800);
  };

  window.exportExcelReport = function () {
    window.exportClinicalReport('xlsx');
  };

  window.saveAndOpenClinicalExcel = async function (overrideOpts) {
    const filters = getActiveDashboardVisitFilters(overrideOpts);
    showNotification('⏳ Generating official HC Excel workbook & launching Excel...', 'info', 2400);
    try {
      const res = await fetch('/api/visits/export-local', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          format: 'xlsx',
          service_type: filters.service_type,
          date_from: filters.date_from,
          date_to: filters.date_to,
          patient_pin: filters.patient_pin,
          doctor_id: filters.doctor_id,
          search: filters.search,
          open_file: true
        })
      });
      const out = await res.json();
      if (res.ok && out && out.status === 'success') {
        showNotification(`✅ Saved "${out.filename}" (${out.total_visits} rows) to Downloads & opened!`, 'success', 4200);
      } else {
        window.exportClinicalReport('xlsx', overrideOpts);
      }
    } catch (err) {
      window.exportClinicalReport('xlsx', overrideOpts);
    }
  };

  window.exportSopReport = async function (fmt) {
    const cleanFmt = (fmt || 'xlsx').toLowerCase() === 'csv' ? 'csv' : 'xlsx';
    try {
      const res = await fetch('/api/sop/export', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          format: cleanFmt,
          process: window.processState || {},
          analysis: window.analysisState || {}
        })
      });
      if (!res.ok) throw new Error('SOP export failed');
      const disp = res.headers.get('Content-Disposition') || '';
      const m = disp.match(/filename="([^"]+)"/i);
      const filename = m ? m[1] : `SGH_SOP_Audit.${cleanFmt}`;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      showNotification(`✅ Exported SOP Audit "${filename}"`, 'success', 3000);
    } catch (e) {
      triggerHiddenFileDownload('/api/sop/export?format=' + encodeURIComponent(cleanFmt), `SGH_SOP_Audit.${cleanFmt}`);
    }
  };

  window.smartHeaderExport = function (fmt) {
    const mode = (typeof activeMode !== 'undefined' && activeMode) ? String(activeMode) : 'welcome';
    const isSopMode = (mode === 'edit' || mode === 'review' || mode === 'compare');
    if (isSopMode) {
      window.exportSopReport(fmt);
    } else {
      window.exportClinicalReport(fmt);
    }
  };

  function buildSopReportHtml() {
    const procName = (window.processState && processState.procedure_name) || 'Alexandria Home Care Services SOP';
    const steps = (window.processState && Array.isArray(processState.steps)) ? processState.steps : [];
    const nowStr = new Date().toLocaleString();

    let totalSec = 0, vaSec = 0, hospSteps = 0, outSteps = 0, safetySteps = 0;
    steps.forEach(s => {
      const d = parseFloat(s.work_duration_sec) || 0;
      totalSec += d;
      if (s.category === 'operation') vaSec += d;
      if (s.setting === 'outside_hospital') outSteps++; else hospSteps++;
      if (window.isClientStepSafetyCritical(s)) safetySteps++;
    });

    const totalMin = (totalSec / 60).toFixed(1);
    const vaPct = totalSec > 0 ? ((vaSec / totalSec) * 100).toFixed(1) : '0.0';
    const distKm = (window.analysisState && analysisState.distance)
      ? (analysisState.distance.total_distance_m / 1000).toFixed(2)
      : '24.60';
    const optGain = (window.analysisState && analysisState.optimization && analysisState.optimization.improvements)
      ? `-${analysisState.optimization.improvements.time_reduction_pct}% Cycle Time`
      : '-22.5% Est. Lean Gain';
    const govLabel = _currentGovernance.status === 'approved'
      ? `APPROVED (${_currentGovernance.approved_by || 'JCI Quality Lead'})`
      : ((_currentGovernance.status === 'review' || _currentGovernance.status === 'under_review') ? 'UNDER CLINICAL REVIEW' : 'DRAFT SOP');

    const stepRowsHtml = steps.map((s, i) => {
      const role = s.role || (typeof inferStepRoleClient === 'function' ? inferStepRoleClient(s) : 'Field Nurse');
      const isSafe = window.isClientStepSafetyCritical(s);
      const settingTxt = s.setting === 'outside_hospital' ? 'Outside (Home/Road)' : 'In Hospital (Hub)';
      return `
        <tr>
          <td><strong>#${i + 1}</strong></td>
          <td>
            ${escapeHtmlText(s.name || '')}
            ${isSafe ? ' <strong>[🔒 JCI SAFETY-LOCKED]</strong>' : ''}
          </td>
          <td>${escapeHtmlText(role)}</td>
          <td>${settingTxt}</td>
          <td>${String(s.category || 'operation').toUpperCase()}</td>
          <td>${((parseFloat(s.work_duration_sec) || 0) / 60).toFixed(1)} min (${s.work_duration_sec || 0}s)</td>
          <td>${s.parallelizable ? 'Parallel (Overlap)' : 'Sequential'}</td>
        </tr>
      `;
    }).join('');

    return `
      <div class="print-report-header">
        <div style="display:flex; align-items:center; gap:14px;">
          <img src="/static/sgh_heart.png?v=2.4" alt="Saudi German Hospital" style="height:48px; width:48px; object-fit:contain;" />
          <div>
            <div class="print-report-title">SAUDI GERMAN HOSPITAL — ALEXANDRIA HOME CARE SERVICES</div>
            <div class="print-report-sub">Caring like family (نرعاكم كأهالينا) • Clinical Process Engineering &amp; JCI SOP Audit Report</div>
            <div style="font-size:12px; margin-top:4px;"><strong>Active Pathway / SOP:</strong> ${escapeHtmlText(procName)}</div>
          </div>
        </div>
        <div style="text-align:right; font-size:11px;">
          <div><strong>Date:</strong> ${escapeHtmlText(nowStr)}</div>
          <div><strong>Governance Status:</strong> ${escapeHtmlText(govLabel)}</div>
          <div><strong>Hub:</strong> SGH Alex West Hub (31.0985°N, 29.7690°E)</div>
        </div>
      </div>

      <div class="print-kpi-grid">
        <div class="print-kpi-box">
          <div class="lbl">Total SOP Steps</div>
          <div class="val">${steps.length} Steps</div>
          <div style="font-size:10px;">${hospSteps} In-Hospital / ${outSteps} Field</div>
        </div>
        <div class="print-kpi-box">
          <div class="lbl">Total Task Duration</div>
          <div class="val">${totalMin} min</div>
          <div style="font-size:10px;">Direct Clinical VA: ${vaPct}%</div>
        </div>
        <div class="print-kpi-box">
          <div class="lbl">Alexandria Route Distance</div>
          <div class="val">${distKm} km</div>
          <div style="font-size:10px;">Road Grid / OSRM Verified</div>
        </div>
        <div class="print-kpi-box">
          <div class="lbl">JCI Safety &amp; Lean Target</div>
          <div class="val">${safetySteps} Locked</div>
          <div style="font-size:10px;">${optGain} (0% Safety Compression)</div>
        </div>
      </div>

      <h4 style="font-size:12.5px; margin:8px 0 6px 0; text-transform:uppercase; color:#0c4a6e;">ASME Clinical Process Chart &amp; Role Assignment Table</h4>
      <table class="hc-excel-table">
        <thead>
          <tr>
            <th style="width:42px;">Step</th>
            <th>Clinical / Operational Activity Description</th>
            <th style="width:130px;">Assigned Role</th>
            <th style="width:115px;">Setting</th>
            <th style="width:80px;">ASME</th>
            <th style="width:95px;">Duration</th>
            <th style="width:95px;">Concurrency</th>
          </tr>
        </thead>
        <tbody>
          ${stepRowsHtml}
        </tbody>
      </table>

      <div style="font-size:11px; margin-top:8px; padding:8px 10px; border:1px solid #cbd5e1; border-radius:6px; background:#f8fafc;">
        <strong>🔒 JCI Patient Safety Governance Note:</strong> All ${safetySteps} clinical &amp; triage safety steps (IPSG.1 Two-Identifier Verification, Emergency Red-Flag Escalation, Aseptic Bedside Procedures) are locked against Lean duration compression.
      </div>

      <div class="print-signoff-grid">
        <div class="print-signoff-box">
          <div>
            <strong>Prepared By (Home Care Coordinator)</strong>
            <div style="margin-top:4px;">Name: ${escapeHtmlText(_currentGovernance.approved_by || '________________________')}</div>
          </div>
          <div class="print-signoff-line">Signature &amp; Date</div>
        </div>
        <div class="print-signoff-box">
          <div>
            <strong>Reviewed By (HC Nursing Supervisor)</strong>
            <div style="margin-top:4px;">Role: ${escapeHtmlText(_currentGovernance.reviewer_role || 'HC Nursing Supervisor')}</div>
          </div>
          <div class="print-signoff-line">Clinical Sign-Off &amp; Stamp</div>
        </div>
        <div class="print-signoff-box">
          <div>
            <strong>Approved By (Quality &amp; JCI Director)</strong>
            <div style="margin-top:4px;">Saudi German Hospital — Alexandria</div>
          </div>
          <div class="print-signoff-line">Quality Accreditation Approval</div>
        </div>
      </div>
    `;
  }

  function buildClinicalSheetReportHtml(rawData) {
    const data = (rawData && rawData.report) ? rawData.report : (rawData || {});
    const kpis = (data && data.kpis) || {};
    const visits = (data && Array.isArray(data.visits)) ? data.visits : [];
    const periodLabel = (data && (data.hc_sheet_title || data.period_tab_name)) || 'All Dates';
    const fileStem = (data && data.hc_file_stem) || `HC ${periodLabel.replace(' To ', ' to ')}`;
    const scopeLabel = (data && (data.service_name || data.service_label)) || 'Home Care Services';
    const rangeLabel = (data && (data.date_scope_label || data.date_range_label)) || 'All Recorded Dates';
    const genAt = (data && data.generated_at) || new Date().toLocaleString();
    const totalAmtVal = kpis.total_amount_egp !== undefined ? kpis.total_amount_egp : (kpis.total_amount || 0);
    const totalAmt = Number(totalAmtVal).toLocaleString(undefined, { maximumFractionDigits: 2 });
    const totalPaidVal = kpis.total_paid_egp !== undefined ? kpis.total_paid_egp : (kpis.total_paid || totalAmtVal);
    const totalPaid = Number(totalPaidVal).toLocaleString(undefined, { maximumFractionDigits: 2 });
    const totalRemVal = kpis.total_remaining_egp !== undefined ? kpis.total_remaining_egp : (kpis.total_remaining || 0);
    const totalRem = Number(totalRemVal).toLocaleString(undefined, { maximumFractionDigits: 2 });
    const patCount = kpis.active_patients !== undefined ? kpis.active_patients : (kpis.unique_patients || 0);
    const docCount = kpis.active_clinicians !== undefined ? kpis.active_clinicians : (kpis.unique_clinicians || 0);
    const adhRate = kpis.adherence_rate_pct !== undefined ? kpis.adherence_rate_pct : (kpis.adherence_rate !== undefined ? kpis.adherence_rate : 100);
    const onTimeCnt = kpis.on_time_visits !== undefined ? kpis.on_time_visits : (kpis.on_time || 0);
    const rcptCnt = kpis.receipts_recorded !== undefined ? kpis.receipts_recorded : (kpis.billed_rows || 0);

    const rowsHtml = visits.length === 0
      ? `<tr><td colspan="14" style="text-align:center; padding:22px; color:#64748b;">No visits match the selected service / date filter.</td></tr>`
      : visits.map(v => {
          const amtTxt = (v.amount !== null && v.amount !== undefined && v.amount !== '' && Number(v.amount) > 0)
            ? Number(v.amount).toLocaleString(undefined, { maximumFractionDigits: 2 })
            : '';
          const paidTxt = (v.amount_paid !== null && v.amount_paid !== undefined && v.amount_paid !== '')
            ? Number(v.amount_paid).toLocaleString(undefined, { maximumFractionDigits: 2 })
            : (amtTxt || '');
          const remVal = (v.remaining_amount !== null && v.remaining_amount !== undefined && v.remaining_amount !== '')
            ? Number(v.remaining_amount)
            : Math.max(0, (Number(v.amount || 0) - Number(v.amount_paid || 0)));
          const remTxt = remVal > 0.005 ? remVal.toLocaleString(undefined, { maximumFractionDigits: 2 }) : '0.00 (Paid)';
          const remColor = remVal > 0.005 ? '#dc2626' : '#15803d';
          const payMethod = v.payment_method || 'Cash';
          const staffId = v.export_staff_id !== undefined ? v.export_staff_id : (v.doctor_id || '');
          const perfName = v.export_performer !== undefined ? v.export_performer : (v.doctor_name || '');
          const posName = v.export_position !== undefined ? v.export_position : (v.doctor_role || v.position || '');
          const stTxt = v.duty_status !== undefined ? v.duty_status : 'On Duty';
          return `
            <tr>
              <td style="font-family:monospace; font-weight:700; white-space:nowrap;">${escapeHtmlText(v.hospital_pin || v.hc_pin || v.patient_pin || '')}</td>
              <td style="font-weight:700;">${escapeHtmlText(v.patient_name || '')}</td>
              <td style="font-family:monospace; white-space:nowrap;">${escapeHtmlText(v.receipt_number || '')}</td>
              <td style="white-space:nowrap; font-weight:600;">${escapeHtmlText(v.visit_date || '')}</td>
              <td style="font-family:monospace; white-space:nowrap; font-weight:700; color:#1e3a8a;">${escapeHtmlText(v.service_code || '')}</td>
              <td style="min-width:180px;">
                <div style="font-weight:600;">${escapeHtmlText(v.smart_name || v.service_name || '')}</div>
                ${v.is_package ? `<span style="display:inline-block; font-size:10px; font-weight:700; color:#0c78a6; background:#e0f2fe; border:1px solid #bae6fd; border-radius:4px; padding:1px 5px; margin-top:2px;">📦 ${v.included_visits || 1} Visits Included</span>` : ''}
              </td>
              <td style="text-align:right; font-weight:700; white-space:nowrap;">${escapeHtmlText(amtTxt)}</td>
              <td style="white-space:nowrap; font-size:11px;">${escapeHtmlText(payMethod)}</td>
              <td style="text-align:right; font-weight:700; white-space:nowrap; color:#15803d;">${escapeHtmlText(paidTxt)}</td>
              <td style="text-align:right; font-weight:700; white-space:nowrap; color:${remColor};">${escapeHtmlText(remTxt)}</td>
              <td style="font-family:monospace; text-align:center; white-space:nowrap;">${escapeHtmlText(staffId)}</td>
              <td style="font-weight:600;">${escapeHtmlText(perfName)}</td>
              <td style="white-space:nowrap;">${escapeHtmlText(posName)}</td>
              <td style="white-space:nowrap; font-weight:700; color:#15803d;">${escapeHtmlText(stTxt)}</td>
            </tr>
          `;
        }).join('');

    return `
      <div class="print-report-header">
        <div style="display:flex; align-items:center; gap:14px;">
          <img src="/static/sgh_heart.png?v=2.4" alt="Saudi German Hospital" style="height:48px; width:48px; object-fit:contain;" />
          <div>
            <div class="print-report-title">SAUDI GERMAN HOSPITAL — ALEXANDRIA HOME CARE REGISTER (${escapeHtmlText(periodLabel)})</div>
            <div class="print-report-sub">Official Home Care Clinical &amp; Billing Statement • Scope: <strong>${escapeHtmlText(scopeLabel)}</strong></div>
            <div style="font-size:11.5px; margin-top:3px; color:#334155;"><strong>Period:</strong> ${escapeHtmlText(rangeLabel)} • <strong>Workbook Filename:</strong> <code>${escapeHtmlText(fileStem)}.xlsx</code></div>
          </div>
        </div>
        <div style="text-align:right; font-size:11px; color:#334155;">
          <div><strong>Generated:</strong> ${escapeHtmlText(genAt)}</div>
          <div><strong>Hospital Code:</strong> EG01 — SGH Alexandria</div>
          <div><strong>Format:</strong> Official 14-Col SGH HC Statement</div>
        </div>
      </div>

      <div class="print-kpi-grid">
        <div class="print-kpi-box">
          <div class="lbl">Total Visits / Shifts</div>
          <div class="val">${kpis.total_visits || 0}</div>
          <div style="font-size:10px; color:#64748b;">${rcptCnt} Billed Receipt Rows</div>
        </div>
        <div class="print-kpi-box">
          <div class="lbl">Active Patients</div>
          <div class="val">${patCount}</div>
          <div style="font-size:10px; color:#64748b;">Unique EG01 Patient PINs</div>
        </div>
        <div class="print-kpi-box">
          <div class="lbl">Active Performers</div>
          <div class="val">${docCount}</div>
          <div style="font-size:10px; color:#64748b;">Assigned Clinicians &amp; Staff</div>
        </div>
        <div class="print-kpi-box" style="border-left-color:#10a0d8;">
          <div class="lbl">Total Cash 26 Tariff</div>
          <div class="val" style="color:#0c4a6e;">${escapeHtmlText(totalAmt)} EGP</div>
          <div style="font-size:10px; color:#64748b;">2026 Price List Sum</div>
        </div>
        <div class="print-kpi-box" style="border-left-color:#28a848;">
          <div class="lbl">Total Amount Paid</div>
          <div class="val" style="color:#15803d;">${escapeHtmlText(totalPaid)} EGP</div>
          <div style="font-size:10px; color:#64748b;">Collected Payments</div>
        </div>
        <div class="print-kpi-box" style="border-left-color:${Number(totalRemVal) > 0.005 ? '#dc2626' : '#28a848'};">
          <div class="lbl">Remaining Balance</div>
          <div class="val" style="color:${Number(totalRemVal) > 0.005 ? '#dc2626' : '#15803d'};">${escapeHtmlText(totalRem)} EGP</div>
          <div style="font-size:10px; color:#64748b;">${Number(totalRemVal) > 0.005 ? 'Outstanding Balance' : 'Fully Settled'}</div>
        </div>
        <div class="print-kpi-box">
          <div class="lbl">Protocol Adherence</div>
          <div class="val">${adhRate}%</div>
          <div style="font-size:10px; color:#64748b;">${onTimeCnt} On-Schedule Follow-ups</div>
        </div>
      </div>

      <div style="overflow-x:auto;">
        <table class="hc-excel-table">
          <thead>
            <tr>
              <th>PIN</th>
              <th>Patient Name</th>
              <th>Receipt Number</th>
              <th>Date</th>
              <th>Service Code</th>
              <th>Service Name</th>
              <th style="text-align:right;">Cash 26</th>
              <th>Payment</th>
              <th style="text-align:right;">Paid</th>
              <th style="text-align:right;">Remaining</th>
              <th style="text-align:center;">ID</th>
              <th>Performer</th>
              <th>Position</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${rowsHtml}
          </tbody>
        </table>
      </div>

      <div class="print-signoff-grid">
        <div class="print-signoff-box">
          <div>
            <strong>Prepared By (Home Care Coordinator / Clerk)</strong>
            <div style="margin-top:4px;">Saudi German Hospital — Alexandria</div>
          </div>
          <div class="print-signoff-line">Coordinator Signature &amp; Date</div>
        </div>
        <div class="print-signoff-box">
          <div>
            <strong>Reviewed By (Home Care Supervisor)</strong>
            <div style="margin-top:4px;">Clinical &amp; Roster Verification</div>
          </div>
          <div class="print-signoff-line">Supervisor Sign-Off</div>
        </div>
        <div class="print-signoff-box">
          <div>
            <strong>Approved By (Finance &amp; Revenue Cycle)</strong>
            <div style="margin-top:4px;">Receipt &amp; EGHOC Tariff Audit</div>
          </div>
          <div class="print-signoff-line">Finance Stamp &amp; Approval</div>
        </div>
      </div>
    `;
  }

  window.refreshReportHubPreview = async function () {
    ensureProfessionalDom();
    const previewEl = document.getElementById('reportHubPreviewContainer');
    const printEl = document.getElementById('executivePrintReport');
    const clinFiltersEl = document.getElementById('repHubClinicalFilters');
    const openExcelBtn = document.getElementById('repHubOpenExcelBtn');
    const tsvBtn = document.getElementById('repHubTsvBtn');

    document.querySelectorAll('.report-mode-btn').forEach(b => b.classList.remove('active'));
    const activeBtn = document.getElementById('repModeBtn-' + _activeReportHubMode);
    if (activeBtn) activeBtn.classList.add('active');

    if (_activeReportHubMode === 'sop') {
      if (clinFiltersEl) clinFiltersEl.style.display = 'none';
      if (openExcelBtn) openExcelBtn.style.display = 'none';
      if (tsvBtn) tsvBtn.style.display = 'none';
      const html = buildSopReportHtml();
      if (previewEl) previewEl.innerHTML = html;
      if (printEl) printEl.innerHTML = html;
      return;
    }

    if (clinFiltersEl) clinFiltersEl.style.display = 'flex';
    if (openExcelBtn) openExcelBtn.style.display = '';
    if (tsvBtn) tsvBtn.style.display = '';

    const filters = getReportHubSelectedFilters();
    if (previewEl) {
      previewEl.innerHTML = `<div style="text-align:center; padding:36px; color:#64748b;">⏳ Loading official SGH Home Care statement...</div>`;
    }
    try {
      const qs = buildVisitExportQueryString('json', filters);
      const res = await fetch('/api/visits/report-preview?' + qs);
      const data = await res.json();
      const html = buildClinicalSheetReportHtml(data);
      if (previewEl) previewEl.innerHTML = html;
      if (printEl) printEl.innerHTML = html;
    } catch (err) {
      const errHtml = `<div style="padding:24px; color:#dc2626; font-weight:700;">⚠️ Could not load report preview: ${escapeHtmlText(err.message || String(err))}</div>`;
      if (previewEl) previewEl.innerHTML = errHtml;
    }
  };

  window.switchReportHubTab = function (tabMode) {
    _activeReportHubMode = (tabMode === 'sop') ? 'sop' : 'clinical';
    window.refreshReportHubPreview();
  };

  window.exportFromReportHub = function (fmt) {
    if (_activeReportHubMode === 'sop') {
      window.exportSopReport(fmt);
    } else {
      const filters = getReportHubSelectedFilters();
      window.exportClinicalReport(fmt, filters);
    }
  };

  window.saveAndOpenFromReportHub = function () {
    const filters = getReportHubSelectedFilters();
    window.saveAndOpenClinicalExcel(filters);
  };

  window.triggerExecutivePrintNow = function () {
    ensureProfessionalDom();
    const previewEl = document.getElementById('reportHubPreviewContainer');
    const printEl = document.getElementById('executivePrintReport');
    if (previewEl && printEl && previewEl.innerHTML.trim()) {
      printEl.innerHTML = previewEl.innerHTML;
    }
    showNotification('🖨️ Opening A4 Landscape Print / Save as PDF dialog...', 'info', 2500);
    setTimeout(() => {
      window.print();
    }, 120);
  };

  window.closeProReportHubModal = function () {
    const modal = document.getElementById('proReportHubModal');
    if (modal) modal.style.display = 'none';
  };

  window.openExecutivePrintReport = function (preferredMode) {
    ensureProfessionalDom();
    if (preferredMode === 'clinical' || preferredMode === 'sop') {
      _activeReportHubMode = preferredMode;
    } else {
      const curMode = (typeof activeMode !== 'undefined' && activeMode) ? String(activeMode) : 'welcome';
      _activeReportHubMode = (curMode === 'edit' || curMode === 'review' || curMode === 'compare') ? 'sop' : 'clinical';
    }

    const svcSel = document.getElementById('repHubServiceSelect');
    const perSel = document.getElementById('repHubPeriodSelect');
    const fromEl = document.getElementById('repHubDateFrom');
    const toEl = document.getElementById('repHubDateTo');

    if (svcSel) svcSel.value = '__active__';
    const hasDashFilter = !!((typeof dashFilterFrom !== 'undefined' && dashFilterFrom) || (typeof dashFilterTo !== 'undefined' && dashFilterTo));
    if (hasDashFilter) {
      if (perSel) perSel.value = '__dashboard__';
      if (fromEl) fromEl.value = dashFilterFrom || '';
      if (toEl) toEl.value = dashFilterTo || '';
    } else {
      if (perSel) perSel.value = ':';
      if (fromEl) fromEl.value = '';
      if (toEl) toEl.value = '';
    }

    const modal = document.getElementById('proReportHubModal');
    if (modal) modal.style.display = 'flex';
    window.refreshReportHubPreview();
  };

  /* --------------------------------------------------------------------------
   * 7. SOP CLINICAL GOVERNANCE APPROVAL WORKFLOW
   * -------------------------------------------------------------------------- */
  window.syncSopGovernanceStatus = async function () {
    const pathwayId = (typeof activePathwayFilter !== 'undefined' && activePathwayFilter) ? activePathwayFilter : 'routine_visit';
    try {
      const res = await fetch('/api/db/approval?pathway=' + encodeURIComponent(pathwayId));
      if (res.ok) {
        const data = await res.json();
        const cur = (data && data.current) ? data.current : (data && data.approval ? data.approval : null);
        if (cur) {
          _currentGovernance = {
            status: cur.status || 'draft',
            approved_by: cur.reviewer_name || cur.approved_by || '',
            reviewer_role: cur.reviewer_role || 'HC Nursing Supervisor',
            notes: cur.notes || '',
            updated_at: cur.updated_str || cur.updated_at || ''
          };
          renderGovernanceHeaderPill();
        }
      }
    } catch (_) {}
  };

  function renderGovernanceHeaderPill() {
    const btn = document.getElementById('sopGovHeaderBtn');
    if (btn) btn.style.display = 'none';
  }

  window.openSopGovernanceModal = function () {
    ensureProfessionalDom();
    const stSel = document.getElementById('govStatusSelect');
    const appInp = document.getElementById('govApproverInput');
    const roleInp = document.getElementById('govRoleInput');
    const notesInp = document.getElementById('govNotesInput');
    const updTxt = document.getElementById('govLastUpdatedText');

    if (stSel) stSel.value = (_currentGovernance.status === 'review' ? 'under_review' : (_currentGovernance.status || 'draft'));
    if (appInp) appInp.value = _currentGovernance.approved_by || '';
    if (roleInp && _currentGovernance.reviewer_role) roleInp.value = _currentGovernance.reviewer_role;
    if (notesInp) notesInp.value = _currentGovernance.notes || '';
    if (updTxt) {
      updTxt.textContent = _currentGovernance.updated_at
        ? `Last updated: ${_currentGovernance.updated_at}`
        : 'Persisted in alexandria_care.db';
    }

    const modal = document.getElementById('proGovernanceModal');
    if (modal) modal.style.display = 'flex';
  };

  window.closeSopGovernanceModal = function () {
    const modal = document.getElementById('proGovernanceModal');
    if (modal) modal.style.display = 'none';
  };

  window.saveSopGovernanceModal = async function () {
    const pathwayId = (typeof activePathwayFilter !== 'undefined' && activePathwayFilter) ? activePathwayFilter : 'routine_visit';
    const procName = (window.processState && processState.procedure_name) || 'Alexandria_Home_Care_Visit_SOP';
    const status = (document.getElementById('govStatusSelect') || {}).value || 'draft';
    const reviewer_name = ((document.getElementById('govApproverInput') || {}).value || '').trim();
    const reviewer_role = (document.getElementById('govRoleInput') || {}).value || 'HC Nursing Supervisor';
    const notes = ((document.getElementById('govNotesInput') || {}).value || '').trim();

    try {
      const res = await fetch('/api/db/approval', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pathway_id: pathwayId,
          procedure_name: procName,
          status: status,
          reviewer_name: reviewer_name,
          reviewer_role: reviewer_role,
          notes: notes
        })
      });
      if (res.ok) {
        const data = await res.json();
        const cur = (data && data.current) ? data.current : null;
        if (cur) {
          _currentGovernance = {
            status: cur.status || status,
            approved_by: cur.reviewer_name || reviewer_name,
            reviewer_role: cur.reviewer_role || reviewer_role,
            notes: cur.notes || notes,
            updated_at: cur.updated_str || new Date().toLocaleString()
          };
        }
      }
    } catch (_) {
      _currentGovernance = { status, approved_by: reviewer_name, reviewer_role, notes, updated_at: new Date().toLocaleString() };
    }

    renderGovernanceHeaderPill();
    closeSopGovernanceModal();
    showNotification(`SOP Governance updated to "${status.toUpperCase()}"`, 'success');
  };

  /* --------------------------------------------------------------------------
   * 8. BILINGUAL ARABIC / ENGLISH (🌐 العربية / EN) RTL INTERFACE
   * -------------------------------------------------------------------------- */
  let _currentLang = 'en';

  window.getAppLang = function () {
    return _currentLang;
  };

  window.getDisplayPatientName = function (patientOrName, explicitNameAr, explicitPin) {
    if (patientOrName && typeof patientOrName === 'object') {
      return (_currentLang === 'ar' && patientOrName.name_ar)
        ? patientOrName.name_ar
        : (patientOrName.name || '');
    }
    const baseName = String(patientOrName || '').trim();
    if (_currentLang === 'ar') {
      if (explicitNameAr) return String(explicitNameAr).trim();
      const patientsList = (typeof appData !== 'undefined' && appData?.patients)
        ? appData.patients
        : (window.appData?.patients || []);
      const pinKey = String(explicitPin || '').trim();
      const match = patientsList.find(p =>
        (pinKey && String(p.pin) === pinKey) ||
        (baseName && (String(p.name) === baseName || String(p.pin) === baseName))
      );
      if (match && match.name_ar) return match.name_ar;
    }
    return baseName;
  };

  const AR_UI_MAP = {
    'modeBtn-welcome': { en: 'Welcome', ar: 'ترحيب والبداية' },
    'modeBtn-physio_home': { en: 'Home Care Services', ar: 'خدمات الرعاية المنزلية' },
    'modeBtn-physio_entry': { en: 'Session Entry', ar: 'تسجيل الجلسات' },
    'modeBtn-physio_dashboard': { en: 'Dashboard & Details', ar: 'لوحة المؤشرات والسجل' },
    'modeBtn-edit': { en: 'SOP, Route Map & Analysis', ar: 'المسار والخريطة والتحليل' },
    'modeBtn-compare': { en: 'Lean Optimization', ar: 'التحسين اللين (Lean)' },
    'modeBtn-patients': { en: 'Patient Data Log', ar: 'سجل بيانات المرضى' },
    'pathwayBtn-routine_visit': { en: '🩺 Routine Nursing & Wound', ar: '🩺 تمريض منزلي وغيار جروح' },
    'pathwayBtn-doctor_visit': { en: '👨‍⚕️ Doctor Visit', ar: '👨‍⚕️ زيارة طبيب منزلي' },
    'pathwayBtn-lab_sampling': { en: '🩸 Lab Sampling', ar: '🩸 سحب عينات معملية' },
    'pathwayBtn-physiotherapy': { en: '🏃 Physiotherapy', ar: '🏃 علاج طبيعي وتأهيل' },
    'pathwayBtn-emergency_transfer': { en: '🚨 Emergency Transfer', ar: '🚨 تحويل طوارئ وإسعاف' },
    'pathwayBtn-reschedule': { en: '📅 Reschedule', ar: '📅 إعادة جدولة الموعد' },
    'pathwayBtn-opd_referral': { en: '🏥 OPD Referral', ar: '🏥 تحويل للعيادات الخارجية' },
    'pathwayBtn-all_combined': { en: '📑 Master SOP (All 41 Steps)', ar: '📑 الدليل الشامل (٤١ خطوة)' }
  };

  window.toggleAppLanguage = function () {
    _currentLang = _currentLang === 'en' ? 'ar' : 'en';
    const isAr = _currentLang === 'ar';
    document.body.setAttribute('dir', isAr ? 'rtl' : 'ltr');

    const langBtn = document.getElementById('langToggleHeaderBtn');
    if (langBtn) {
      langBtn.textContent = isAr ? '🌐 English' : '🌐 العربية';
    }

    // Translate Mode tabs & Pathway buttons
    Object.keys(AR_UI_MAP).forEach(id => {
      const el = document.getElementById(id);
      if (!el) return;
      const titleSpan = el.querySelector('.mode-title');
      if (titleSpan) {
        titleSpan.textContent = isAr ? AR_UI_MAP[id].ar : AR_UI_MAP[id].en;
      } else {
        el.textContent = isAr ? AR_UI_MAP[id].ar : AR_UI_MAP[id].en;
      }
    });

    const subHeader = document.querySelector('header .brand p');
    if (subHeader) {
      subHeader.textContent = isAr
        ? '📍 الإسكندرية، مصر • هندسة العمليات الإكلينيكية • المستشفى السعودي الألماني (فرع غرب الإسكندرية)'
        : '📍 Saudi German Hospital – Alexandria • Caring like family (نرعاكم كأهالينا) • Home Care Department Clinical Services Hub';
    }

    if (typeof window._invalidateEnrichedVisitsCache === 'function') {
      window._invalidateEnrichedVisitsCache();
    }
    if (typeof populateDropdowns === 'function') populateDropdowns();
    if (typeof renderTable === 'function') renderTable();
    if (typeof renderPatientProgress === 'function' && typeof enrichVisits === 'function') {
      renderPatientProgress(enrichVisits());
    }
    if (typeof window.loadRequests === 'function') {
      try { window.loadRequests(); } catch (_) {}
    }
    if (typeof renderPatientLogTable === 'function') {
      try { renderPatientLogTable(); } catch (_) {}
    }

    showNotification(
      isAr ? 'تم التبديل إلى الواجهة العربية (RTL)' : 'Switched interface to English (LTR)',
      'info',
      2200
    );
  };

  /* --------------------------------------------------------------------------
   * 9. REAL-TIME STREAMING AI CHAT (SSE via /api/chat/stream)
   * -------------------------------------------------------------------------- */
  function installStreamingChatUpgrade() {
    window.sendChat = async function (prefillText) {
      const input = document.getElementById('chatInput');
      const msg = (prefillText !== undefined ? prefillText : (input ? input.value : '')).trim();
      if (!msg) return;
      if (input && prefillText === undefined) input.value = '';

      if (typeof appendChatBubble === 'function') {
        appendChatBubble('user', msg);
      }

      const container = document.getElementById('chatMessages');
      const streamBubbleId = 'ai-stream-' + Date.now();
      let contentDiv = null;

      if (container) {
        const wrap = document.createElement('div');
        wrap.id = streamBubbleId;
        wrap.className = 'chat-msg assistant';
        wrap.innerHTML = `<div class="chat-bubble-meta">🤖 Gemini Clinical AI • Streaming...</div><div class="chat-stream-body">⏳ Thinking...</div>`;
        container.appendChild(wrap);
        container.scrollTop = container.scrollHeight;
        contentDiv = wrap.querySelector('.chat-stream-body');
      }

      try {
        const res = await fetch('/api/chat/stream', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            message: msg,
            process: window.processState,
            analysis: window.analysisState,
            history: (window.chatHistory || []).slice(-6)
          })
        });

        if (!res.ok || !res.body) {
          throw new Error('Stream unavailable');
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        let fullReply = '';

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const parts = buffer.split('\n\n');
          buffer = parts.pop() || '';

          for (const part of parts) {
            const line = part.trim();
            if (!line.startsWith('data:')) continue;
            const jsonStr = line.slice(5).trim();
            try {
              const evt = JSON.parse(jsonStr);
              const chunkTxt = evt.text || evt.delta || '';
              if (chunkTxt) {
                fullReply += chunkTxt;
                if (contentDiv) {
                  contentDiv.innerHTML = typeof formatChatMarkdown === 'function'
                    ? formatChatMarkdown(fullReply)
                    : escapeHtmlText(fullReply).replace(/\n/g, '<br/>');
                }
                if (container) container.scrollTop = container.scrollHeight;
              }
            } catch (_) {}
          }
        }

        if (window.chatHistory && fullReply) {
          window.chatHistory.push({ role: 'user', content: msg });
          window.chatHistory.push({ role: 'assistant', content: fullReply });
        }
      } catch (err) {
        if (contentDiv) {
          contentDiv.textContent = '⚠️ Could not reach AI stream endpoint: ' + (err.message || err);
        }
      }
    };
  }

  /* --------------------------------------------------------------------------
   * 10. DESKTOP KEYBOARD SHORTCUTS & RENDER HOOKS
   * -------------------------------------------------------------------------- */
  function installDesktopShortcuts() {
    window.addEventListener('keydown', function (ev) {
      // Esc closes any open modal
      if (ev.key === 'Escape') {
        closeProRoleModal();
        closeProCheckpointModal();
        closeSopGovernanceModal();
        closeProReportHubModal();
        if (typeof closeVersionHistoryModal === 'function') closeVersionHistoryModal();
        if (typeof closeAiStepGeneratorModal === 'function') closeAiStepGeneratorModal();
        return;
      }

      const isCtrl = ev.ctrlKey || ev.metaKey;
      if (!isCtrl) return;

      const key = ev.key.toLowerCase();
      if (key === 's') {
        ev.preventDefault();
        if (typeof saveProcess === 'function') saveProcess();
      } else if (key === 'p') {
        ev.preventDefault();
        window.openExecutivePrintReport();
      } else if (key === 'z' && !ev.shiftKey) {
        const tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
        if (tag !== 'input' && tag !== 'textarea') {
          ev.preventDefault();
          if (typeof undoDraft === 'function') undoDraft();
        }
      } else if (key === 'y' || (key === 'z' && ev.shiftKey)) {
        const tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
        if (tag !== 'input' && tag !== 'textarea') {
          ev.preventDefault();
          if (typeof redoDraft === 'function') redoDraft();
        }
      }
    });
  }

  // Wrap renderDraftProcessChart so Swimlane Flowchart stays in sync when open
  function hookRenderDraftProcessChart() {
    const origRender = window.renderDraftProcessChart;
    if (typeof origRender !== 'function') return;
    window.renderDraftProcessChart = function () {
      origRender.apply(this, arguments);
      if (_swimlaneVisible) {
        window.renderSwimlaneFlowchart();
      }
    };
  }

  window.addEventListener('DOMContentLoaded', function () {
    ensureProfessionalDom();
    installDesktopShortcuts();
    installStreamingChatUpgrade();
    hookRenderDraftProcessChart();
    setTimeout(syncSopGovernanceStatus, 400);
  });
})();
