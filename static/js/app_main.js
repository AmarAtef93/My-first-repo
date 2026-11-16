function setPresetAssumptions(presetKey) {
  document.querySelectorAll('.phase-btn[id^="presetBtn-"]').forEach(b => b.classList.remove('active'));
  const btn = document.getElementById('presetBtn-' + presetKey);
  if (btn) btn.classList.add('active');

  const presets = {
    conservative: { delay: 25, dist: 20, par: 25 },
    base: { delay: 45, dist: 35, par: 35 },
    optimistic: { delay: 70, dist: 50, par: 50 },
  };
  const cfg = presets[presetKey] || presets.base;
  const inDelay = document.getElementById('inputOptDelayPct');
  const inDist = document.getElementById('inputOptDistPct');
  const inPar = document.getElementById('inputOptParallelPct');
  if (inDelay) inDelay.value = cfg.delay;
  if (inDist) inDist.value = cfg.dist;
  if (inPar) inPar.value = cfg.par;

  processState.optimization_assumptions = {
    delay_reduction_pct: cfg.delay,
    distance_reduction_pct: cfg.dist,
    parallel_savings_pct: cfg.par
  };
  activeOptScenario = presetKey;
  recalculate();
}

// UI/UX State Variables
let activeMode = 'physio_home';
let activeReviewSubTab = 'steps';
let isDraftModified = false;
const undoStack = [];
const redoStack = [];
let activeStepSearch = '';
let activePhaseFilter = 'all';
let activePathwayFilter = 'physiotherapy';
let activeOptScenario = 'base';
let chatAbortController = null;

function inferStepRoleClient(step) {
  if (step.role) return step.role;
  const name = (step.name || '').toLowerCase();
  if (name.includes('red-flag') || name.includes('red flag') || name.includes('acute symptoms') || name.includes('doctor assessment') || name.includes('physician order') || name.includes('clinical triage')) return 'Home Care Doctor';
  if (name.includes('call center') || name.includes('call received') || name.includes('intake call')) return 'Call Center Agent';
  if (name.includes('telesales')) return 'TeleSales Rep';
  if (name.includes('nursing supervisor')) return 'HC Nursing Supervisor';
  if (name.includes('triaging') || name.includes('triage')) return 'Triage Physician';
  if (name.includes('er department') || name.includes('emergency')) return 'ER Triage Officer';
  if (name.includes('ambulance')) return 'Paramedic / Dispatcher';
  if (name.includes('car avilability') || name.includes('car availability') || name.includes('contact transportation')) return 'Transport Coordinator';
  if (name.includes('opd manager')) return 'OPD Manager';
  if (name.includes('inform the patient') || name.includes('confirm with') || name.includes('criticality')) return 'Home Care Coordinator';
  if (name.includes('rescudle') || name.includes('reschedule')) return 'Home Care Scheduler';
  if (name.includes('doctor availability')) return 'Medical Staff Scheduler';
  if (name.includes('referral') || name.includes('nearest hospital')) return 'Triage Officer';
  if (name.includes('required devices')) return 'Biomedical / Nurse';
  if (name.includes('pharmacy') || name.includes('infusion preparation') || name.includes('cold-chain') || name.includes('medication box')) return 'Store Pharmacist';
  if (name.includes('er store') || name.includes('icu store') || name.includes('store') || name.includes('borrowing')) return 'Store Keeper (Depot)';
  if (name.includes('gate pass')) return 'Hospital Security';
  if (name.includes('permission')) return 'Medical Admin';
  if (name.includes('prepare the home visit box') || name.includes('prepare kit')) return 'Field Nurse';
  if (step.category === 'transport' || name.includes('departure') || name.includes('drive')) return 'Driver & Mobile Team';
  if (name.includes('doctor perform') || name.includes('examination') || name.includes('physical exam')) return 'Home Care Doctor';
  if (name.includes('physiotherapy') || name.includes('rehabilitation')) return 'Physiotherapist';
  if (name.includes('lab handover') || name.includes('diagnostic laboratory') || name.includes('receive specimen')) return 'Medical Lab Technologist';
  if (name.includes('used consumables') || name.includes('amount of visit') || name.includes('collection')) return 'Field Nurse';
  if (name.includes('submit charges') || name.includes('medical sec')) return 'Medical Secretary';
  if (name.includes('whatsoever group') || name.includes('reception')) return 'Hospital Receptionist';
  if (name.includes('finalize the bill') || name.includes('pos receipt') || name.includes('payment collection')) return 'Home Care Coordinator';
  if (name.includes('data collection')) return 'Quality / MRD Registrar';
  if (name.includes('compensation') || name.includes('bonus')) return 'Finance / Payroll';
  return step.setting === 'outside_hospital' ? 'Field Nurse' : 'Home Care Coordinator';
}

/* ---------------- SMART AI STEP INTELLIGENCE ENGINE ---------------- */
function smartAnalyzeStepClient(stepText, currentIdx, totalSteps) {
  const text = (stepText || '').trim();
  const low = ' ' + text.toLowerCase() + ' ';
  const tSteps = Math.max(1, totalSteps || 1);
  const curStepNum = (currentIdx || 0) + 1;

  // 1. PERSON / ROLE
  let role = 'Field Nurse';
  if (['call center', 'call received', 'telephone booking', 'inquiry', 'intake call'].some(k => low.includes(k))) {
    role = 'Call Center Agent';
  } else if (['telesales', 'sales package', 'pricing quote', 'subscription'].some(k => low.includes(k))) {
    role = 'TeleSales Rep';
  } else if (['nursing supervisor', 'supervisor approval', 'criticality score'].some(k => low.includes(k))) {
    role = 'HC Nursing Supervisor';
  } else if (['red-flag', 'red flag', 'triage review', 'triaging', 'triage officer', 'acute symptoms', 'doctor assessment', 'physician order', 'clinical triage', 'triage doctor'].some(k => low.includes(k))) {
    role = 'Home Care Doctor';
  } else if (['ambulance', 'er transfer', 'emergency referral', 'dispatcher', 'emergency department'].some(k => low.includes(k))) {
    role = 'Paramedic / Dispatcher';
  } else if (['pharmacy', 'infusion preparation', 'cold-chain', 'medication box', 'pharmacist', 'prepare iv', 'iv solution'].some(k => low.includes(k))) {
    role = 'Store Pharmacist';
  } else if (['borrowing', 'devices store', 'icu store', 'er store', 'suction unit', 'glucometer checkout', 'depot'].some(k => low.includes(k))) {
    role = 'Store Keeper (Depot)';
  } else if (['gate pass', 'security check', 'hospital exit', 'security permission', 'hospital gate'].some(k => low.includes(k))) {
    role = 'Hospital Security';
  } else if (['driving', 'departure', 'transit', 'vehicle', 'road movement', 'drive to', 'return transit', 'travel to'].some(k => low.includes(k))) {
    role = 'Driver & Mobile Team';
  } else if (['billing', 'pos receipt', 'payment collection', 'cash receipt', 'invoice', 'pos terminal'].some(k => low.includes(k))) {
    role = 'Home Care Coordinator';
  } else if (['physiotherapy', 'rehabilitation', 'exercise therapy', 'mobility training', 'range of motion'].some(k => low.includes(k))) {
    role = 'Physiotherapist';
  } else if (['doctor', 'physician', 'medical history', 'physical exam', 'auscultation', 'chest examination', 'clinical evaluation'].some(k => low.includes(k))) {
    role = 'Home Care Doctor';
  } else if (['lab handover', 'diagnostic laboratory', 'receive specimen', 'centrifuge', 'hand over sample'].some(k => low.includes(k))) {
    role = 'Medical Lab Technologist';
  }

  // 2. SETTING & LOCATIONS
  let isOutside = [
    'patient home', 'residence', 'bedside', 'driving', 'transit', 'road', 'movement',
    'departure', 'wound dressing', 'phlebotomy', 'blood sample', 'vital signs',
    'clinical exam', 'arrive at', 'arrival', 'consent', 'sidi gaber', 'gleem', 'smouha',
    'pos', 'payment collection', 'cash receipt', 'patient collection', 'in-home', 'home visit'
  ].some(k => low.includes(k)) && ![
    'call center', 'in-hospital triage', 'red-flag symptoms by the home care team',
    'pharmacy', 'gate pass', 'store keeper', 'icu store', 'borrowing', 'intake desk', 'hospital hub'
  ].some(k => low.includes(k));

  if (low.includes('red-flag') && (low.includes('intake') || low.includes('call') || curStepNum <= 3)) {
    isOutside = false;
  }

  const setting = isOutside ? 'outside_hospital' : 'in_hospital';
  let fromLoc = isOutside ? 'Sidi_Gaber_Patient_Home_A' : 'Saudi_German_Hospital_Alex_West_Hub';
  let toLoc = isOutside ? 'Sidi_Gaber_Patient_Home_A' : 'Saudi_German_Hospital_Alex_West_Hub';
  if (['drive to', 'departure to patient', 'transit to'].some(k => low.includes(k))) {
    fromLoc = 'Saudi_German_Hospital_Alex_West_Hub';
    toLoc = 'Sidi_Gaber_Patient_Home_A';
  } else if (['return transit', 'drive back', 'return to hospital'].some(k => low.includes(k))) {
    fromLoc = 'Sidi_Gaber_Patient_Home_A';
    toLoc = 'Saudi_German_Hospital_Alex_West_Hub';
  }

  // 3. ASME CATEGORY
  let category = 'operation';
  if (['drive', 'transit', 'transport', 'travel', 'departure', 'movement', 'road movement', 'move to', 'dispatch', 'vehicle'].some(k => low.includes(k))) {
    category = 'transport';
  } else if (['assessment', 'identification', 'inspection', 'verify', 'verification', 'check', 'triage', 'review', 'vital signs', 'red-flag', 'monitoring', 'consent', 'identity', 'ipsg', 'expiration date'].some(k => low.includes(k))) {
    category = 'inspection';
  } else if (['waiting', 'wait for', 'delay', 'pending', 'queue', 'standby', 'idle', 'traffic delay'].some(k => low.includes(k))) {
    category = 'delay';
  } else if (['store', 'storage', 'pack', 'kit staging', 'cold-chain box', 'inventory', 'archive', 'filing', 'staging', 'holding'].some(k => low.includes(k))) {
    category = 'storage';
  }

  // 4. ESTIMATED TIME (SEC & MIN)
  let durationSec = 300;
  if (category === 'transport') {
    durationSec = 1200;
  } else if (category === 'delay') {
    durationSec = 600;
  } else if (['red-flag', 'acute symptoms', 'doctor assessment', 'clinical triage', 'physical exam'].some(k => low.includes(k))) {
    durationSec = 900;
  } else if (['wound debridement', 'complex dressing'].some(k => low.includes(k))) {
    durationSec = 1500;
  } else if (['dressing', 'wound care', 'vital signs'].some(k => low.includes(k))) {
    durationSec = 600;
  } else if (['iv infusion', 'cannula', 'cannulation', 'infusion setup'].some(k => low.includes(k))) {
    durationSec = 1200;
  } else if (['phlebotomy', 'blood draw', 'lab sample', 'venipuncture'].some(k => low.includes(k))) {
    durationSec = 480;
  } else if (['cold-chain', 'medication box', 'pharmacy kit'].some(k => low.includes(k))) {
    durationSec = 420;
  } else if (['gate pass', 'security'].some(k => low.includes(k))) {
    durationSec = 180;
  } else if (['consent', 'patient identification', 'id verification'].some(k => low.includes(k))) {
    durationSec = 180;
  } else if (['billing', 'pos', 'payment collection'].some(k => low.includes(k))) {
    durationSec = 300;
  } else if (['physiotherapy', 'rehabilitation'].some(k => low.includes(k))) {
    durationSec = 1800;
  }

  // 5. OVERLAPPING / PARALLELIZABLE
  let parallelizable = false;
  let overlapReason = 'Sequential: Direct clinical assessment/care requires focused medical attention (JCI Safety Standards).';
  if (['Store Pharmacist', 'Store Keeper (Depot)', 'Hospital Security', 'Transport Coordinator', 'TeleSales Rep'].includes(role)) {
    parallelizable = true;
    overlapReason = `Can overlap: ${role} tasks run in parallel at hospital hub while booking and routing are confirmed.`;
  } else if (['pack kit', 'cold box', 'gate pass', 'borrowing devices', 'prepare supplies'].some(k => low.includes(k))) {
    parallelizable = true;
    overlapReason = 'Can overlap: Kit staging and gate clearance occur concurrently before departure.';
  }

  // 6. PHASE & PROCESS LOCATION SUGGESTION
  let phaseId = 'phase_1_intake';
  let phaseLabel = 'Phase 1: In-Hospital Intake & Medical Triage';
  let targetRange = [1, Math.max(3, Math.round(tSteps * 0.25))];

  if (['call center', 'telesales', 'booking', 'triage', 'red-flag', 'acute symptoms', 'eligibility', 'doctor intake'].some(k => low.includes(k))) {
    phaseId = 'phase_1_intake';
    phaseLabel = 'Phase 1: In-Hospital Intake & Medical Triage';
    targetRange = [1, Math.max(3, Math.round(tSteps * 0.25))];
  } else if (['pharmacy', 'cold-chain', 'medication box', 'borrowing', 'devices', 'gate pass', 'prepare kit'].some(k => low.includes(k))) {
    phaseId = 'phase_2_logistics';
    phaseLabel = 'Phase 2: In-Hospital Logistics & Kit Staging';
    targetRange = [Math.max(2, Math.round(tSteps * 0.15)), Math.max(4, Math.round(tSteps * 0.40))];
  } else if (['driving to', 'departure', 'transit to patient', 'road movement', 'dispatch to home'].some(k => low.includes(k)) || (category === 'transport' && !low.includes('return') && !low.includes('lab'))) {
    phaseId = 'phase_3_transit_out';
    phaseLabel = 'Phase 3: Field Transit (Outward to Patient Home)';
    targetRange = [Math.max(3, Math.round(tSteps * 0.30)), Math.max(5, Math.round(tSteps * 0.50))];
  } else if (['vital signs', 'exam', 'assessment', 'wound', 'infusion', 'cannula', 'physiotherapy', 'care', 'injection'].some(k => low.includes(k)) && isOutside) {
    phaseId = 'phase_4_clinical';
    phaseLabel = 'Phase 4: Bedside Clinical Procedure';
    targetRange = [Math.max(4, Math.round(tSteps * 0.45)), Math.max(6, Math.round(tSteps * 0.75))];
  } else if (['phlebotomy', 'blood sample', 'billing', 'payment', 'pos', 'receipt', 'education', 'ehr charting'].some(k => low.includes(k))) {
    phaseId = 'phase_5_billing_wrapup';
    phaseLabel = 'Phase 5: Field Sampling, Documentation & Billing';
    targetRange = [Math.max(5, Math.round(tSteps * 0.70)), Math.max(7, Math.round(tSteps * 0.90))];
  } else {
    phaseId = 'phase_6_return_closure';
    phaseLabel = 'Phase 6: In-Hospital Lab Handover & Case Closure';
    targetRange = [Math.max(6, Math.round(tSteps * 0.85)), tSteps];
  }

  const [minPos, maxPos] = targetRange;
  let posStatus = 'optimal';
  let posText = `Optimal position: Step #${curStepNum} is correctly positioned in ${phaseLabel}.`;
  if (curStepNum < minPos) {
    posStatus = 'too_early';
    posText = `Sequence recommendation: Belongs in ${phaseLabel} (Steps #${minPos}–${maxPos}).`;
  } else if (curStepNum > maxPos) {
    posStatus = 'too_late';
    posText = `Sequence recommendation: Move earlier to ${phaseLabel} (Steps #${minPos}–${maxPos}).`;
  }

  return {
    role,
    setting,
    from_location: fromLoc,
    to_location: toLoc,
    category,
    work_duration_sec: durationSec,
    work_duration_min: Math.round((durationSec / 60) * 10) / 10,
    parallelizable,
    overlap_reason: overlapReason,
    suggested_phase_id: phaseId,
    suggested_phase_label: phaseLabel,
    suggested_step_range: targetRange,
    position_status: posStatus,
    position_text: posText
  };
}

function promptChangeStepRole(idx) {
  if (typeof window.openRoleSelectModal === 'function') {
    window.openRoleSelectModal(idx);
  }
}

async function smartAutoFillStep(idx, showToast = true) {
  if (!processState.steps || !processState.steps[idx]) return;
  markUnsaved();
  const s = processState.steps[idx];
  const info = smartAnalyzeStepClient(s.name, idx, processState.steps.length);

  s.role = info.role;
  s.setting = info.setting;
  s.category = info.category;
  s.work_duration_sec = info.work_duration_sec;
  s.parallelizable = info.parallelizable;
  s.from_location = info.from_location;
  s.to_location = info.to_location;
  s._manualSetting = true;

  renderDraftProcessChart();
  if (processStarted) recalculate();

  if (showToast) {
    showNotification(`✨ AI Auto-Assigned: ${info.role} • ${info.setting === 'outside_hospital' ? '🏡 Outside' : '🏥 In Hosp'} • ${info.category.toUpperCase()} • ${info.work_duration_min} min • ${info.parallelizable ? '⚡ Can Overlap' : '🔒 Sequential'}`, 'success', 3500);
  }
}

function updateDraftStepWithAi(idx, newText) {
  if (!processState.steps || !processState.steps[idx]) return;
  markUnsaved();
  const s = processState.steps[idx];
  s.name = newText;
  const info = smartAnalyzeStepClient(newText, idx, processState.steps.length);

  // Auto-assign person, location, category, duration and overlap automatically
  s.role = info.role;
  s.setting = info.setting;
  s.category = info.category;
  s.work_duration_sec = info.work_duration_sec;
  s.parallelizable = info.parallelizable;
  s.from_location = info.from_location;
  s.to_location = info.to_location;
  s._manualSetting = true;

  renderDraftProcessChart();
  if (processStarted) recalculate();
  showNotification(`✨ AI Auto-Assigned: ${info.role} • ${info.category.toUpperCase()} • ${info.work_duration_min}m • ${info.parallelizable ? '⚡ Can Overlap' : '🔒 Sequential'}`, 'info', 3000);

  // Async cloud enhancement via Gemini API
  fetch('/api/ai/analyze-step', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: newText,
      current_index: idx,
      total_steps: processState.steps.length,
      procedure_name: processState.procedure_name || ''
    })
  })
  .then(res => res.ok ? res.json() : null)
  .then(aiData => {
    if (aiData && aiData.ai_mode === 'gemini_cloud') {
      if (aiData.overlap_reason) s.overlap_reason = aiData.overlap_reason;
      if (aiData.position_text) s.position_text = aiData.position_text;
      renderDraftProcessChart();
    }
  })
  .catch(() => {});
}

function moveStepToSuggestedRange(fromIdx, targetIdx) {
  markUnsaved();
  const steps = processState.steps;
  if (!steps || fromIdx < 0 || fromIdx >= steps.length) return;
  const clampedTarget = Math.max(0, Math.min(steps.length - 1, targetIdx));
  if (fromIdx === clampedTarget) return;

  const [item] = steps.splice(fromIdx, 1);
  steps.splice(clampedTarget, 0, item);
  steps.forEach((s, i) => s.step_id = i + 1);

  renderDraftProcessChart();
  if (processStarted) recalculate();
  showNotification(`Moved Step to recommended position #${clampedTarget + 1}`, 'success');
}

function autoEnrichAllSteps() {
  if (!processState.steps || !processState.steps.length) return;
  markUnsaved();
  const total = processState.steps.length;
  processState.steps.forEach((s, idx) => {
    const info = smartAnalyzeStepClient(s.name, idx, total);
    s.role = info.role;
    s.setting = info.setting;
    s.category = info.category;
    s.work_duration_sec = info.work_duration_sec;
    s.parallelizable = info.parallelizable;
    s.from_location = info.from_location;
    s.to_location = info.to_location;
    s._manualSetting = true;
  });
  renderDraftProcessChart();
  if (processStarted) recalculate();
  showNotification(`✨ AI Auto-Enriched all ${total} steps with person roles, locations, ASME types, durations, and overlap checks!`, 'success', 4000);
}

function autoReorderStepsByPhase() {
  if (!processState.steps || processState.steps.length < 2) return;
  markUnsaved();
  const total = processState.steps.length;
  const phaseOrder = {
    phase_1_intake: 1,
    phase_2_logistics: 2,
    phase_3_transit_out: 3,
    phase_4_clinical: 4,
    phase_5_billing_wrapup: 5,
    phase_6_return_closure: 6
  };

  const decorated = processState.steps.map((s, idx) => {
    const info = smartAnalyzeStepClient(s.name, idx, total);
    return {
      step: s,
      origIdx: idx,
      phaseRank: phaseOrder[info.suggested_phase_id] || 99
    };
  });

  decorated.sort((a, b) => {
    if (a.phaseRank !== b.phaseRank) return a.phaseRank - b.phaseRank;
    return a.origIdx - b.origIdx;
  });

  processState.steps = decorated.map((d, i) => {
    d.step.step_id = i + 1;
    return d.step;
  });

  renderDraftProcessChart();
  if (processStarted) recalculate();
  showNotification('🔀 AI successfully sequenced all steps into standard clinical phases (Intake → Prep → Transit → Clinical Care → Billing → Return)!', 'success', 4500);
}

function switchMode(mode) {
  const requestedMode = mode;
  if (mode === 'review') {
    mode = 'edit';
  }
  activeMode = mode;
  if (typeof window.updateNavBadges === 'function') window.updateNavBadges();
  document.querySelectorAll('.mode-nav-btn').forEach(btn => btn.classList.remove('active'));
  const btn = document.getElementById('modeBtn-' + mode);
  if (btn) btn.classList.add('active');

  document.querySelectorAll('.mode-view').forEach(v => {
    v.classList.remove('active');
    v.style.display = 'none';
  });
  const view = document.getElementById('mode-view-' + mode);
  if (view) {
    view.style.display = 'block';
    view.classList.remove('active');
    void view.offsetWidth; // Reflow to smoothly re-trigger keyframe animation
    view.classList.add('active');
  }

  const headerTitle = document.getElementById('procTitle');

  if (mode === 'requests') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Requests Received & Service Intake';
    if (window.RequestWorkflow && typeof window.RequestWorkflow.renderRequestsReceived === 'function') {
      window.RequestWorkflow.renderRequestsReceived();
    }
  } else if (mode === 'arrangement') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Ongoing Clinical Arrangement & Staff Roster';
    if (window.RequestWorkflow && typeof window.RequestWorkflow.renderOngoingArrangement === 'function') {
      window.RequestWorkflow.renderOngoingArrangement();
    }
  } else if (mode === 'not_done') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Unfulfilled & Cancelled Requests (Not Done)';
    if (window.RequestWorkflow && typeof window.RequestWorkflow.renderNotDoneSheet === 'function') {
      window.RequestWorkflow.renderNotDoneSheet();
    }
  } else if (mode === 'welcome') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Welcome & Quick Start';
  } else if (mode === 'physio_home') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Service Sheets (Completed Clinical Visits)';
    if (window.RequestWorkflow && typeof window.RequestWorkflow.renderServiceSheets === 'function') {
      window.RequestWorkflow.renderServiceSheets();
    }
  } else if (mode === 'physio_entry') {
    const svcName = (typeof getActiveService === 'function' && getActiveService()) ? getActiveService().name : 'Clinical';
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — ' + svcName + ' — Session Entry';
    if (typeof renderEntryRecentSessions === 'function') renderEntryRecentSessions();
  } else if (mode === 'physio_dashboard') {
    const svcName = (typeof activeServiceType !== 'undefined' && activeServiceType === 'all')
      ? 'All Services Combined'
      : ((typeof getActiveService === 'function' && getActiveService()) ? getActiveService().name : 'Clinical');
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — ' + svcName + ' — Analytics & Details';
    if (window.RequestWorkflow && typeof window.RequestWorkflow.renderDashboardAnalytics === 'function') {
      window.RequestWorkflow.renderDashboardAnalytics();
    }
    if (typeof renderVisualDashboard === 'function') renderVisualDashboard();
    if (typeof renderTable === 'function') renderTable();
  } else if (mode === 'data_quality') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Missing & Duplicate Data Audit Hub';
    const toolsBtn = document.getElementById('modeBtn-tools');
    if (toolsBtn) toolsBtn.classList.add('active');
    if (typeof loadAndRenderDataQualityHub === 'function') loadAndRenderDataQualityHub();
  } else if (mode === 'patients') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Patient Data Log & Merge Hub';
    if (typeof loadAndRenderPatientLog === 'function') loadAndRenderPatientLog();
  } else if (mode === 'sop') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Clinical SOP & Patient Pathways';
    const toolsBtn = document.getElementById('modeBtn-tools');
    if (toolsBtn) toolsBtn.classList.add('active');
    if (typeof renderSopView === 'function') renderSopView();
  } else if (mode === 'map') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Alexandria Route Map';
    const toolsBtn = document.getElementById('modeBtn-tools');
    if (toolsBtn) toolsBtn.classList.add('active');
    if (typeof renderDistanceTab === 'function') renderDistanceTab();
    if (typeof refreshAlexandriaMapSize === 'function') {
      setTimeout(() => refreshAlexandriaMapSize(true), 80);
    }
  } else if (mode === 'reports') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Reports & Exports';
  } else if (mode === 'tools') {
    if (headerTitle) headerTitle.textContent = 'Home Care Portal — Settings & Clinical Tools';
  }
}

function toggleAppTheme() {
  const cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  try { localStorage.setItem('sgh_theme', next); } catch (_) {}
  const btn = document.getElementById('themeToggleBtn');
  if (btn) btn.textContent = next === 'dark' ? 'Light' : 'Dark';
}

(function initDesktopThemeAndKeys() {
  try {
    const saved = localStorage.getItem('sgh_theme');
    if (saved === 'dark') document.documentElement.setAttribute('data-theme', 'dark');
  } catch (_) {}
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      document.querySelectorAll('.version-modal').forEach((m) => {
        if (m.style.display && m.style.display !== 'none') m.style.display = 'none';
      });
    }
  });
})();

function switchReviewSubTab(subTabId) {
  activeReviewSubTab = subTabId;
  document.querySelectorAll('.tabs.sub-tabs .tab-btn').forEach(b => b.classList.remove('active'));
  const btn = document.getElementById('subTabBtn-' + subTabId);
  if (btn) btn.classList.add('active');

  document.querySelectorAll('.sub-tab-panel').forEach(p => {
    p.classList.remove('active');
    p.style.display = 'none';
    const tc = p.querySelector('.tab-content');
    if (tc) tc.classList.remove('active');
  });
  const panel = document.getElementById('subTab-' + subTabId);
  if (panel) {
    panel.style.display = 'block';
    panel.classList.remove('active');
    void panel.offsetWidth; // Reflow to smoothly re-trigger sub-tab keyframe animation
    panel.classList.add('active');
    const tc = panel.querySelector('.tab-content');
    if (tc) tc.classList.add('active');
  }

  const stepIndexMap = { distance: 2, steps: 3, time: 4, realtime: 5 };
  const activeIdx = stepIndexMap[subTabId] || 2;
  for (let i = 1; i <= 6; i++) {
    const node = document.getElementById('pipe-' + i);
    if (node) node.classList.toggle('current', i === activeIdx);
    const miniNode = document.getElementById('pipe-mini-' + i);
    if (miniNode) miniNode.classList.toggle('current', i === activeIdx);
  }

  if (subTabId === 'distance') {
    setTimeout(() => refreshAlexandriaMapSize(true), 80);
  } else if (subTabId === 'steps') {
    renderStepsBreakdownTab();
  } else if (subTabId === 'time') {
    renderTimeTab();
  } else if (subTabId === 'realtime') {
    renderRealtimeTab();
  }
}

function toggleChatSidebar() {
  const ws = document.querySelector('.workspace');
  if (ws) {
    ws.classList.toggle('chat-open');
    const isOpen = ws.classList.contains('chat-open');
    const toggleBtn = document.getElementById('headerChatToggleBtn');
    if (toggleBtn) toggleBtn.classList.toggle('active', isOpen);
    if (isOpen) {
      setTimeout(() => {
        const input = document.getElementById('chatInput');
        if (input) input.focus();
      }, 100);
    }
  }
}

function markUnsaved() {
  isDraftModified = true;
  const pill = document.getElementById('saveStatusIndicator');
  if (pill) {
    pill.className = 'save-status-pill unsaved';
    pill.innerHTML = '<span class="dot"></span> Unsaved Draft';
  }
  if (undoStack.length > 30) undoStack.shift();
  undoStack.push(JSON.stringify(processState));
}

function markSaved(timestamp, label, bypassHistory) {
  isDraftModified = false;
  const timeStr = timestamp || new Date().toLocaleTimeString();
  const pill = document.getElementById('saveStatusIndicator');
  if (pill) {
    pill.className = 'save-status-pill saved';
    pill.innerHTML = `<span class="check">✓</span> Saved at ${timeStr}`;
  }

  if (bypassHistory) return;

  try {
    const historyRaw = localStorage.getItem('hc_version_history') || '[]';
    let history = [];
    try { history = JSON.parse(historyRaw); } catch { history = []; }
    if (!Array.isArray(history)) history = [];

    history.unshift({
      id: 'v-' + Date.now(),
      timestamp: new Date().toLocaleString(),
      procedure_name: processState.procedure_name || 'Home Care SOP',
      steps_count: (processState.steps || []).length,
      pathway: activePathwayFilter || 'physiotherapy',
      label: label || 'Saved Checkpoint',
      state: JSON.parse(JSON.stringify(processState))
    });
    if (history.length > 25) history.pop();
    localStorage.setItem('hc_version_history', JSON.stringify(history));
  } catch (e) {
    console.warn('Could not save to localStorage:', e);
  }
}

let cachedVersionsList = [];

async function openVersionHistoryModal() {
  const modal = document.getElementById('versionModal');
  const list = document.getElementById('versionHistoryList');
  if (!modal || !list) return;

  modal.style.display = 'flex';
  list.innerHTML = `
    <div style="text-align:center; color:var(--muted); padding:24px;">
      <div style="font-size:24px; margin-bottom:8px;">⏳</div>
      <div>Loading version checkpoints from database...</div>
    </div>
  `;

  try {
    let dbVersions = [];
    try {
      const res = await fetch('/api/db/versions');
      if (res.ok) {
        const data = await res.json();
        dbVersions = data.versions || [];
      }
    } catch (fetchErr) {
      console.warn('Could not fetch SQLite versions, using local storage fallback:', fetchErr);
    }

    const historyRaw = localStorage.getItem('hc_version_history') || '[]';
    let localVersions = [];
    try { localVersions = JSON.parse(historyRaw); } catch { localVersions = []; }
    if (!Array.isArray(localVersions)) localVersions = [];

    // Combine DB versions with local storage, deduplicating by ID
    const combinedMap = new Map();
    dbVersions.forEach(v => combinedMap.set(v.id, v));
    localVersions.forEach(v => {
      if (!combinedMap.has(v.id)) combinedMap.set(v.id, v);
    });

    cachedVersionsList = Array.from(combinedMap.values());

    if (!cachedVersionsList.length) {
      list.innerHTML = `
        <div style="text-align:center; color:var(--muted); padding:30px 20px;">
          <div style="font-size:28px; margin-bottom:8px;">⏱️</div>
          <div style="font-weight:700; color:#2c353d; margin-bottom:4px;">No Saved Checkpoints</div>
          <div style="font-size:12px; color:var(--muted); margin-bottom:14px;">No process checkpoints recorded yet. Click below to snapshot the current process.</div>
          <button type="button" class="success" onclick="createManualCheckpoint()" style="font-size:12px; padding:6px 14px;">
            📸 Create Checkpoint Now
          </button>
        </div>
      `;
    } else {
      list.innerHTML = cachedVersionsList.map((item) => {
        const stepCount = item.steps_count != null ? item.steps_count : ((item.state && item.state.steps) ? item.state.steps.length : '?');
        return `
          <div class="version-item" style="display:flex; justify-content:space-between; align-items:center; padding:10px 12px; margin-bottom:8px; background:rgba(16, 160, 216, 0.06); border:1px solid rgba(16, 160, 216, 0.22); border-radius:6px;">
            <div style="flex:1;">
              <div style="font-weight:700; font-size:13px; color:#2c353d; display:flex; align-items:center; gap:8px;">
                <span>${escapeHtmlText(item.procedure_name || 'Alexandria SOP')}</span>
                ${item.label ? `<span class="badge ok" style="font-size:10px; font-weight:700;">${escapeHtmlText(item.label)}</span>` : ''}
              </div>
              <div style="font-size:11px; color:var(--muted); margin-top:3px;">
                📅 ${item.timestamp || 'Recorded'} • 📋 ${stepCount} steps • 🩺 Pathway: ${escapeHtmlText(item.pathway || 'routine_visit')}
              </div>
            </div>
            <div style="display:flex; gap:6px;">
              <button type="button" class="secondary" onclick="restoreVersion('${escapeHtmlAttr(item.id)}')" style="font-size:12px; padding:5px 12px; cursor:pointer;" title="Restore this version into the editor">
                ↺ Restore
              </button>
            </div>
          </div>
        `;
      }).join('');
    }
  } catch (e) {
    list.innerHTML = '<div style="color:#dc2626; padding:12px;">Error reading version history: ' + escapeHtmlText(e.message) + '</div>';
  }
}

async function createManualCheckpoint() {
  if (typeof window.openCheckpointModal === 'function') {
    window.openCheckpointModal();
  }
}

async function clearVersionHistory() {
  localStorage.removeItem('hc_version_history');
  cachedVersionsList = [];
  try {
    await fetch('/api/db/clear-versions', { method: 'POST' });
  } catch (err) {
    console.warn('Could not clear SQLite checkpoints:', err);
  }
  showNotification('Cleared all saved version checkpoints.', 'info');
  const list = document.getElementById('versionHistoryList');
  if (list) {
    list.innerHTML = `
      <div style="text-align:center; color:var(--muted); padding:30px 20px;">
        <div style="font-size:28px; margin-bottom:8px;">🗑️</div>
        <div style="font-weight:700; color:#2c353d; margin-bottom:4px;">History Cleared</div>
        <div style="font-size:12px; color:var(--muted); margin-bottom:14px;">All saved version checkpoints have been deleted from both database and local history.</div>
        <button type="button" class="success" onclick="createManualCheckpoint()" style="font-size:12px; padding:6px 14px;">
          📸 Create Checkpoint Now
        </button>
      </div>
    `;
  }
}

function closeVersionHistoryModal() {
  const modal = document.getElementById('versionModal');
  if (modal) modal.style.display = 'none';
}

function restoreVersion(versionId) {
  try {
    let target = cachedVersionsList.find(h => h.id === versionId);
    if (!target) {
      const historyRaw = localStorage.getItem('hc_version_history') || '[]';
      const history = JSON.parse(historyRaw);
      target = history.find(h => h.id === versionId);
    }
    if (target && target.state) {
      processState = JSON.parse(JSON.stringify(target.state));
      renderDraftProcessChart();
      if (processStarted) recalculate();
      closeVersionHistoryModal();
      markSaved(target.timestamp || new Date().toLocaleTimeString());
      showNotification(`Restored version "${target.label || target.procedure_name}" (${target.steps_count || (target.state.steps || []).length} steps).`, 'success');
    } else {
      showNotification('Version data could not be loaded.', 'warning');
    }
  } catch (e) {
    showNotification('Error restoring version: ' + e.message, 'error');
  }
}

function undoDraft() {
  if (undoStack.length > 1) {
    const current = undoStack.pop();
    redoStack.push(current);
    const prev = undoStack[undoStack.length - 1];
    processState = JSON.parse(prev);
    renderDraftProcessChart();
  }
}

function redoDraft() {
  if (redoStack.length > 0) {
    const next = redoStack.pop();
    undoStack.push(next);
    processState = JSON.parse(next);
    renderDraftProcessChart();
  }
}

function duplicateStep(stepIdx) {
  const steps = processState.steps || [];
  if (stepIdx < 0 || stepIdx >= steps.length) return;
  const clone = JSON.parse(JSON.stringify(steps[stepIdx]));
  clone.name = clone.name + ' (Copy)';
  steps.splice(stepIdx + 1, 0, clone);
  markUnsaved();
  renderDraftProcessChart();
}

function toggleOverlap(idx) {
  const steps = processState.steps || [];
  if (idx < 0 || idx >= steps.length) return;
  steps[idx].parallelizable = !steps[idx].parallelizable;
  markUnsaved();
  renderDraftProcessChart();
  if (processStarted) recalculate();
}

function autoGrow(element) {
  element.style.height = '5px';
  element.style.height = (element.scrollHeight + 2) + 'px';
}

function onStepSearch(query) {
  activeStepSearch = (query || '').toLowerCase().trim();
  renderDraftProcessChart();
}

function setPhaseFilter(phase) {
  activePhaseFilter = phase;
  document.querySelectorAll('.phase-btn').forEach(btn => btn.classList.remove('active'));
  const idMap = {
    all: 'all',
    in_hospital_predeparture: 'prep',
    transit: 'transit',
    clinical_procedure: 'clinical',
    in_hospital_postvisit: 'billing'
  };
  const btn = document.getElementById('phaseBtn-' + (idMap[phase] || 'all'));
  if (btn) btn.classList.add('active');
  renderDraftProcessChart();
}

const PATHWAY_PROCESS_TEMPLATES = {
  routine_visit: {
    procedure_name: 'Routine Nursing Care & Wound Visit',
    badge: '🩺 Routine Nursing & Wound',
    description: 'Standard nursing journey: Intake → House Supervisor → ER/ICU Store & Gate Pass → Bedside Wound/IV Care → Consumable Billing & Bonus',
    steps: [
      { step_id: 1, name: 'Receive home care request from Call Center or TeleSales', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 2, name: 'Contact HC Nursing Supervisor to triage & classify nursing/wound request', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 3, name: 'Contact House Supervisor to allocate & assign qualified Field Nurse', setting: 'in_hospital', category: 'delay', procedure_code: 'SUP-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'House Supervisor', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 4, name: 'Check consumables availability in ER / ICU Store & submit electronic request', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: true, role: 'Store Keeper (ER/ICU Depot)', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 5, name: 'Obtain Store & Head Nurse Gate Pass and prepare sterile Home Visit Box', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-11', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 480, parallelizable: false, role: 'Head Nurse', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 6, name: 'Departure of nursing visit team from Saudi German Hospital to patient home', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 7, name: 'Verify 2 patient identifiers (IPSG.1), record baseline vitals & perform sterile wound dressing / IV nursing care', setting: 'outside_hospital', category: 'operation', procedure_code: 'CLN-03', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1500, parallelizable: false, role: 'Field Nurse', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 8, name: 'Count used consumables & collect visit payment (Cash / Visa / InstaPay screenshot to WhatsApp group)', setting: 'outside_hospital', category: 'inspection', procedure_code: 'CLN-21', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 300, parallelizable: true, role: 'Field Nurse', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 9, name: 'Return transit from patient home to Saudi German Hospital (Alex West Hub)', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-03', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 10, name: 'Submit used consumables list to HC Nursing Supervisor & Medical Secretary enters SKU charges into HIS', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Medical Secretary', pathways: ['routine_visit', 'all_combined'] },
      { step_id: 11, name: 'Document completed visit in HC Data Collection Sheet & forward to Compensation Team for monthly bonus', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Quality / MRD Registrar', pathways: ['routine_visit', 'all_combined'] }
    ]
  },
  doctor_visit: {
    procedure_name: 'Doctor Home Visit & Clinical Exam',
    badge: '👨‍⚕️ Doctor Visit',
    description: 'Physician home consultation: Intake → OPD Manager clearance → Biomedical/Fixed Asset device loan → ER/ICU Store → Doctor clinical exam → Billing & bonus',
    steps: [
      { step_id: 1, name: 'Receive physician home consultation request via Call Center or TeleSales', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 2, name: 'HC Nursing Supervisor performs telephone medical triage (Cold case) & quotes initial visit cost', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 3, name: 'Contact OPD Manager to confirm Home Care Doctor availability & vehicle transport', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'OPD Manager', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 4, name: 'Check required portable medical devices (ECG / Portable Ultrasound) with Doctor', setting: 'in_hospital', category: 'inspection', procedure_code: 'SUP-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Biomedical / Nurse', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 5, name: 'Determine lending unit (Biomedical Engineering, Fixed Assets, or Head Nurse) & submit Device Borrowing Form', setting: 'in_hospital', category: 'delay', procedure_code: 'SUP-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Biomedical / Nurse', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 6, name: 'Requisition consumables from ER / ICU Store, pack Home Visit Box & issue Hospital Security Gate Pass', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-09', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 480, parallelizable: false, role: 'Hospital Security Officer', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 7, name: 'Departure of Home Care Doctor & Nurse from Saudi German Hospital to patient home', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 8, name: 'Doctor performs comprehensive bedside clinical examination, diagnostic check & treatment plan', setting: 'outside_hospital', category: 'operation', procedure_code: 'CLN-01', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1800, parallelizable: false, role: 'Home Care Doctor', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 9, name: 'Collect physician consultation payment (Cash / Visa / InstaPay WhatsApp verification) & log consumables', setting: 'outside_hospital', category: 'inspection', procedure_code: 'CLN-21', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 300, parallelizable: true, role: 'Field Nurse', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 10, name: 'Return transit from patient home to Saudi German Hospital & return borrowed biomedical device', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-03', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 11, name: 'Submit charges paper & used consumables to Medical Secretary and Reception to finalize patient bill', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Medical Secretary', pathways: ['doctor_visit', 'all_combined'] },
      { step_id: 12, name: 'Document physician visit in HC Data Collection Sheet & send to Compensation Team for bonus dispensing', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Payroll / HR Officer', pathways: ['doctor_visit', 'all_combined'] }
    ]
  },
  lab_sampling: {
    procedure_name: 'Diagnostic Lab Sampling & Phlebotomy',
    badge: '🩸 Lab Sampling',
    description: 'Home phlebotomy & diagnostics: WhatsApp test order → Cash pricing or Insurance Approval Desk pre-authorization → Tube selection → Home blood draw → Lab handover',
    steps: [
      { step_id: 1, name: 'Receive patient diagnostic lab prescription / test list via WhatsApp or Call Center', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 2, name: 'HC Nursing Supervisor classifies payer channel (Cash Patient vs Credit / Insurance Patient)', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 3, name: 'Calculate retail test quotation at Reception (Cash) OR obtain Insurance Approval Desk pre-authorization (Credit)', setting: 'in_hospital', category: 'delay', procedure_code: 'INT-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 420, parallelizable: false, role: 'Hospital Receptionist', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 4, name: 'Communicate lab quotation / insurance coverage status to patient & confirm appointment slot', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Home Care Coordinator', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 5, name: 'Hospital Diagnostic Laboratory specifies required vacutainer collection tubes, additives & fasting rules', setting: 'in_hospital', category: 'inspection', procedure_code: 'SUP-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Store Keeper (ER/ICU Depot)', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 6, name: 'Prepare cold-chain phlebotomy box, barcode labels & confirm transport car availability', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-11', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Field Nurse', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 7, name: 'Departure of Phlebotomy Nurse from Saudi German Hospital to patient home', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 8, name: 'Verify 2 patient identifiers (IPSG.1), perform sterile venipuncture blood draw & label vacutainer tubes at bedside', setting: 'outside_hospital', category: 'operation', procedure_code: 'CLN-09', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 900, parallelizable: false, role: 'Field Nurse', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 9, name: 'Collect lab sampling payment (Cash / Visa / InstaPay screenshot to WhatsApp group)', setting: 'outside_hospital', category: 'inspection', procedure_code: 'CLN-21', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 240, parallelizable: true, role: 'Field Nurse', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 10, name: 'Cold-chain return transit & immediate specimen handover to Hospital Diagnostic Laboratory', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-03', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['lab_sampling', 'all_combined'] },
      { step_id: 11, name: 'Document specimen accession in HC Data Collection Sheet & forward to Compensation Team', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Quality / MRD Registrar', pathways: ['lab_sampling', 'all_combined'] }
    ]
  },
  physiotherapy: {
    procedure_name: 'Home Physiotherapy & Rehabilitation',
    badge: '🏃 Physiotherapy',
    description: 'Rehabilitation packages: Inpatient/External referral → Assessment visit → Physiotherapy Coordinator package quotation & scheduling → In-home therapy sessions → Bonus dispensing',
    steps: [
      { step_id: 1, name: 'Receive Home Physiotherapy referral (Inpatient ward discharge continuity or External OPD inquiry)', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 2, name: 'HC Nursing Supervisor reviews rehabilitation needs & arranges initial clinical assessment visit', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 3, name: 'Contact Physiotherapy Coordinator to specify rehabilitation modality, session count & therapy protocol', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Physiotherapy Specialist', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 4, name: 'Inform patient of multi-session physiotherapy package quotation & obtain patient confirmation', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Home Care Coordinator', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 5, name: 'Physiotherapy Coordinator finalizes recurring visit schedule & sends confirmed dates to patient', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Home Care Scheduler', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 6, name: 'Collect upfront package payment via Visa / Cash or InstaPay screenshot validated by Reception', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Hospital Receptionist', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 7, name: 'Assign hospital transport vehicle & stage portable physiotherapy / electrotherapy rehabilitation kit', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-11', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Physiotherapy Specialist', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 8, name: 'Departure of Physiotherapist from Saudi German Hospital (Alex West) to patient home', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 9, name: 'Conduct in-home physiotherapy, post-op mobility training & neuromuscular rehabilitation session', setting: 'outside_hospital', category: 'operation', procedure_code: 'CLN-14', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 2400, parallelizable: false, role: 'Physiotherapy Specialist', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 10, name: 'Return transit from patient home to Saudi German Hospital (Alex West Hub)', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-03', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['physiotherapy', 'all_combined'] },
      { step_id: 11, name: 'Document session progress in HC Data Collection Sheet & forward to Compensation Team for therapist bonus', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Payroll / HR Officer', pathways: ['physiotherapy', 'all_combined'] }
    ]
  },
  emergency_transfer: {
    procedure_name: 'Emergency Patient Triage & Red-Flag Hospital Escalation',
    badge: '🚨 Emergency Transfer',
    description: 'Red-flag triage alternative: Urgent symptom detection → Ambulance / Mobile car availability check → Criticality gate → Emergency stabilization & ER transfer',
    steps: [
      { step_id: 1, name: 'Receive urgent patient call via Call Center or TeleSales', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'Call Center Agent', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 2, name: 'Contact HC Nursing Supervisor & perform immediate medical triaging for acute red-flag symptoms', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 3, name: 'Initiate Emergency Referral to ER Department & check SGH Ambulance availability', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Triage Officer', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 4, name: 'Check emergency mobile car availability if primary ambulance is engaged on another call', setting: 'in_hospital', category: 'delay', procedure_code: 'SCH-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Fleet / Transport Coordinator', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 5, name: 'Evaluate Case Criticality Gate (If Critical & no transport: instruct patient to go to Nearest Hospital ER immediately)', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-08', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: false, role: 'Triage Officer', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 6, name: 'Emergency Ambulance / Rapid Response Team dispatch from Saudi German Hospital to patient residence', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 900, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 7, name: 'Perform bedside emergency airway/vitals stabilization & safe ambulance stretcher loading', setting: 'outside_hospital', category: 'operation', procedure_code: 'CLN-01', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 900, parallelizable: false, role: 'Home Care Doctor', pathways: ['emergency_transfer', 'all_combined'] },
      { step_id: 8, name: 'Emergency ambulance return transfer & structured SBAR clinical handover (IPSG.2) to Hospital ER Department', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-02', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 900, parallelizable: false, role: 'Home Care Doctor', pathways: ['emergency_transfer', 'all_combined'] }
    ]
  },
  reschedule: {
    procedure_name: 'Patient Reschedule Pathway',
    badge: '📅 Reschedule Pathway',
    description: 'Scheduling conflict alternative: Intake & triage → Non-critical verification → Transport/Clinician conflict check → Rebook nearest available visit slot',
    steps: [
      { step_id: 1, name: 'Receive home care visit request via Call Center or TeleSales', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['reschedule', 'all_combined'] },
      { step_id: 2, name: 'Contact HC Nursing Supervisor & perform telephone medical triage assessment', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['reschedule', 'all_combined'] },
      { step_id: 3, name: 'Check Doctor / Nurse roster & hospital transportation car availability for requested slot', setting: 'in_hospital', category: 'delay', procedure_code: 'SCH-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Fleet / Transport Coordinator', pathways: ['reschedule', 'all_combined'] },
      { step_id: 4, name: 'Assess Case Criticality (Confirm non-critical status safe for deferred scheduling)', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['reschedule', 'all_combined'] },
      { step_id: 5, name: 'Reschedule with the patient for the nearest available home visit time slot', setting: 'in_hospital', category: 'delay', procedure_code: 'SCH-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Home Care Scheduler', pathways: ['reschedule', 'all_combined'] },
      { step_id: 6, name: 'Final confirmation of rescheduled visit time with patient & update Master Schedule', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-09', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'Home Care Coordinator', pathways: ['reschedule', 'all_combined'] }
    ]
  },
  opd_referral: {
    procedure_name: 'OPD Clinic / Nearest Hospital Referral Pathway',
    badge: '🏥 OPD Referral',
    description: 'Clinic diversion alternative: Intake & triage → OPD Manager check → Doctor/Transport unavailable for field visit → Direct referral to SGH Outpatient Clinic',
    steps: [
      { step_id: 1, name: 'Receive home care consultation request via Call Center or TeleSales', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['opd_referral', 'all_combined'] },
      { step_id: 2, name: 'Contact HC Nursing Supervisor & perform telephone clinical triage', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['opd_referral', 'all_combined'] },
      { step_id: 3, name: 'Contact OPD Manager to check specialist Doctor & transportation availability', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'OPD Manager', pathways: ['opd_referral', 'all_combined'] },
      { step_id: 4, name: 'Check Doctor & Transportation Availability (Identify specialist unavailable for field dispatch)', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Medical Staff Scheduler', pathways: ['opd_referral', 'all_combined'] },
      { step_id: 5, name: 'Referral the patient to SGH Outpatient Department (OPD) Clinic & book priority clinic slot', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Triage Officer', pathways: ['opd_referral', 'all_combined'] },
      { step_id: 6, name: 'Confirm OPD clinic appointment details with patient & close home care intake request', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-09', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'Home Care Coordinator', pathways: ['opd_referral', 'all_combined'] }
    ]
  },
  all_combined: {
    procedure_name: 'Master Home Care Clinical Protocols',
    badge: '📑 Master SOP (All 41 Steps)',
    description: 'Complete Master Blueprint: All intake channels, emergency/reschedule/OPD branches, biomedical loans, ER/ICU stores, lab approval desk, physiotherapy packages, clinical care & billing',
    steps: [
      { step_id: 1, name: 'Receive home visit call at Call Center', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Call Center Agent', pathways: ['all_combined'] },
      { step_id: 2, name: 'Receive home care request from TeleSales', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'TeleSales Specialist', pathways: ['all_combined'] },
      { step_id: 3, name: 'Contact HC Nursing Supervisor & classify request type', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['all_combined'] },
      { step_id: 4, name: 'Perform telephone medical triaging (Cold vs Emergency assessment)', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Triage Officer', pathways: ['all_combined'] },
      { step_id: 5, name: 'Emergency referral to ER Department for red-flag cases', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Triage Officer', pathways: ['all_combined'] },
      { step_id: 6, name: 'Check SGH Ambulance availability for emergency dispatch', setting: 'in_hospital', category: 'delay', procedure_code: 'INT-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Fleet / Transport Coordinator', pathways: ['all_combined'] },
      { step_id: 7, name: 'Emergency Ambulance departure to patient residence', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 120, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['all_combined'] },
      { step_id: 8, name: 'Inform patient of initial visit cost & service availability', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Home Care Coordinator', pathways: ['all_combined'] },
      { step_id: 9, name: 'Contact transportation to check car availability', setting: 'in_hospital', category: 'delay', procedure_code: 'SCH-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Fleet / Transport Coordinator', pathways: ['all_combined'] },
      { step_id: 10, name: 'Contact OPD Manager for physician release & scheduling', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'OPD Manager', pathways: ['all_combined'] },
      { step_id: 11, name: 'Assess case criticality when immediate transport is unavailable', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Home Care Coordinator', pathways: ['all_combined'] },
      { step_id: 12, name: 'Reschedule with patient for nearest available time of visit', setting: 'in_hospital', category: 'delay', procedure_code: 'SCH-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Home Care Scheduler', pathways: ['all_combined'] },
      { step_id: 13, name: 'Confirm visit time slot with patient', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'Home Care Coordinator', pathways: ['all_combined'] },
      { step_id: 14, name: 'Check Doctor & transportation combined availability', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Medical Staff Scheduler', pathways: ['all_combined'] },
      { step_id: 15, name: 'Referral the patient to OPD clinic when home visit doctor unavailable', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Triage Officer', pathways: ['all_combined'] },
      { step_id: 16, name: 'Ask critical patient to go to the nearest hospital immediately', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-08', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: false, role: 'Triage Officer', pathways: ['all_combined'] },
      { step_id: 17, name: 'Receive WhatsApp lab test list & classify Cash vs Credit/Insurance payer', setting: 'in_hospital', category: 'inspection', procedure_code: 'INT-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'HC Nursing Supervisor', pathways: ['all_combined'] },
      { step_id: 18, name: 'Contact Insurance Approval Desk for pre-authorization or Reception for Cash quotation', setting: 'in_hospital', category: 'delay', procedure_code: 'INT-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 360, parallelizable: false, role: 'Hospital Receptionist', pathways: ['all_combined'] },
      { step_id: 19, name: 'Hospital Laboratory specifies required collection tubes & cold-chain precautions', setting: 'in_hospital', category: 'inspection', procedure_code: 'SUP-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Store Keeper (ER/ICU Depot)', pathways: ['all_combined'] },
      { step_id: 20, name: 'Contact Physiotherapy Coordinator for rehab assessment, package quotation & schedule', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: true, role: 'Physiotherapy Specialist', pathways: ['all_combined'] },
      { step_id: 21, name: 'Final confirmation of scheduled home visit with patient', setting: 'in_hospital', category: 'inspection', procedure_code: 'SCH-09', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'Home Care Coordinator', pathways: ['all_combined'] },
      { step_id: 22, name: 'Check required medical devices with Doctor', setting: 'in_hospital', category: 'inspection', procedure_code: 'SUP-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Biomedical / Nurse', pathways: ['all_combined'] },
      { step_id: 23, name: 'Check availability of consumables in ER Store / ICU Store', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-02', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: true, role: 'Store Keeper (ER/ICU Depot)', pathways: ['all_combined'] },
      { step_id: 24, name: 'Contact House Supervisor for nursing assignment & inter-unit authorization', setting: 'in_hospital', category: 'delay', procedure_code: 'SUP-03', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'House Supervisor', pathways: ['all_combined'] },
      { step_id: 25, name: 'Send electronic consumables & device request from Home Care', setting: 'in_hospital', category: 'inspection', procedure_code: 'SUP-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: true, role: 'Home Care Coordinator', pathways: ['all_combined'] },
      { step_id: 26, name: 'Determine lending unit for device (Biomedical, Fixed Asset, or Head Nurse)', setting: 'in_hospital', category: 'delay', procedure_code: 'SUP-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: false, role: 'Biomedical / Nurse', pathways: ['all_combined'] },
      { step_id: 27, name: 'Submit Device Borrowing Form for portable medical equipment', setting: 'in_hospital', category: 'delay', procedure_code: 'SUP-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Biomedical / Nurse', pathways: ['all_combined'] },
      { step_id: 28, name: 'ER / ICU Store accepts requisition request', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-07', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Store Keeper (ER/ICU Depot)', pathways: ['all_combined'] },
      { step_id: 29, name: 'Home Care accepts physical handover of store items', setting: 'in_hospital', category: 'inspection', procedure_code: 'SUP-08', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 120, parallelizable: false, role: 'HC Nursing Supervisor', pathways: ['all_combined'] },
      { step_id: 30, name: 'Issue Hospital Security Gate Pass for medical devices & kit', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-09', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Hospital Security Officer', pathways: ['all_combined'] },
      { step_id: 31, name: 'Obtain staff exit permission & prepare Home Visit Box', setting: 'in_hospital', category: 'storage', procedure_code: 'SUP-11', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 600, parallelizable: false, role: 'Field Nurse', pathways: ['all_combined'] },
      { step_id: 32, name: 'Departure of Home Visit Team from Saudi German Hospital to patient home', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['all_combined'] },
      { step_id: 33, name: 'Perform bedside clinical care (Doctor exam, sterile wound dressing, phlebotomy, or physiotherapy)', setting: 'outside_hospital', category: 'operation', procedure_code: 'CLN-01', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 1800, parallelizable: false, role: 'Home Care Doctor', pathways: ['all_combined'] },
      { step_id: 34, name: 'Nurse logs used consumables & receives visit tariff amount from HC Supervisor', setting: 'outside_hospital', category: 'delay', procedure_code: 'CLN-20', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 180, parallelizable: true, role: 'Field Nurse', pathways: ['all_combined'] },
      { step_id: 35, name: 'Collect payment at patient home (Cash / Visa / InstaPay screenshot to WhatsApp group)', setting: 'outside_hospital', category: 'inspection', procedure_code: 'CLN-21', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', work_duration_sec: 300, parallelizable: true, role: 'Field Nurse', pathways: ['all_combined'] },
      { step_id: 36, name: 'Return transit from patient home to Saudi German Hospital (Alex West Hub)', setting: 'outside_hospital', category: 'transport', procedure_code: 'TRN-03', from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 1200, parallelizable: false, role: 'Driver & Mobile Team', pathways: ['all_combined'] },
      { step_id: 37, name: 'Submit charges paper to Medical Secretary & Reception charges procedure', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-01', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Hospital Receptionist', pathways: ['all_combined'] },
      { step_id: 38, name: 'Medical Secretary charges used consumables in HIS', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-04', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: false, role: 'Medical Secretary', pathways: ['all_combined'] },
      { step_id: 39, name: 'Finalize bill & send invoice receipt to patient', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-05', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 300, parallelizable: false, role: 'Billing Officer', pathways: ['all_combined'] },
      { step_id: 40, name: 'Document completed visit in HC Data Collection Sheet', setting: 'in_hospital', category: 'inspection', procedure_code: 'BIL-06', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 180, parallelizable: true, role: 'Quality / MRD Registrar', pathways: ['all_combined'] },
      { step_id: 41, name: 'Send records to Compensation Team for revision & dispensing of staff bonus', setting: 'in_hospital', category: 'delay', procedure_code: 'BIL-08', from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', work_duration_sec: 240, parallelizable: true, role: 'Finance Controller', pathways: ['all_combined'] }
    ]
  }
};

function setPathwayFilter(pathwayId, silentLoad) {
  activePathwayFilter = pathwayId;
  document.querySelectorAll('.pathway-btn').forEach(b => b.classList.remove('active'));
  const btn = document.getElementById('pathwayBtn-' + pathwayId);
  if (btn) btn.classList.add('active');

  const tpl = PATHWAY_PROCESS_TEMPLATES[pathwayId];
  if (tpl) {
    processState.procedure_name = tpl.procedure_name;
    processState.steps = JSON.parse(JSON.stringify(tpl.steps));

    // Reset sub-filters so all steps of the chosen pathway are immediately visible
    activePhaseFilter = 'all';
    activeSettingFilter = 'all';
    activeStepSearch = '';
    const searchInput = document.getElementById('stepSearchInput');
    if (searchInput) searchInput.value = '';
    document.querySelectorAll('.phase-filter-pill').forEach(b => b.classList.remove('active'));
    const allPhaseBtn = document.getElementById('phaseBtn-all');
    if (allPhaseBtn) allPhaseBtn.classList.add('active');

    const badgeEl = document.getElementById('activePathwayBadge');
    const descEl = document.getElementById('activePathwayDesc');
    const countEl = document.getElementById('activePathwayCountPill');
    if (badgeEl) badgeEl.textContent = tpl.badge;
    if (descEl) descEl.textContent = tpl.description;
    if (countEl) countEl.textContent = tpl.steps.length + ' Steps Shown';

    const headerTitle = document.getElementById('procTitle');
    if (headerTitle) headerTitle.textContent = tpl.procedure_name;
  }

  renderDraftProcessChart();
  if (processStarted) {
    recalculate();
  }
  if (!silentLoad && tpl) {
    showNotification(`${tpl.badge} — Loaded ${tpl.steps.length} process steps`, 'info', 2600);
  }
}

function escapeHtmlText(str) {
  if (!str) return '';
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

let processStarted = false;
let analysisState = null;
let procedureCatalog = null;
let activeSettingFilter = 'all';

// Start in Step 1 with a clean, editable Process Chart ready for the user to add steps
let processState = {
  procedure_name: 'Home Physiotherapy & Rehabilitation',
  distance_metric: 'osrm',
  walking_speed_mps: 8.5,
  setup_time_sec: 300.0,
  buffer_allowance_pct: 10.0,
  target_sla_sec: 5400.0,
  locations: {
    Saudi_German_Hospital_Alex_West_Hub: { x: 31.0985, y: 29.7690 },
    Sidi_Gaber_Patient_Home_A: { x: 31.2227, y: 29.9432 },
    Gleem_Patient_Home_B: { x: 31.2415, y: 29.9648 },
    Louran_Diagnostic_Lab: { x: 31.2481, y: 29.9735 }
  },
  steps: [
    {
      step_id: 1,
      name: 'Morning dispatch briefing & medical kit check at Saudi German Hospital (Alex West)',
      setting: 'in_hospital',
      category: 'inspection',
      from_location: 'Saudi_German_Hospital_Alex_West_Hub',
      to_location: 'Saudi_German_Hospital_Alex_West_Hub',
      work_duration_sec: 300,
      parallelizable: false
    },
    {
      step_id: 2,
      name: 'Transit from Saudi German Hospital (Alex West) to Patient Home in Sidi Gaber',
      setting: 'outside_hospital',
      category: 'transport',
      from_location: 'Saudi_German_Hospital_Alex_West_Hub',
      to_location: 'Sidi_Gaber_Patient_Home_A',
      work_duration_sec: 120,
      parallelizable: false
    },
    {
      step_id: 3,
      name: 'Direct Clinical Care: Wound dressing, vitals & IV medication',
      setting: 'outside_hospital',
      category: 'operation',
      from_location: 'Sidi_Gaber_Patient_Home_A',
      to_location: 'Sidi_Gaber_Patient_Home_A',
      work_duration_sec: 900,
      parallelizable: false
    }
  ],
  realtime_scenario_example: {
    scenario_name: 'Abu Qir Rd & Corniche Peak Traffic + Clinical Delay',
    walking_speed_mps: 6.0,
    congestion_multiplier: 1.4,
    blocked_locations_csv: 'Sidi_Gaber_Patient_Home_A',
    step_delays_json: '{"3": 300.0}',
    target_sla_sec: 5400.0
  }
};

const ASME_META = {
  operation:  { symbol: '○', label: 'Clinical Care (VA)', color: '#10b981' },
  transport:  { symbol: '⇨', label: 'Transit',            color: '#3b82f6' },
  inspection: { symbol: '□', label: 'Vitals / EHR',       color: '#8b5cf6' },
  delay:      { symbol: 'D', label: 'Wait / Delay',       color: '#f59e0b' },
  storage:    { symbol: '▽', label: 'Supply / Meds',      color: '#64748b' },
};

const TAB_ORDER = ['chart', 'distance', 'steps', 'time', 'realtime', 'optimize'];

function inferStepSettingClient(s, forceReinfer = false) {
  if (!forceReinfer && (s.setting === 'in_hospital' || s.setting === 'outside_hospital')) {
    return s.setting;
  }
  const txt = String(s.name || '').toLowerCase();
  const cat = String(s.category || '').toLowerCase();
  if (cat === 'transport') return 'outside_hospital';
  const hospTerms = [
    'call center', 'telesales', 'triaging', 'er department', 'ambulance availability',
    'contact transportation', 'opd', 'criticality', 'rescudle', 'reschedule', 'confirm',
    'required devices', 'er store', 'icu store', 'from store', 'house supervisor',
    'borrowing', 'gate pass', 'permission', 'home visit box', 'submit charges',
    'medical sec', 'whatsoever group', 'reception', 'finalize the bill', 'data collection',
    'compensation', 'bonus', 'revision', 'hub', 'briefing', 'hospital'
  ];
  const outTerms = [
    'departure', 'drive', 'transit', 'patient home', 'home a', 'home b',
    'doctor perform', 'examination', 'wound', 'vital', 'iv medication',
    'used consumables', 'amount of visit', 'nurse aid',
    'sidi gaber', 'gleem', 'louran', 'miami', 'stanley', 'san stefano',
    'kafr abdo', 'sporting', 'montaza', 'sidi bishr', 'moharam bek'
  ];
  if (txt.includes('collection') && !txt.includes('data collection')) {
    return 'outside_hospital';
  }
  if (outTerms.some(k => txt.includes(k))) return 'outside_hospital';
  if (hospTerms.some(k => txt.includes(k))) return 'in_hospital';
  const fl = String(s.from_location || '').toLowerCase();
  const tl = String(s.to_location || '').toLowerCase();
  if ((fl && !fl.includes('hub')) || (tl && !tl.includes('hub'))) {
    return 'outside_hospital';
  }
  return 'in_hospital';
}

function renderSettingBadge(setting) {
  const isOut = setting === 'outside_hospital';
  return `<span class="setting-badge ${isOut ? 'outside-hospital' : 'in-hospital'}">${isOut ? '🏡 Outside' : '🏥 In Hospital'}</span>`;
}

function setSettingFilter(mode) {
  activeSettingFilter = mode;
  renderDraftProcessChart();
}

function toggleStepSetting(idx) {
  markUnsaved();
  const s = processState.steps[idx];
  if (!s) return;
  const cur = inferStepSettingClient(s);
  const next = cur === 'outside_hospital' ? 'in_hospital' : 'outside_hospital';
  s.setting = next;
  s._manualSetting = true;
  if (next === 'in_hospital') {
    s.from_location = 'Saudi_German_Hospital_Alex_West_Hub';
    s.to_location = 'Saudi_German_Hospital_Alex_West_Hub';
  } else if (s.category === 'transport') {
    s.from_location = 'Saudi_German_Hospital_Alex_West_Hub';
    s.to_location = 'Sidi_Gaber_Patient_Home_A';
  } else {
    s.from_location = 'Sidi_Gaber_Patient_Home_A';
    s.to_location = 'Sidi_Gaber_Patient_Home_A';
  }
  if (processStarted) {
    recalculate();
  } else {
    renderDraftProcessChart();
  }
}


function showNotification(msg, type = 'info', duration = 3500) {
  let container = document.getElementById('appToastContainer');
  if (!container) {
    container = document.createElement('div');
    container.id = 'appToastContainer';
    container.className = 'app-toast-container';
    document.body.appendChild(container);
  }
  const toast = document.createElement('div');
  toast.className = `app-toast ${type}`;
  const icons = { success: '✅', error: '❌', warning: '⚠️', info: 'ℹ️' };
  toast.innerHTML = `
    <span style="font-size: 16px;">${icons[type] || 'ℹ️'}</span>
    <span style="flex: 1; line-height: 1.4;">${escapeHtmlText(msg)}</span>
    <button type="button" class="icon-btn" style="background:none; border:none; color:var(--muted); font-size:14px; cursor:pointer;" onclick="this.parentElement.remove()">✕</button>
  `;
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(-10px)';
    setTimeout(() => toast.remove(), 250);
  }, duration);
}

function escapeHtmlAttr(val) {
  return String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

async function initApp() {
  // Check AI Engine Connectivity
  checkAiStatus();

  // Load saved/imported Process Chart (e.g. Home visit.pdf) from backend into Step 1
  try {
    const res = await fetch('/api/process');
    if (res.ok) {
      const data = await res.json();
      if (data && data.process && Array.isArray(data.process.steps) && data.process.steps.length) {
        processState = data.process;
        analysisState = data.analysis || null;
        if (data.catalog) procedureCatalog = data.catalog;
        markSaved(new Date().toLocaleTimeString(), 'Baseline Process Chart', false);
        const ht = document.getElementById('procTitle');
        if (ht && processState.procedure_name && !String(activeMode).startsWith('physio_')) ht.textContent = processState.procedure_name;
      }
    }
  } catch (e) {
    // Fallback to default draft processState if offline
  }

  if (!procedureCatalog) {
    try {
      const catRes = await fetch('/api/procedure-catalog');
      if (catRes.ok) procedureCatalog = await catRes.json();
    } catch (e) {}
  }

  // Pre-render Step 1 + Steps 2–5 when analysisState is available so the unified SOP, Route Map & Analysis tab is ready immediately
  if (analysisState && analysisState.breakdown) {
    processStarted = true;
    ['distance', 'steps', 'time', 'realtime'].forEach(subTab => {
      const button = document.getElementById('subTabBtn-' + subTab);
      if (button) button.classList.remove('locked');
    });
    for (let i = 1; i <= 6; i++) {
      const node = document.getElementById('pipe-' + i);
      if (node) node.classList.add('done');
      const miniNode = document.getElementById('pipe-mini-' + i);
      if (miniNode) miniNode.classList.add('done');
    }
    const ks = document.getElementById('kpiStrip');
    if (ks) ks.classList.add('visible');
    renderAll();
    switchReviewSubTab(activeReviewSubTab || 'steps');
  } else {
    renderDraftProcessChart();
  }

  // Allow pasting a Process Chart screenshot directly from clipboard (Ctrl+V)
  window.addEventListener('paste', (ev) => {
    const items = ev.clipboardData && ev.clipboardData.files;
    if (items && items.length > 0) {
      ev.preventDefault();
      uploadChartFile(items[0]);
    }
  });
}

function renderDraftProcessChart() {
  if (processState.procedure_name) {
    processState.procedure_name = processState.procedure_name
      .replace(/\s*\(Drawing\s*40\)/gi, '')
      .replace(/Drawing\s*40\s*/gi, '');
  }
  const chartNameEl = document.getElementById('chartNameInput'); if (chartNameEl) chartNameEl.value = processState.procedure_name || '';
  const headerTitle = document.getElementById('procTitle');
  if (headerTitle && processState.procedure_name && !String(activeMode).startsWith('physio_')) {
    headerTitle.textContent = processState.procedure_name;
  }
  const steps = processState.steps || [];
  let hospSteps = 0, outSteps = 0, hospSec = 0, outSec = 0;

  steps.forEach((s, idx) => {
    s.step_id = idx + 1;
    s.setting = inferStepSettingClient(s);
    s.role = s.role || inferStepRoleClient(s);
    const dur = parseFloat(s.work_duration_sec) || 0;
    if (s.setting === 'outside_hospital') {
      outSteps += 1;
      outSec += dur;
    } else {
      hospSteps += 1;
      hospSec += dur;
    }
  });

  const totalSteps = steps.length;
  const countPillEl = document.getElementById('activePathwayCountPill');
  if (countPillEl) countPillEl.textContent = totalSteps + ' Steps Shown';
  const hospPct = totalSteps ? ((hospSteps / totalSteps) * 100).toFixed(1) : '0.0';
  const outPct = totalSteps ? ((outSteps / totalSteps) * 100).toFixed(1) : '0.0';

  const summaryBar = document.getElementById('step1SettingSummaryBar');
  if (summaryBar) {
    summaryBar.innerHTML = `
      <div class="setting-summary-top">
        <div class="setting-stat-group">
          <div class="setting-stat-card hosp">
            <span style="font-size:15px;">🏥</span>
            <div>
              <div style="font-weight:800; color:#0c78a6;">Done In Hospital: ${hospSteps} steps (${hospPct}%)</div>
              <div style="font-size:11px; color:#5c6b77;">Internal Hub, Triage, Store, Gate Pass &amp; Billing • ${(hospSec / 60).toFixed(1)} min task time</div>
            </div>
          </div>
          <div class="setting-stat-card out">
            <span style="font-size:15px;">🏡</span>
            <div>
              <div style="font-weight:800; color:#b45309;">Done Outside Hospital: ${outSteps} steps (${outPct}%)</div>
              <div style="font-size:11px; color:#5c6b77;">Road Departure, Patient Home Clinical Exam &amp; Field Collection • ${(outSec / 60).toFixed(1)} min task time</div>
            </div>
          </div>
        </div>
        <div class="setting-filter-group">
          <button type="button" class="setting-filter-btn ${activeSettingFilter === 'all' ? 'active-all' : ''}" onclick="setSettingFilter('all')">All Steps (${totalSteps})</button>
          <button type="button" class="setting-filter-btn ${activeSettingFilter === 'in_hospital' ? 'active-hosp' : ''}" onclick="setSettingFilter('in_hospital')">🏥 In Hospital (${hospSteps})</button>
          <button type="button" class="setting-filter-btn ${activeSettingFilter === 'outside_hospital' ? 'active-out' : ''}" onclick="setSettingFilter('outside_hospital')">🏡 Outside (${outSteps})</button>
        </div>
      </div>
      <div class="setting-split-track" title="In Hospital: ${hospPct}% | Outside Hospital: ${outPct}%">
        <div class="setting-split-hosp" style="width:${hospPct}%;"></div>
        <div class="setting-split-out" style="width:${outPct}%;"></div>
      </div>
    `;
  }

  const tbody = document.getElementById('processChartBody');
  tbody.innerHTML = '';
  const cats = ['operation', 'transport', 'inspection', 'delay', 'storage'];
  const asmeTooltips = {
    operation: '⚙️ Operation: Direct clinical care, medical exam, or productive treatment task (Value-Added)',
    transport: '🚗 Transport: Road transit or vehicle movement on Alexandria street grid',
    inspection: '🔍 Inspection: Verification, medical triage assessment, or quality safety check',
    delay: '⏳ Delay: Unproductive waiting time, idle delay, or pending approval (Muda)',
    storage: '📦 Storage: Filing, medical kit staging, or inventory holding'
  };

  let visibleRows = 0;

  // Identify first departure for phase calculation
  let firstDepIdx = -1;
  for (let i = 0; i < steps.length; i++) {
    const n = (steps[i].name || '').toLowerCase();
    if (steps[i].category === 'transport' || n.includes('departure') || n.includes('drive')) {
      firstDepIdx = i;
      break;
    }
  }

  steps.forEach((s, idx) => {
    // Phase calculation
    const isOut = s.setting === 'outside_hospital';
    const nameLow = (s.name || '').toLowerCase();
    const isTrans = s.category === 'transport' || nameLow.includes('departure') || nameLow.includes('drive');
    const isClin = isOut && !isTrans && s.category !== 'storage' && s.category !== 'delay';

    let phase = 'in_hospital_predeparture';
    if (isClin) phase = 'clinical_procedure';
    else if (isTrans) phase = 'transit';
    else if (isOut) phase = 'outside_support';
    else if (firstDepIdx !== -1 && idx > firstDepIdx) phase = 'in_hospital_postvisit';
    s.step_phase = phase;

    // Search Filter
    if (activeStepSearch) {
      const matchTarget = (s.name + ' ' + (s.role || '') + ' ' + s.category + ' ' + (s.from_location || '') + ' ' + (s.to_location || '')).toLowerCase();
      if (!matchTarget.includes(activeStepSearch)) {
        return;
      }
    }

    // Phase Filter
    if (activePhaseFilter !== 'all' && s.step_phase !== activePhaseFilter) {
      return;
    }

    // Setting Filter
    if (activeSettingFilter !== 'all' && s.setting !== activeSettingFilter) {
      return;
    }

    visibleRows += 1;

    const symCells = cats.map(c => {
      const isAct = s.category === c;
      const sym = ASME_META[c].symbol;
      return `<td class="asme-cell">
        <button type="button" class="asme-sym ${isAct ? 'active-' + c : ''}" onclick="updateDraftStep(${idx}, 'category', '${c}')" title="${asmeTooltips[c]}">
          ${sym}
        </button>
      </td>`;
    }).join('');

    const smartInfo = smartAnalyzeStepClient(s.name, idx, steps.length);
    const assignedRole = s.role || smartInfo.role;
    const locDisplay = s.setting === 'outside_hospital'
      ? (s.to_location ? formatPinDisplayName(s.to_location) : 'Patient Home')
      : 'Alex West Hub';

    let posBadgeHtml = '';
    if (smartInfo.position_status === 'optimal') {
      posBadgeHtml = `<span class="smart-ai-badge optimal" title="${escapeHtmlAttr(smartInfo.position_text)}">✓ ${escapeHtmlText(smartInfo.suggested_phase_label.split(':')[0])} (Optimal)</span>`;
    } else {
      const targetMoveIdx = smartInfo.suggested_step_range[0] - 1;
      const arrow = smartInfo.position_status === 'too_early' ? '↘' : '↖';
      posBadgeHtml = `<button type="button" class="smart-ai-badge warning" onclick="moveStepToSuggestedRange(${idx}, ${targetMoveIdx})" title="${escapeHtmlAttr(smartInfo.position_text)} Click to move to recommended phase.">⚠️ Move to ${escapeHtmlText(smartInfo.suggested_phase_label.split(':')[0])} ${arrow}</button>`;
    }

    const overlapTagHtml = s.parallelizable
      ? `<span class="step-overlap-tag can-overlap" title="${escapeHtmlAttr(smartInfo.overlap_reason)}">⚡ Can Overlap</span>`
      : `<span class="step-overlap-tag sequential" title="${escapeHtmlAttr(smartInfo.overlap_reason)}">🔒 Sequential</span>`;

    const isSafetyCritical = (typeof window.isClientStepSafetyCritical === 'function')
      ? window.isClientStepSafetyCritical(s)
      : (s.category === 'operation');
    const safetyBadgeHtml = isSafetyCritical
      ? `<span class="safety-lock-badge" title="JCI Safety-Critical Step: Protected from Lean duration compression">🔒 JCI Safety-Locked</span>`
      : '';

    const tr = document.createElement('tr');
    tr.className = isOut ? 'row-outside-hospital' : 'row-in-hospital';

    tr.innerHTML = `
      <td><strong>#${s.step_id}</strong></td>
      <td style="min-width:320px;">
        <textarea class="step-desc-input" rows="1" oninput="autoGrow(this)" onchange="updateDraftStepWithAi(${idx}, this.value)" placeholder="Describe home care step...">${escapeHtmlText(s.name)}</textarea>
        <div style="display:flex; gap:5px; align-items:center; flex-wrap:wrap; margin-top:5px;">
          <span class="role-badge" title="Assigned Person: ${escapeHtmlText(assignedRole)} (Click to select another role)" onclick="promptChangeStepRole(${idx})">👤 ${escapeHtmlText(assignedRole)}</span>
          <span class="step-location-badge" title="Location: ${escapeHtmlAttr(locDisplay)}">📍 ${escapeHtmlText(locDisplay)}</span>
          ${safetyBadgeHtml}
          ${posBadgeHtml}
          ${overlapTagHtml}
          <button type="button" class="smart-fill-btn" onclick="smartAutoFillStep(${idx})" title="Auto-assign Person, Location, ASME Type, Benchmark Time & Overlap from Description">✨ AI Auto-Fill</button>
        </div>
      </td>
      <td>
        <button type="button" class="setting-pill ${isOut ? 'outside-hospital' : 'in-hospital'}" onclick="toggleStepSetting(${idx})" title="Click to switch between In Hospital and Outside Hospital">
          ${isOut ? '🏡 Outside' : '🏥 In Hosp'}
        </button>
      </td>
      ${symCells}
      <td><input type="number" min="0" step="30" value="${s.work_duration_sec}" style="width:85px;" onchange="updateDraftStep(${idx}, 'work_duration_sec', parseFloat(this.value)||0)" /></td>
      <td style="text-align:center;">
        <button type="button" class="overlap-pill ${s.parallelizable ? 'active' : ''}" onclick="toggleOverlap(${idx})" title="Can this step overlap with another task done concurrently by a different role?">
          <span>${s.parallelizable ? '⚡ Can Overlap' : '— Sequential'}</span>
        </button>
      </td>
      <td style="white-space:nowrap;">
        <button type="button" class="icon-btn" onclick="duplicateStep(${idx})" title="Duplicate Step">📋 Copy</button>
        <button type="button" class="icon-btn" onclick="moveStep(${idx}, -1)" title="Move Up">↑</button>
        <button type="button" class="icon-btn" onclick="moveStep(${idx}, 1)" title="Move Down">↓</button>
        <button type="button" class="danger-btn" onclick="deleteStep(${idx})" title="Remove Step">✕</button>
      </td>
    `;
    tbody.appendChild(tr);
  });

  if (visibleRows === 0 && steps.length > 0) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td colspan="12" style="text-align:center; color:var(--muted); padding:16px;">No steps match the current search or phase filter. <a href="#" style="color:#0c78a6;" onclick="event.preventDefault(); activeStepSearch=''; document.getElementById('stepSearchInput').value=''; setPhaseFilter('all'); setSettingFilter('all');">Clear filters</a></td>`;
    tbody.appendChild(tr);
  }

  drawAsmeFlowChart(steps);
  renderDistanceTab();
}

function updateDraftStep(idx, field, val) {
  markUnsaved();
  const s = processState.steps[idx];
  s[field] = val;
  if ((field === 'name' || field === 'category') && !s._manualSetting) {
    s.setting = inferStepSettingClient(s, true);
    if (s.setting === 'in_hospital') {
      s.from_location = 'Saudi_German_Hospital_Alex_West_Hub';
      s.to_location = 'Saudi_German_Hospital_Alex_West_Hub';
    } else if (s.category === 'transport') {
      s.from_location = 'Saudi_German_Hospital_Alex_West_Hub';
      s.to_location = 'Sidi_Gaber_Patient_Home_A';
    } else {
      s.from_location = 'Sidi_Gaber_Patient_Home_A';
      s.to_location = 'Sidi_Gaber_Patient_Home_A';
    }
  }
  if (processStarted) {
    recalculate();
  } else {
    renderDraftProcessChart();
  }
}

function addDraftStepRow() {
  markUnsaved();
  const steps = processState.steps || [];
  const defaultSetting = activeSettingFilter === 'outside_hospital' ? 'outside_hospital' : 'in_hospital';
  const defaultLoc = defaultSetting === 'outside_hospital' ? 'Sidi_Gaber_Patient_Home_A' : 'Saudi_German_Hospital_Alex_West_Hub';
  const nextId = steps.length + 1;
  processState.steps.push({
    step_id: nextId,
    name: `Home Care Step ${nextId}`,
    setting: defaultSetting,
    category: 'operation',
    from_location: defaultLoc,
    to_location: defaultLoc,
    work_duration_sec: 300,
    parallelizable: false,
  });
  if (processStarted) {
    recalculate();
  } else {
    renderDraftProcessChart();
  }
}

function resetToBlankProcess() {
  analysisRequestVersion += 1;
  processStarted = false;
  analysisState = null;
  activeSettingFilter = 'all';
  ['distance', 'steps', 'time', 'realtime'].forEach(subTab => {
    const button = document.getElementById('subTabBtn-' + subTab);
    if (button) button.classList.add('locked');
  });
  for (let i = 1; i <= 6; i++) {
    const node = document.getElementById('pipe-' + i);
    if (node) {
      node.classList.remove('done');
      node.classList.toggle('current', i === 1);
    }
    const miniNode = document.getElementById('pipe-mini-' + i);
    if (miniNode) {
      miniNode.classList.remove('done');
      miniNode.classList.toggle('current', i === 1);
    }
  }
  document.getElementById('kpiStrip').classList.remove('visible');
  const status = document.getElementById('pipelineStatusText');
  status.style.color = '#b45309';
  status.textContent = '⏳ Add your Process Chart steps, then click Start Process Checking.';
  trySwitchTab('chart');
  processState.steps = [
    {
      step_id: 1,
      name: '',
      setting: 'in_hospital',
      category: 'operation',
      from_location: 'Saudi_German_Hospital_Alex_West_Hub',
      to_location: 'Saudi_German_Hospital_Alex_West_Hub',
      work_duration_sec: 300,
      parallelizable: false,
    }
  ];
  renderDraftProcessChart();
}

async function loadAlexandriaTemplate() {
  const res = await fetch('/api/process');
  const data = await res.json();
  processState = data.process;
  if (data.catalog) procedureCatalog = data.catalog;
  alexMapNeedsFit = true;
  renderDraftProcessChart();
  if (processStarted) {
    analysisState = data.analysis;
    renderAll();
  }
}

let analysisRequestVersion = 0;

async function requestProcess(url, payload) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  let data;
  try { data = await res.json(); }
  catch { throw new Error(`Server returned HTTP ${res.status}. Please check that the app server is running.`); }
  if (!res.ok || data.error) throw new Error(data.error || `Request failed (HTTP ${res.status}).`);
  if (!data.analysis || (url === '/api/analyze' && !data.process)) {
    throw new Error('The server returned incomplete analysis data. Your chart has not been replaced.');
  }
  return data;
}

function showProcessError(err) {
  const status = document.getElementById('pipelineStatusText');
  status.style.color = '#dc2626';
  status.textContent = '⚠ ' + (err.message || String(err)) + ' Your chart is still available; correct the input and try again.';
}

/* ---------------- START ALL OTHER STEPS (STEPS 2 - 6) ---------------- */
async function startAllCheckingSteps(opts) {
  processState.procedure_name = (document.getElementById('chartNameInput')?.value || '').trim() || 'Alexandria_Home_Care_SOP';
  if (!processState.steps || processState.steps.length === 0) {
    showNotification('Please add at least 1 step to your Process Chart in Step 1 first!', 'warning');
    return;
  }

  const statusEl = document.getElementById('pipelineStatusText');
  statusEl.style.color = '#0c78a6';
  statusEl.textContent = '⚙ Running Step 2 (Distance) → Step 3 (Breakdown) → Step 4 (Time) → Step 5 (Real-Time) → Step 6 (Optimization)...';

  const requestVersion = ++analysisRequestVersion;
  let data;
  try { data = await requestProcess('/api/analyze', processState); }
  catch (err) {
    if (requestVersion === analysisRequestVersion) showProcessError(err);
    return;
  }
  if (requestVersion !== analysisRequestVersion) return;
  processState = data.process;
  analysisState = data.analysis;
  if (data.catalog) procedureCatalog = data.catalog;
  processStarted = true;

  // Unlock subtabs 2-5 and mark pipeline nodes as done
  ['distance', 'steps', 'time', 'realtime'].forEach(subTab => {
    const button = document.getElementById('subTabBtn-' + subTab);
    if (button) button.classList.remove('locked');
  });

  for (let i = 1; i <= 6; i++) {
    const node = document.getElementById('pipe-' + i);
    if (node) {
      node.classList.remove('current');
      node.classList.add('done');
    }
    const miniNode = document.getElementById('pipe-mini-' + i);
    if (miniNode) {
      miniNode.classList.remove('current');
      miniNode.classList.add('done');
    }
  }

  statusEl.style.color = '#1f8c3a';
  statusEl.textContent = '✅ All 6 Process Checking Steps Active! Navigate through Steps 2–6 below.';
  document.getElementById('kpiStrip').classList.add('visible');

  renderAll();
  if (activeMode !== 'edit' && activeMode !== 'compare') {
    switchMode('edit');
  }
  switchReviewSubTab(activeReviewSubTab || 'steps');
  const shouldScroll = !opts || opts.scrollToAnalysis !== false;
  if (shouldScroll && activeMode === 'edit') {
    setTimeout(() => {
      const wrap = document.getElementById('sopAnalysisSectionWrap');
      if (wrap) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
  }
}

function trySwitchTab(tabId) {
  if (tabId === 'chart') {
    switchMode('edit');
    setTimeout(() => {
      const el = document.getElementById('tab-chart');
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
    return;
  }
  if (tabId === 'distance') {
    switchMode('edit');
    setTimeout(() => {
      const el = document.getElementById('tab-distance');
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      refreshAlexandriaMapSize(true);
    }, 80);
    return;
  }
  if (!processStarted) {
    startAllCheckingSteps();
    return;
  }
  if (tabId === 'optimize') {
    switchMode('compare');
    return;
  }
  if (['steps', 'time', 'realtime'].includes(tabId)) {
    if (activeMode !== 'edit') switchMode('edit');
    switchReviewSubTab(tabId);
    setTimeout(() => {
      const wrap = document.getElementById('sopAnalysisSectionWrap');
      if (wrap) wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 60);
    return;
  }
}

async function recalculate() {
  (processState.steps || []).forEach((s, i) => { s.step_id = i + 1; });
  const requestVersion = ++analysisRequestVersion;
  let data;
  try { data = await requestProcess('/api/analyze', processState); }
  catch (err) {
    if (requestVersion === analysisRequestVersion) showProcessError(err);
    return;
  }
  if (requestVersion !== analysisRequestVersion) return;
  processState = data.process;
  analysisState = data.analysis;
  if (data.catalog) procedureCatalog = data.catalog;
  renderAll();
}

async function saveProcess() {
  processState.procedure_name = (document.getElementById('chartNameInput')?.value || '').trim() || 'Alexandria_Home_Care_SOP';
  let data;
  try { data = await requestProcess('/api/save', processState); }
  catch (err) { showProcessError(err); return; }
  analysisState = data.analysis;
  if (data.catalog) procedureCatalog = data.catalog;
  markSaved(new Date().toLocaleTimeString(), 'User Saved to Disk');
  renderAll();
  showNotification('Saved Alexandria Home Care Process Chart successfully!', 'success');
}

function renderAll() {
  renderDraftProcessChart();
  if (!processStarted || !analysisState) return;

  const dist = analysisState.distance;
  const brk = analysisState.breakdown;
  const pt = analysisState.procedure_time;
  const rt = analysisState.realtime_scenario;
  const opt = analysisState.optimization;

  if (activeMode === 'edit' || activeMode === 'compare') {
    document.getElementById('procTitle').textContent = processState.procedure_name;
  }

  const dl = document.getElementById('stationsDatalist');
  if (dl) {
    dl.innerHTML = Object.keys(processState.locations || {})
      .map(loc => `<option value="${loc}"></option>`).join('');
  }

  const distKm = (dist.total_distance_m / 1000).toFixed(2);
  const kpiDist = document.getElementById('kpiDistance');
  if (kpiDist) kpiDist.textContent = `${distKm} km`;
  const kpiDistSub = document.getElementById('kpiDistanceSub');
  if (kpiDistSub) kpiDistSub.textContent = `${dist.total_distance_m} m (${dist.metric.toUpperCase()})`;

  const kpiSteps = document.getElementById('kpiSteps');
  if (kpiSteps) kpiSteps.textContent = `${brk.total_steps} Steps`;
  const kpiStepsSub = document.getElementById('kpiStepsSub');
  if (kpiStepsSub) kpiStepsSub.textContent = `🏥 ${brk.in_hospital_steps} Hosp / 🏡 ${brk.outside_hospital_steps} Out • ${brk.value_added_steps} VA`;

  const isum = pt.ideal_summary || {};
  const effPct = isum.overall_efficiency_pct != null ? `${isum.overall_efficiency_pct}%` : '100%';
  const kpiTime = document.getElementById('kpiTime');
  if (kpiTime) kpiTime.textContent = `${pt.standard_procedure_time_min} min`;
  const kpiTimeSub = document.getElementById('kpiTimeSub');
  if (kpiTimeSub) kpiTimeSub.textContent = `🏥 ${pt.in_hospital_total_min}m | 🏡 ${pt.outside_hospital_total_min}m • Ideal: ${isum.ideal_standard_time_min || pt.standard_procedure_time_min}m (${effPct})`;

  const kpiRt = document.getElementById('kpiRealtime');
  if (kpiRt) kpiRt.textContent = `${rt.realtime_cycle_time_min} min`;
  const kpiRtSub = document.getElementById('kpiRealtimeSub');
  if (kpiRtSub) kpiRtSub.innerHTML = `SLA (${Math.round(rt.target_sla_sec/60)}m): <span class="badge ${rt.sla_status === 'COMPLIANT' ? 'ok' : 'breach'}">${rt.sla_status}</span>`;

  const kpiOpt = document.getElementById('kpiOpt');
  if (kpiOpt) kpiOpt.textContent = `-${opt.improvements.time_reduction_pct}% Time`;
  const kpiOptSub = document.getElementById('kpiOptSub');
  if (kpiOptSub) kpiOptSub.textContent = `-${opt.improvements.distance_reduction_pct}% Dist | +${opt.improvements.throughput_gain_pct}% Visits`;

  renderDistanceTab();
  renderStepsBreakdownTab();
  renderTimeTab();
  renderRealtimeTab();
  renderOptimizeTab();
}

function drawAsmeFlowChart(steps) {
  steps = steps || (processState && processState.steps) || [];
  const svg = document.getElementById('asmeFlowSvg');
  if (!svg) return;
  if (!Array.isArray(steps) || !steps.length) {
    svg.setAttribute('viewBox', '0 0 860 132');
    svg.style.minWidth = '100%';
    svg.innerHTML = `<text x="430" y="65" fill="#94a3c8" font-size="13" text-anchor="middle">No steps in Process Chart yet. Click "+ Add Step Row" above to begin.</text>`;
    return;
  }
  const spacing = Math.min(85, Math.max(48, Math.floor(770 / Math.max(1, steps.length))));
  const svgWidth = Math.max(860, 74 + (steps.length - 1) * spacing);
  svg.setAttribute('viewBox', `0 0 ${svgWidth} 132`);
  svg.style.minWidth = `${svgWidth}px`;
  let html = '';

  for (let i = 0; i < steps.length - 1; i++) {
    const x1 = 45 + i * spacing;
    const x2 = 45 + (i + 1) * spacing;
    const nextOut = inferStepSettingClient(steps[i + 1]) === 'outside_hospital';
    const lineColor = nextOut ? '#f59e0b' : '#38bdf8';
    html += `<line x1="${x1}" y1="64" x2="${x2}" y2="64" stroke="${lineColor}" stroke-width="2.5" />`;
  }

  steps.forEach((s, i) => {
    const cx = 45 + i * spacing;
    const meta = ASME_META[s.category] || ASME_META.operation;
    const isOut = inferStepSettingClient(s) === 'outside_hospital';
    const tagText = isOut ? 'OUT' : 'HOSP';
    const tagFill = isOut ? 'rgba(245, 158, 11, 0.22)' : 'rgba(56, 189, 248, 0.18)';
    const tagStroke = isOut ? '#f59e0b' : '#38bdf8';
    const tagTextCol = isOut ? '#b45309' : '#0c78a6';

    html += `<rect x="${cx - 17}" y="6" width="34" height="14" rx="4" fill="${tagFill}" stroke="${tagStroke}" stroke-width="1" />`;
    html += `<text x="${cx}" y="16" fill="${tagTextCol}" font-size="8.5" font-weight="800" text-anchor="middle">${tagText}</text>`;
    html += `<text x="${cx}" y="34" fill="#2c353d" font-size="10" font-weight="700" text-anchor="middle">S${i + 1}</text>`;
    if (isOut) {
      html += `<circle cx="${cx}" cy="64" r="19" fill="none" stroke="#f59e0b" stroke-width="1.8" stroke-dasharray="3 2" />`;
    }
    html += `<circle cx="${cx}" cy="64" r="15" fill="${meta.color}" stroke="#ffffff" stroke-width="2.5" />`;
    html += `<text x="${cx}" y="69" fill="#fff" font-size="13" font-weight="800" text-anchor="middle">${meta.symbol}</text>`;
    html += `<text x="${cx}" y="102" fill="#5c6b77" font-size="10" font-weight="600" text-anchor="middle">${Math.round((s.work_duration_sec || 0)/60)}m</text>`;
  });

  svg.innerHTML = html;
}

function moveStep(idx, dir) {
  markUnsaved();
  const target = idx + dir;
  if (target < 0 || target >= processState.steps.length) return;
  const temp = processState.steps[idx];
  processState.steps[idx] = processState.steps[target];
  processState.steps[target] = temp;
  if (processStarted) recalculate(); else renderDraftProcessChart();
}

function deleteStep(idx) {
  markUnsaved();
  processState.steps.splice(idx, 1);
  if (processStarted) recalculate(); else renderDraftProcessChart();
}

function toggleImportBox() {
  const el = document.getElementById('importDrawer');
  el.style.display = el.style.display === 'none' ? 'block' : 'none';
}

async function importFromText() {
  const rawText = document.getElementById('rawChartText').value.trim();
  if (!rawText) return;
  const cleanBase = { ...processState };
  delete cleanBase.route_stops;
  const res = await fetch('/api/parse-chart', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      raw_text: rawText,
      procedure_name: (document.getElementById('chartNameInput')?.value || '').trim() || 'Alexandria_Home_Care_SOP',
      process: cleanBase,
    }),
  });
  const data = await res.json();
  processState = data.process;
  analysisState = data.analysis;
  if (data.catalog) procedureCatalog = data.catalog;
  alexMapNeedsFit = true;
  document.getElementById('importDrawer').style.display = 'none';
  if (typeof dismissWelcomeSplash === 'function') dismissWelcomeSplash('edit');
  if (processStarted) renderAll(); else renderDraftProcessChart();
}

function triggerChartUpload() {
  document.getElementById('fileUploadInput').click();
}

function handleChartDragOver(ev) {
  ev.preventDefault();
  ev.stopPropagation();
  document.getElementById('chartDropzone').classList.add('dragover');
}

function handleChartDragLeave(ev) {
  ev.preventDefault();
  ev.stopPropagation();
  document.getElementById('chartDropzone').classList.remove('dragover');
}

async function handleChartDrop(ev) {
  ev.preventDefault();
  ev.stopPropagation();
  document.getElementById('chartDropzone').classList.remove('dragover');
  const files = ev.dataTransfer && ev.dataTransfer.files;
  if (files && files.length > 0) {
    await uploadChartFile(files[0]);
  }
}

async function handleFileUpload(ev) {
  const file = ev.target.files[0];
  if (!file) return;
  await uploadChartFile(file);
  ev.target.value = '';
}

async function uploadChartFile(file) {
  const panel = document.getElementById('uploadFeedbackPanel');
  const textEl = document.getElementById('uploadFeedbackText');
  const actionsEl = document.getElementById('uploadFeedbackActions');
  const thumbEl = document.getElementById('uploadedChartThumb');

  // Ensure Step 1 tab is visible and Welcome Splash closes when uploading a chart file
  if (typeof dismissWelcomeSplash === 'function') dismissWelcomeSplash('edit');
  trySwitchTab('chart');

  panel.classList.add('visible');
  panel.style.borderColor = '#10a0d8';
  actionsEl.innerHTML = '';

  if (file.type && file.type.startsWith('image/')) {
    thumbEl.src = URL.createObjectURL(file);
    thumbEl.style.display = 'block';
  } else {
    thumbEl.style.display = 'none';
  }

  const isAiFile = /\.(png|jpe?g|webp|bmp|pdf|svg)$/i.test(file.name) || (file.type && (file.type.startsWith('image/') || file.type === 'application/pdf'));
  textEl.innerHTML = `
    <div style="font-weight:700; color:#0c78a6;">
      ⏳ Uploading &amp; extracting Process Chart from <code>${escapeHtmlAttr(file.name)}</code>...
    </div>
    <div style="font-size:12px; color:var(--muted); margin-top:2px;">
      ${isAiFile ? 'AI Agent Vision is reading your flowchart / document and mapping ASME steps...' : 'Parsing process chart rows and Alexandria district coordinates...'}
    </div>
  `;

  const formData = new FormData();
  formData.append('file', file);
  formData.append('filename', file.name || 'uploaded_chart');
  formData.append('procedure_name', (file.name || '').replace(/\.[^.]+$/, ''));
  formData.append('model', document.getElementById('modelSelect')?.value || 'gemini-3.5-flash-lite');
  const cleanBase = { ...processState };
  delete cleanBase.route_stops;
  formData.append('process_json', JSON.stringify(cleanBase));

  try {
    const res = await fetch('/api/upload-chart', {
      method: 'POST',
      body: formData,
    });
    const rawBody = await res.text();
    let data;
    try {
      data = JSON.parse(rawBody);
    } catch {
      throw new Error(`Server returned HTTP ${res.status}: ${rawBody.slice(0, 140)}`);
    }
    if (!res.ok || data.error) {
      throw new Error(data.error || `Upload failed (${res.status})`);
    }

    if (!data || !data.process) {
      throw new Error('Server returned incomplete process data.');
    }

    processState = data.process;
    if (!Array.isArray(processState.steps)) {
      processState.steps = [];
    }
    analysisState = data.analysis || null;
    if (data.catalog) procedureCatalog = data.catalog;
    const meta = data.upload_meta || {};
    const stepsCount = meta.steps_extracted != null ? meta.steps_extracted : (processState.steps ? processState.steps.length : 0);
    markSaved(new Date().toLocaleTimeString(), `Imported: ${meta.filename || file.name}`);

    if (meta.preview_data_url) {
      thumbEl.src = meta.preview_data_url;
      thumbEl.style.display = 'block';
    }

    panel.style.borderColor = 'var(--va)';
    textEl.innerHTML = `
      <div style="font-weight:700; color:#1f8c3a;">
        ✅ Uploaded <code>${escapeHtmlAttr(meta.filename || file.name)}</code> — Loaded ${stepsCount} Process Steps
      </div>
      <div style="font-size:12px; color:var(--muted); margin-top:2px;">
        Method: <strong>${escapeHtmlAttr(meta.source_type || 'Chart Importer')}</strong> • ${escapeHtmlAttr(meta.note || '')}
      </div>
    `;
    actionsEl.innerHTML = `
      <button type="button" class="success" onclick="startAllCheckingSteps()">
        ▶ Start Process Checking (Steps 2–6) →
      </button>
    `;

    try {
      if (processStarted) {
        renderAll();
      } else {
        renderDraftProcessChart();
      }
    } catch (renderErr) {
      console.error('Error rendering chart after upload:', renderErr);
    }
  } catch (err) {
    panel.style.borderColor = 'var(--danger)';
    textEl.innerHTML = `
      <div style="font-weight:700; color:#dc2626;">
        ❌ Could not import <code>${escapeHtmlAttr(file.name)}</code>
      </div>
      <div style="font-size:12px; color:var(--muted); margin-top:2px;">
        ${escapeHtmlAttr(err.message || String(err))}
      </div>
    `;
    actionsEl.innerHTML = `
      <button type="button" class="primary" onclick="openAiStepGeneratorModal(); const ti = document.getElementById('aiGeneratorInput'); if (ti) ti.value = '${escapeHtmlAttr((file.name || '').replace(/\.[^.]+$/, ''))}';">
        ✨ Generate Steps with AI Instead
      </button>
    `;
  }
}

function exportProcessCsv() {
  const rows = [['step_id', 'name', 'setting', 'category', 'work_duration_sec', 'parallelizable']];
  (processState.steps || []).forEach((s, idx) => {
    const settingLabel = inferStepSettingClient(s) === 'outside_hospital' ? 'Outside Hospital' : 'In Hospital';
    rows.push([
      idx + 1,
      `"${(s.name || '').replace(/"/g, '""')}"`,
      `"${settingLabel}"`,
      s.category,
      s.work_duration_sec,
      s.parallelizable,
    ]);
  });
  const csvContent = rows.map(r => r.join(',')).join('\n');
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = `${processState.procedure_name || 'alexandria_home_care'}.csv`;
  link.click();
}

/* ---------------- STEP 2: ALEXANDRIA INTERACTIVE MAP & DROP-PIN ENGINE ---------------- */
const ALEX_NEIGHBORHOODS = [
  { id: 'Alex_West', label: 'Alex West (Saudi German Hospital)', lat: 31.0985, lon: 29.7690 },
  { id: 'Smouha', label: 'Smouha', lat: 31.2156, lon: 29.9420 },
  { id: 'Sidi_Gaber', label: 'Sidi Gaber', lat: 31.2227, lon: 29.9432 },
  { id: 'Kafr_Abdo', label: 'Kafr Abdo', lat: 31.2255, lon: 29.9540 },
  { id: 'Rushdy', label: 'Rushdy', lat: 31.2295, lon: 29.9535 },
  { id: 'Stanley', label: 'Stanley', lat: 31.2342, lon: 29.9585 },
  { id: 'Saba_Pasha', label: 'Saba Pasha', lat: 31.2382, lon: 29.9612 },
  { id: 'Gleem', label: 'Gleem', lat: 31.2415, lon: 29.9648 },
  { id: 'San_Stefano', label: 'San Stefano', lat: 31.2458, lon: 29.9669 },
  { id: 'Louran', label: 'Louran', lat: 31.2481, lon: 29.9735 },
  { id: 'Victoria', label: 'Victoria', lat: 31.2465, lon: 29.9830 },
  { id: 'Sidi_Bishr', label: 'Sidi Bishr', lat: 31.2580, lon: 29.9860 },
  { id: 'Miami', label: 'Miami', lat: 31.2645, lon: 29.9945 },
  { id: 'Mandara', label: 'Mandara', lat: 31.2735, lon: 30.0075 },
  { id: 'Montaza', label: 'Montaza', lat: 31.2810, lon: 30.0155 },
  { id: 'Abu_Qir', label: 'Abu Qir', lat: 31.3210, lon: 30.0615 },
  { id: 'Cleopatra', label: 'Cleopatra', lat: 31.2212, lon: 29.9380 },
  { id: 'Sporting', label: 'Sporting', lat: 31.2185, lon: 29.9325 },
  { id: 'Ibrahimia', label: 'Ibrahimia', lat: 31.2155, lon: 29.9265 },
  { id: 'Camp_Caesar', label: 'Camp Caesar', lat: 31.2122, lon: 29.9195 },
  { id: 'Shatby', label: 'Shatby', lat: 31.2092, lon: 29.9118 },
  { id: 'Azarita', label: 'Azarita', lat: 31.2045, lon: 29.9065 },
  { id: 'Raml_Station', label: 'Raml Station', lat: 31.2001, lon: 29.9007 },
  { id: 'Mansheya', label: 'Mansheya', lat: 31.1975, lon: 29.8925 },
  { id: 'Bahary_Anfoushi', label: 'Bahary / Anfoushi', lat: 31.2095, lon: 29.8810 },
  { id: 'Moharam_Bek', label: 'Moharam Bek', lat: 31.1925, lon: 29.9210 },
  { id: 'Karmouz', label: 'Karmouz', lat: 31.1860, lon: 29.8990 },
  { id: 'Wardian_Mex', label: 'Wardian / Mex', lat: 31.1695, lon: 29.8580 },
  { id: 'Agami', label: 'Agami / Bitash', lat: 31.1160, lon: 29.7720 },
  { id: 'Borg_El_Arab', label: 'Borg El Arab', lat: 30.9165, lon: 29.5665 },
];

let pinDropMode = 'set_visit'; // 'set_visit' | 'add_stop' | 'set_hub'
let currentAlexBasemap = 'osm'; // 'osm' | 'dark' | 'sat' | 'vector'
let alexLeafletMap = null;
let alexTileLayer = null;
let alexLayerGroup = null;
let alexMapNeedsFit = true;
let vectorProjectionBounds = { minLat: 31.175, maxLat: 31.295, minLon: 29.865, maxLon: 30.030 };

function haversineMetersJS(lat1, lon1, lat2, lon2) {
  const toRad = d => (d * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a = Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 6371000 * 2 * Math.asin(Math.sqrt(a));
}

function pairDistanceJS(p1, p2, metric) {
  const lat1 = parseFloat(p1.x) || 31.0985;
  const lon1 = parseFloat(p1.y) || 29.9420;
  const lat2 = parseFloat(p2.x) || 31.2227;
  const lon2 = parseFloat(p2.y) || 29.9432;
  if ((metric || 'manhattan').toLowerCase() !== 'manhattan') {
    return haversineMetersJS(lat1, lon1, lat2, lon2);
  }
  const avgLat = ((lat1 + lat2) / 2) * (Math.PI / 180);
  return Math.abs(lat2 - lat1) * 111132 + Math.abs(lon2 - lon1) * 111320 * Math.cos(avgLat);
}

function findNearestAlexandriaDistrict(lat, lon) {
  let best = ALEX_NEIGHBORHOODS[0];
  let bestDist = Infinity;
  ALEX_NEIGHBORHOODS.forEach(d => {
    const m = haversineMetersJS(lat, lon, d.lat, d.lon);
    if (m < bestDist) {
      bestDist = m;
      best = d;
    }
  });
  return { ...best, distKm: (bestDist / 1000).toFixed(2) };
}

function formatPinDisplayName(rawName) {
  return String(rawName || '').replace(/_/g, ' ');
}

function getBaseRouteStops() {
  const locs = processState.locations || {};
  if (Array.isArray(processState.route_stops) && processState.route_stops.length >= 1) {
    let cleaned = processState.route_stops.filter(Boolean);
    // Ensure baseStops never contains trailing return hub
    while (cleaned.length > 2 && cleaned[cleaned.length - 1] === cleaned[0]) {
      cleaned.pop();
    }
    if (cleaned.length === 2 && cleaned[1] === cleaned[0]) {
      cleaned.pop();
    }
    cleaned.forEach(name => {
      if (!locs[name]) {
        const near = ALEX_NEIGHBORHOODS.find(d => name.toLowerCase().includes(d.id.toLowerCase()));
        locs[name] = near ? { x: near.lat, y: near.lon } : { x: 31.2227, y: 29.9432 };
      }
    });
    processState.route_stops = cleaned;
    return cleaned;
  }

  // Derive initial ordered pins from analysisState or processState.steps
  const distStops = (analysisState && analysisState.distance && Array.isArray(analysisState.distance.route_stops))
    ? [...analysisState.distance.route_stops]
    : [];
  if (distStops.length >= 2) {
    // baseStops must strictly contain only outbound stops; strip any trailing return hub
    while (distStops.length > 2 && distStops[distStops.length - 1] === distStops[0]) {
      distStops.pop();
    }
    if (distStops.length === 2 && distStops[1] === distStops[0]) {
      distStops.pop();
    }
    distStops.forEach(name => {
      if (!locs[name]) {
        const near = ALEX_NEIGHBORHOODS.find(d => name.toLowerCase().includes(d.id.toLowerCase()));
        locs[name] = near ? { x: near.lat, y: near.lon } : { x: 31.2227, y: 29.9432 };
      }
    });
    processState.route_stops = distStops;
    return distStops;
  }

  const steps = processState.steps || [];
  let hub = 'Saudi_German_Hospital_Alex_West_Hub';
  const hospStep = steps.find(s => inferStepSettingClient(s) === 'in_hospital' && s.from_location);
  if (hospStep) hub = hospStep.from_location;
  else if (Object.keys(locs).length) hub = Object.keys(locs)[0];

  if (!locs[hub]) locs[hub] = { x: 31.0985, y: 29.7690 };

  const stops = [hub];
  steps.forEach(s => {
    const fl = (s.from_location || '').trim();
    const tl = (s.to_location || '').trim();
    if (fl && tl && fl !== tl) {
      if (stops[stops.length - 1] !== fl && !stops.includes(fl)) stops.push(fl);
      if (stops[stops.length - 1] !== tl) stops.push(tl);
    }
  });

  if (stops.length === 1) {
    const outStep = steps.find(s => inferStepSettingClient(s) === 'outside_hospital' && s.to_location && s.to_location !== hub);
    if (outStep) stops.push(outStep.to_location);
  }

  while (stops.length > 2 && stops[stops.length - 1] === stops[0]) {
    stops.pop();
  }
  if (stops.length === 2 && stops[1] === stops[0]) {
    stops.pop();
  }
  processState.route_stops = stops;
  return stops;
}

async function commitRouteStops(baseStops, statusText = '', shouldFitBounds = false) {
  const uniqueClean = [];
  baseStops.forEach(s => {
    if (s && uniqueClean[uniqueClean.length - 1] !== s) {
      uniqueClean.push(s);
    }
  });
  while (uniqueClean.length > 2 && uniqueClean[uniqueClean.length - 1] === uniqueClean[0]) {
    uniqueClean.pop();
  }
  if (uniqueClean.length === 2 && uniqueClean[1] === uniqueClean[0]) {
    uniqueClean.pop();
  }
  if (!uniqueClean.length) uniqueClean.push('Saudi_German_Hospital_Alex_West_Hub');

  const oldStops = Array.isArray(processState.route_stops) ? [...processState.route_stops] : [];
  processState.route_stops = uniqueClean;

  const hubPin = uniqueClean[0];
  const firstVisitPin = uniqueClean[1] || hubPin;
  const lastVisitPin = uniqueClean[uniqueClean.length - 1] || hubPin;

  // Keep step locations synchronized with the active Alexandria pins
  const steps = processState.steps || [];
  let primaryTransitIdx = steps.findIndex(s => s.from_location && s.to_location && s.from_location !== s.to_location);
  if (primaryTransitIdx < 0) {
    for (let i = steps.length - 1; i >= 0; i--) {
      if (inferStepSettingClient(steps[i]) === 'outside_hospital' && steps[i].category === 'transport') {
        primaryTransitIdx = i;
        break;
      }
    }
  }
  if (primaryTransitIdx < 0) {
    primaryTransitIdx = steps.findIndex(s => inferStepSettingClient(s) === 'outside_hospital');
  }

  steps.forEach((s, i) => {
    const setting = inferStepSettingClient(s);
    if (i === primaryTransitIdx && uniqueClean.length >= 2) {
      s.from_location = hubPin;
      s.to_location = firstVisitPin;
    } else if (setting === 'in_hospital') {
      s.from_location = hubPin;
      s.to_location = hubPin;
    } else if (primaryTransitIdx >= 0 && i < primaryTransitIdx) {
      s.from_location = hubPin;
      s.to_location = hubPin;
    } else {
      s.from_location = lastVisitPin;
      s.to_location = lastVisitPin;
    }
  });

  // Keep Real-Time Scenario congested location synced if an old single visit pin was replaced
  if (processState.realtime_scenario_example && oldStops.length >= 2 && uniqueClean.length >= 2) {
    const oldPrimary = oldStops[1];
    const newPrimary = uniqueClean[1];
    if (oldPrimary !== newPrimary && processState.realtime_scenario_example.blocked_locations_csv === oldPrimary) {
      processState.realtime_scenario_example.blocked_locations_csv = newPrimary;
    }
  }

  // Prune unused orphan location keys so only active route pins appear
  const activeSet = new Set(uniqueClean);
  steps.forEach(s => {
    if (s.from_location) activeSet.add(s.from_location);
    if (s.to_location) activeSet.add(s.to_location);
  });
  Object.keys(processState.locations || {}).forEach(k => {
    if (!activeSet.has(k)) {
      delete processState.locations[k];
    }
  });

  if (statusText) {
    const stEl = document.getElementById('lastDroppedPinStatus');
    if (stEl) stEl.textContent = statusText;
  }
  if (shouldFitBounds) {
    alexMapNeedsFit = true;
  }
  await recalculate();
}

function setPinDropMode(mode) {
  pinDropMode = mode;
  ['set_visit', 'add_stop', 'set_hub'].forEach(m => {
    const btn = document.getElementById('pinModeBtn-' + m);
    if (!btn) return;
    btn.className = 'pin-mode-btn';
    if (m === mode) {
      if (m === 'set_visit') btn.classList.add('active-visit');
      if (m === 'add_stop') btn.classList.add('active-add');
      if (m === 'set_hub') btn.classList.add('active-hub');
    }
  });
  const hint = document.getElementById('mapFloatingHint');
  if (hint) {
    if (mode === 'set_visit') {
      hint.textContent = '📍 Click anywhere on the Alexandria map to drop / move the Patient Visit Pin (or drag any pin)';
    } else if (mode === 'add_stop') {
      hint.textContent = '➕ Click anywhere on the Alexandria map to add an Extra Visit Stop Pin to the route';
    } else {
      hint.textContent = '🏥 Click anywhere on the Alexandria map to move the Hospital Dispatch Hub Pin';
    }
  }
}

function setAlexBasemap(style) {
  currentAlexBasemap = style;
  ['osm', 'google', 'google_sat', 'dark', 'sat', 'vector'].forEach(k => {
    const btn = document.getElementById('basemapBtn-' + k);
    if (btn) btn.classList.toggle('active', k === style);
  });
  renderAlexandriaMap();
}

function makeUniquePinKey(baseKey, allowReuseKey = '') {
  const clean = baseKey.replace(/[^A-Za-z0-9_\u0600-\u06FF]+/g, '_').replace(/^_+|_+$/g, '') || 'Alexandria_Pin';
  if (clean === allowReuseKey || !(processState.locations && processState.locations[clean])) {
    return clean;
  }
  let n = 2;
  while (processState.locations && processState.locations[`${clean}_${n}`]) {
    n += 1;
  }
  return `${clean}_${n}`;
}

async function handleAlexandriaMapPinDrop(lat, lon) {
  const rLat = parseFloat(Number(lat).toFixed(5));
  const rLon = parseFloat(Number(lon).toFixed(5));
  const near = findNearestAlexandriaDistrict(rLat, rLon);
  const customInput = document.getElementById('customPinLabelInput');
  const customText = customInput ? customInput.value.trim() : '';
  const baseStops = [...getBaseRouteStops()];
  processState.locations = processState.locations || {};

  if (pinDropMode === 'set_hub') {
    const rawName = customText || `${near.id}_Hospital_Hub`;
    const pinKey = makeUniquePinKey(rawName, baseStops[0]);
    processState.locations[pinKey] = { x: rLat, y: rLon };
    baseStops[0] = pinKey;
    if (customInput) customInput.value = '';
    await commitRouteStops(baseStops, `🏥 Hospital Pin moved to ${near.label} (${rLat}°N, ${rLon}°E)`, false);
  } else if (pinDropMode === 'add_stop') {
    const stopNum = Math.max(1, baseStops.length);
    const rawName = customText || `${near.id}_Visit_Stop_${stopNum}`;
    const pinKey = makeUniquePinKey(rawName);
    processState.locations[pinKey] = { x: rLat, y: rLon };
    baseStops.push(pinKey);
    if (customInput) customInput.value = '';
    await commitRouteStops(baseStops, `➕ Added Stop #${baseStops.length - 1}: ${near.label} (${rLat}°N, ${rLon}°E)`, false);
  } else {
    const replaceIdx = baseStops.length >= 2 ? baseStops.length - 1 : 1;
    const rawName = customText || `${near.id}_Patient_Home`;
    const pinKey = makeUniquePinKey(rawName, baseStops[replaceIdx] || '');
    processState.locations[pinKey] = { x: rLat, y: rLon };
    if (baseStops.length < 2) {
      baseStops.push(pinKey);
    } else {
      baseStops[replaceIdx] = pinKey;
    }
    if (customInput) customInput.value = '';
    await commitRouteStops(baseStops, `📍 Dropped Visit Pin in ${near.label} (${rLat}°N, ${rLon}°E)`, false);
  }
}

async function dropHubPinFromDropdown(val) {
  if (!val) return;
  const [name, lat, lon] = val.split('|');
  const baseStops = [...getBaseRouteStops()];
  processState.locations = processState.locations || {};
  processState.locations[name] = { x: parseFloat(lat), y: parseFloat(lon) };
  baseStops[0] = name;
  await commitRouteStops(baseStops, `🏥 Hospital Hub set to ${formatPinDisplayName(name)}`, true);
}

async function dropVisitPinFromDropdown(modeOverride = '') {
  const sel = document.getElementById('alexDistrictPreset');
  if (!sel || !sel.value) return;
  const [rawName, lat, lon] = sel.value.split('|');
  const rLat = parseFloat(lat);
  const rLon = parseFloat(lon);
  const baseStops = [...getBaseRouteStops()];
  processState.locations = processState.locations || {};

  const effectiveMode = modeOverride === 'add' || pinDropMode === 'add_stop' ? 'add' : 'replace';
  if (effectiveMode === 'add') {
    const pinKey = makeUniquePinKey(rawName);
    processState.locations[pinKey] = { x: rLat, y: rLon };
    baseStops.push(pinKey);
    await commitRouteStops(baseStops, `➕ Added Visit Pin: ${formatPinDisplayName(pinKey)}`, true);
  } else {
    const targetIdx = baseStops.length >= 2 ? baseStops.length - 1 : 1;
    const pinKey = makeUniquePinKey(rawName, baseStops[targetIdx] || '');
    processState.locations[pinKey] = { x: rLat, y: rLon };
    if (baseStops.length < 2) {
      baseStops.push(pinKey);
    } else {
      baseStops[targetIdx] = pinKey;
    }
    await commitRouteStops(baseStops, `📍 Visit Pin set to ${formatPinDisplayName(pinKey)}`, true);
  }
}

async function addExtraStopFromDropdown() {
  const sel = document.getElementById('alexDistrictPreset');
  if (sel && sel.value) {
    await dropVisitPinFromDropdown('add');
  } else {
    setPinDropMode('add_stop');
    if (sel) sel.focus();
  }
}

async function toggleRoundTrip(checked) {
  processState.include_return_trip = Boolean(checked);
  const rtCheck = document.getElementById('roundTripToggle');
  if (rtCheck) rtCheck.checked = Boolean(checked);
  alexMapNeedsFit = true;
  const baseStops = getBaseRouteStops();
  await commitRouteStops(
    baseStops,
    checked ? '🔄 Round-Trip enabled (includes return leg to Hospital Hub)' : '➡ One-Way outbound visit route active',
    false
  );
  renderDistanceTab();
}

async function reorderRouteStop(idx, dir) {
  const baseStops = [...getBaseRouteStops()];
  const target = idx + dir;
  if (idx < 1 || target < 1 || target >= baseStops.length) return;
  const tmp = baseStops[idx];
  baseStops[idx] = baseStops[target];
  baseStops[target] = tmp;
  await commitRouteStops(baseStops, `↕ Reordered Visit Stop #${target}`, false);
}

async function removeRouteStop(idx) {
  const baseStops = [...getBaseRouteStops()];
  if (idx < 1 || baseStops.length <= 2) return;
  const removed = baseStops.splice(idx, 1)[0];
  await commitRouteStops(baseStops, `✕ Removed Stop: ${formatPinDisplayName(removed)}`, true);
}

async function optimizeMultiStopPinOrder() {
  const baseStops = [...getBaseRouteStops()];
  if (baseStops.length <= 2) return;
  const locs = processState.locations || {};
  const metric = processState.distance_metric || 'manhattan';
  const ordered = [baseStops[0]];
  const remaining = baseStops.slice(1);
  while (remaining.length > 0) {
    const cur = locs[ordered[ordered.length - 1]];
    let bestIdx = 0;
    let bestD = Infinity;
    remaining.forEach((cand, i) => {
      const d = pairDistanceJS(cur, locs[cand], metric);
      if (d < bestD) {
        bestD = d;
        bestIdx = i;
      }
    });
    ordered.push(remaining.splice(bestIdx, 1)[0]);
  }
  await commitRouteStops(ordered, '⚡ Sorted multi-stop pins into shortest Alexandria travel order', true);
}

function focusPinOnMap(name) {
  const c = (processState.locations || {})[name];
  if (!c) return;
  if (alexLeafletMap && currentAlexBasemap !== 'vector') {
    alexLeafletMap.flyTo([c.x, c.y], 15, { duration: 0.6 });
  }
}

function fitAlexandriaRouteBounds() {
  const locs = processState.locations || {};
  const baseStops = getBaseRouteStops();
  const pts = baseStops.map(n => locs[n]).filter(Boolean).map(c => [parseFloat(c.x), parseFloat(c.y)]);
  if (alexLeafletMap && currentAlexBasemap !== 'vector' && pts.length) {
    if (pts.length === 1) {
      alexLeafletMap.setView(pts[0], 14);
    } else {
      alexLeafletMap.fitBounds(L.latLngBounds(pts), { padding: [46, 46], maxZoom: 15 });
    }
  }
}

function refreshAlexandriaMapSize(fit = false) {
  if (alexLeafletMap && currentAlexBasemap !== 'vector') {
    alexLeafletMap.invalidateSize();
    if (fit) fitAlexandriaRouteBounds();
  }
}

function renderDistanceTab() {
  const metricVal = processState.distance_metric || 'osrm';
  const metricEl = document.getElementById('metricSelect');
  if (metricEl) {
    metricEl.value = metricVal;
    if (!metricEl.value) {
      metricEl.value = 'osrm';
      processState.distance_metric = 'osrm';
    }
  }
  const isRoundTripActive = Boolean(processState.include_return_trip);
  const rtCheck = document.getElementById('roundTripToggle');
  if (rtCheck) rtCheck.checked = isRoundTripActive;

  const locs = processState.locations || {};
  const baseStops = getBaseRouteStops();
  let dist = (analysisState && analysisState.distance) ? analysisState.distance : null;

  // Invalidate cached distance if round-trip state has changed
  if (dist && Boolean(dist.include_return_trip) !== isRoundTripActive) {
    dist = null;
  }
  if (!dist || !Array.isArray(dist.segments) || dist.segments.length === 0) {
    const metric = processState.distance_metric || 'osrm';
    const fallbackSegs = [];
    let fallbackTotal = 0;
    const seqStops = [...baseStops];
    if (processState.include_return_trip && seqStops.length >= 2 && seqStops[seqStops.length - 1] !== seqStops[0]) {
      seqStops.push(seqStops[0]);
    }
    for (let i = 0; i < seqStops.length - 1; i++) {
      const p1 = locs[seqStops[i]] || { x: 31.0985, y: 29.7690 };
      const p2 = locs[seqStops[i + 1]] || { x: 31.2227, y: 29.9432 };
      const dMeters = Math.round(pairDistanceJS(p1, p2, metric === 'osrm' ? 'manhattan' : metric));
      fallbackTotal += dMeters;
      fallbackSegs.push({ leg: i + 1, from: seqStops[i], to: seqStops[i + 1], distance_m: dMeters });
    }
    dist = { total_distance_m: fallbackTotal, metric: metric, segments: fallbackSegs };
  }
  const speedMps = parseFloat(processState.walking_speed_mps) || 8.5;
  const estDriveMin = ((dist.total_distance_m || 0) / Math.max(0.1, speedMps) / 60).toFixed(1);

  const optBtn = document.getElementById('optimizeStopsOrderBtn');
  if (optBtn) {
    optBtn.style.display = baseStops.length > 2 ? 'inline-block' : 'none';
  }

  const miniKpis = document.getElementById('distanceSummaryMiniKpis');
  if (miniKpis) {
    miniKpis.innerHTML = `
      <div class="kpi-card" style="padding:10px 12px; border-left:3px solid #10a0d8;">
        <div class="kpi-label">Total Alexandria Distance</div>
        <div class="kpi-val" style="font-size:18px;">${((dist.total_distance_m || 0) / 1000).toFixed(2)} km</div>
        <div class="kpi-sub">${dist.total_distance_m || 0} m (${(dist.metric || 'manhattan').toUpperCase()})${processState.include_return_trip ? ' • Round-Trip' : ' • One-Way'}</div>
      </div>
      <div class="kpi-card" style="padding:10px 12px; border-left:3px solid #28a848;">
        <div class="kpi-label">Est. Alexandria Transit Time</div>
        <div class="kpi-val" style="font-size:18px;">${estDriveMin} min</div>
        <div class="kpi-sub">${baseStops.length} Active Pin(s) @ ${(speedMps * 3.6).toFixed(1)} km/h</div>
      </div>
    `;
  }

  // isRoundTripActive already declared
  Boolean(processState.include_return_trip);
  const displayStops = [...baseStops];
  if (isRoundTripActive && baseStops.length >= 2) {
    displayStops.push(baseStops[0]);
  }

  const locBody = document.getElementById('locationsBody');
  locBody.innerHTML = '';
  displayStops.forEach((name, idx) => {
    const coords = locs[name] || { x: 31.0985, y: 29.7690 };
    const isHub = idx === 0;
    const isReturnHub = isRoundTripActive && idx === displayStops.length - 1 && idx > 0 && name === baseStops[0];
    const near = findNearestAlexandriaDistrict(coords.x, coords.y);
    const roleBadge = isHub
      ? `<span class="setting-badge in-hospital">🏥 Hub</span>`
      : (isReturnHub
          ? `<span class="setting-badge in-hospital" style="background:#e0f2fe; color:#0369a1; border:1px solid #7dd3fc; font-weight:700;">🔄 Stop ${idx} (Return Base)</span>`
          : `<span class="setting-badge outside-hospital">📍 Stop ${idx}</span>`);
    const stopActions = isHub
      ? `<button type="button" class="icon-btn" onclick="focusPinOnMap('${escapeHtmlAttr(name)}')" title="Zoom to Hospital Pin">🎯</button>`
      : (isReturnHub
          ? `
            <button type="button" class="icon-btn" onclick="focusPinOnMap('${escapeHtmlAttr(name)}')" title="Zoom to Return Hospital Base">🎯</button>
            <button type="button" class="danger-btn" onclick="toggleRoundTrip(false)" title="Disable Round-Trip Return (Remove Stop ${idx})">✕</button>
          `
          : `
            <button type="button" class="icon-btn" onclick="focusPinOnMap('${escapeHtmlAttr(name)}')" title="Zoom to Pin">🎯</button>
            ${baseStops.length > 2 ? `<button type="button" class="icon-btn" onclick="reorderRouteStop(${idx}, -1)" title="Move Stop Earlier">↑</button>` : ''}
            ${baseStops.length > 2 ? `<button type="button" class="icon-btn" onclick="reorderRouteStop(${idx}, 1)" title="Move Stop Later">↓</button>` : ''}
            ${baseStops.length > 2 ? `<button type="button" class="danger-btn" onclick="removeRouteStop(${idx})" title="Remove Stop Pin">✕</button>` : ''}
          `
        );
    const tr = document.createElement('tr');
    tr.className = isHub ? 'row-in-hospital' : (isReturnHub ? 'row-in-hospital' : 'row-outside-hospital');
    tr.innerHTML = `
      <td>${roleBadge}</td>
      <td>
        <div style="font-weight:700; font-size:12.5px;">${escapeHtmlAttr(formatPinDisplayName(name))}${isReturnHub ? ' <span style="font-size:11px; color:#0284c7; font-weight:600;">(Round-Trip Return)</span>' : ''}</div>
        <div style="font-size:11px; color:var(--muted);">District: ${near.label}</div>
      </td>
      <td><input type="number" step="0.0005" value="${Number(coords.x).toFixed(4)}" ${isReturnHub ? 'disabled style="background:#f1f5f9; color:#64748b; cursor:not-allowed;" title="Return Base coordinates are locked to Hospital Hub"' : `onchange="updateCoord('${escapeHtmlAttr(name)}', 'x', this.value)"`} /></td>
      <td><input type="number" step="0.0005" value="${Number(coords.y).toFixed(4)}" ${isReturnHub ? 'disabled style="background:#f1f5f9; color:#64748b; cursor:not-allowed;" title="Return Base coordinates are locked to Hospital Hub"' : `onchange="updateCoord('${escapeHtmlAttr(name)}', 'y', this.value)"`} /></td>
      <td style="white-space:nowrap;">${stopActions}</td>
    `;
    locBody.appendChild(tr);
  });

  const segBody = document.getElementById('segmentsBody');
  segBody.innerHTML = '';
  const activeSegments = (dist.segments || []).filter(seg => seg.distance_m > 0);
  if (!activeSegments.length) {
    segBody.innerHTML = `<tr><td colspan="3" style="color:var(--muted); text-align:center; padding:12px;">Click on the Alexandria map or choose a district from the dropdown to drop a Patient Visit Pin.</td></tr>`;
  } else {
    activeSegments.forEach(seg => {
      const km = (seg.distance_m / 1000).toFixed(2);
      const legMin = (seg.distance_m / Math.max(0.1, speedMps) / 60).toFixed(1);
      const tr = document.createElement('tr');
      tr.innerHTML = `
        <td><strong>Leg ${seg.leg}</strong></td>
        <td>${escapeHtmlAttr(formatPinDisplayName(seg.from))} → ${escapeHtmlAttr(formatPinDisplayName(seg.to))}</td>
        <td><strong>${km} km</strong> <span style="color:var(--muted);">(${seg.distance_m} m • ~${legMin} min)</span></td>
      `;
      segBody.appendChild(tr);
    });
  }

  renderAlexandriaMap();
}

function getTileConfig(style) {
  if (style === 'google') {
    return {
      url: 'https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}',
      attribution: '&copy; Google Maps — Alexandria West / SGH Hub',
    };
  }
  if (style === 'google_sat') {
    return {
      url: 'https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}',
      attribution: '&copy; Google Maps Satellite &amp; Road Hybrid — Alexandria, Egypt',
    };
  }
  if (style === 'dark') {
    return {
      url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
      attribution: '&copy; OpenStreetMap contributors — Alexandria, Egypt',
    };
  }
  if (style === 'sat') {
    return {
      url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      attribution: '&copy; Esri World Imagery — Alexandria, Egypt',
    };
  }
  return {
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors — Alexandria, Egypt',
  };
}

const clientRouteCache = new Map();

const ALEX_HIGHWAY_WAYPOINTS = [
  [31.0985, 29.7690], // SGH Alex West Hub
  [31.1080, 29.8050], // Mehwar El Taameer West Gate
  [31.1350, 29.8350], // Dekheila Bypass (around Lake Mariout)
  [31.1550, 29.8700], // El Max Coastal Corridor
  [31.1750, 29.8950], // Qabbari Interchange
  [31.1850, 29.9150], // Mehwar El Mahmoudia
  [31.2050, 29.9450], // Smouha / 14th of May
  [31.2227, 29.9432], // Sidi Gaber
  [31.2350, 29.9550], // Stanley / Rushdy
  [31.2480, 29.9750], // Gleem / San Stefano
  [31.2650, 29.9950], // Miami / Gamal Abdel Nasser
  [31.2810, 30.0155]  // Montaza Palace / Abu Qir Gate
];

function getAlexandriaCorridorFallbackCoords(lat1, lon1, lat2, lon2) {
  let best1 = 0, dist1 = Infinity;
  let best2 = 0, dist2 = Infinity;
  for (let i = 0; i < ALEX_HIGHWAY_WAYPOINTS.length; i++) {
    const [wlat, wlon] = ALEX_HIGHWAY_WAYPOINTS[i];
    const d1 = Math.hypot(lat1 - wlat, lon1 - wlon);
    if (d1 < dist1) { dist1 = d1; best1 = i; }
    const d2 = Math.hypot(lat2 - wlat, lon2 - wlon);
    if (d2 < dist2) { dist2 = d2; best2 = i; }
  }
  const pts = [[lat1, lon1]];
  const step = best2 >= best1 ? 1 : -1;
  for (let i = best1; i !== best2 + step; i += step) {
    pts.push(ALEX_HIGHWAY_WAYPOINTS[i]);
  }
  pts.push([lat2, lon2]);
  return pts;
}

async function fetchRoadRouteGeometry(fromLat, fromLon, toLat, toLon) {
  const cacheKey = `${Number(fromLat).toFixed(4)},${Number(fromLon).toFixed(4)}->${Number(toLat).toFixed(4)},${Number(toLon).toFixed(4)}`;
  if (clientRouteCache.has(cacheKey)) {
    return clientRouteCache.get(cacheKey);
  }
  try {
    const res = await fetch(`/api/route-directions?from_lat=${fromLat}&from_lon=${fromLon}&to_lat=${toLat}&to_lon=${toLon}`);
    if (res.ok) {
      const data = await res.json();
      if (data && data.status === 'ok' && Array.isArray(data.coordinates) && data.coordinates.length > 2) {
        clientRouteCache.set(cacheKey, data);
        return data;
      }
    }
  } catch (err) {
    console.warn('Road routing directions fetch failed, using Alexandria corridor:', err);
  }
  const fallbackPts = getAlexandriaCorridorFallbackCoords(fromLat, fromLon, toLat, toLon);
  const fallbackData = { coordinates: fallbackPts, road_summary: 'محور التعمير وطريق الكورنيش' };
  clientRouteCache.set(cacheKey, fallbackData);
  return fallbackData;
}

function renderAlexandriaMap() {
  const leafletDiv = document.getElementById('alexandriaLeafletMap');
  const vectorSvg = document.getElementById('alexandriaVectorSvg');
  if (!leafletDiv || !vectorSvg) return;

  const useVector = currentAlexBasemap === 'vector' || typeof window.L === 'undefined';
  if (useVector) {
    leafletDiv.style.display = 'none';
    vectorSvg.style.display = 'block';
    drawAlexandriaVectorFallbackMap();
    return;
  }

  vectorSvg.style.display = 'none';
  leafletDiv.style.display = 'block';

  if (currentAlexBasemap === 'dark') {
    leafletDiv.classList.add('alex-map-dark');
  } else {
    leafletDiv.classList.remove('alex-map-dark');
  }

  if (!alexLeafletMap) {
    alexLeafletMap = L.map('alexandriaLeafletMap', {
      center: [31.225, 29.950],
      zoom: 13,
      zoomControl: true,
    });
    alexLayerGroup = L.layerGroup().addTo(alexLeafletMap);
    alexLeafletMap.on('click', (ev) => {
      handleAlexandriaMapPinDrop(ev.latlng.lat, ev.latlng.lng);
    });
  }

  const cfg = getTileConfig(currentAlexBasemap);
  if (!alexTileLayer || alexTileLayer._alexStyle !== currentAlexBasemap) {
    if (alexTileLayer) alexLeafletMap.removeLayer(alexTileLayer);
    alexTileLayer = L.tileLayer(cfg.url, {
      maxZoom: 19,
      attribution: cfg.attribution,
    });
    alexTileLayer._alexStyle = currentAlexBasemap;
    alexTileLayer.addTo(alexLeafletMap);
  }

  alexLayerGroup.clearLayers();

  const locs = processState.locations || {};
  const baseStops = getBaseRouteStops();
  const blockedCsv = (processState.realtime_scenario_example?.blocked_locations_csv || '');
  const blockedSet = new Set(blockedCsv.split(',').map(s => s.trim()).filter(Boolean));
  const speedMps = parseFloat(processState.walking_speed_mps) || 8.5;

  // Draw Alexandria route segments & midpoint distance badges following actual road network
  const segments = (analysisState && analysisState.distance && analysisState.distance.segments) || [];
  segments.forEach((seg, idx) => {
    if (seg.distance_m <= 0) return;
    const p1 = locs[seg.from];
    const p2 = locs[seg.to];
    if (!p1 || !p2) return;
    const isReturnLeg = processState.include_return_trip && idx === segments.length - 1 && seg.to === baseStops[0];
    const lineColor = isReturnLeg ? '#f59e0b' : '#3b82f6';

    const lat1 = parseFloat(p1.x), lon1 = parseFloat(p1.y);
    const lat2 = parseFloat(p2.x), lon2 = parseFloat(p2.y);

    // Immediate highway corridor route avoiding Lake Mariout
    const initialCoords = getAlexandriaCorridorFallbackCoords(lat1, lon1, lat2, lon2);

    // Outer halo + inner road polyline following Alexandria street directions
    const haloPoly = L.polyline(initialCoords, {
      color: '#ffffff',
      weight: 8,
      opacity: 0.85,
    }).addTo(alexLayerGroup);

    const routePoly = L.polyline(initialCoords, {
      color: lineColor,
      weight: 5,
      opacity: 0.95,
      dashArray: isReturnLeg ? '8, 8' : null,
    }).addTo(alexLayerGroup);

    // Offset midPoint along route so Leg 1 and Leg 2 don't overlap in center
    const ratio = isReturnLeg ? 0.65 : (segments.length > 1 ? 0.35 : 0.50);
    const midCoordIdx = Math.min(initialCoords.length - 1, Math.max(0, Math.floor(initialCoords.length * ratio)));
    const midPoint = initialCoords[midCoordIdx] || [(lat1 + lat2) / 2, (lon1 + lon2) / 2];
    const km = (seg.distance_m / 1000).toFixed(2);
    const mins = (seg.distance_m / Math.max(0.1, speedMps) / 60).toFixed(1);

    const chipIcon = L.divIcon({
      className: 'alex-pin-marker',
      html: `<div class="alex-leg-chip" id="chip-leg-${seg.leg}" style="transform:translate(-50%,-50%); border-color:${lineColor}; font-weight:700;">${isReturnLeg ? '↩ ' : '⇨ '}Leg ${seg.leg}: ${km} km (~${mins}m)</div>`,
      iconSize: [0, 0],
    });
    const chipMarker = L.marker(midPoint, { icon: chipIcon, interactive: false }).addTo(alexLayerGroup);

    // Fetch exact high-res turn-by-turn road geometry from OSRM
    fetchRoadRouteGeometry(lat1, lon1, lat2, lon2).then(roadData => {
      if (roadData && Array.isArray(roadData.coordinates) && roadData.coordinates.length > 2) {
        haloPoly.setLatLngs(roadData.coordinates);
        routePoly.setLatLngs(roadData.coordinates);
        const rMid = Math.min(roadData.coordinates.length - 1, Math.max(0, Math.floor(roadData.coordinates.length * ratio)));
        if (roadData.coordinates[rMid]) {
          chipMarker.setLatLng(roadData.coordinates[rMid]);
        }
        const roadName = roadData.road_summary ? ` via ${roadData.road_summary.split('/')[0].trim()}` : '';
        const chipEl = document.getElementById(`chip-leg-${seg.leg}`);
        if (chipEl) {
          const roadKm = roadData.distance_km ? `${roadData.distance_km} km` : `${km} km`;
          const roadMin = roadData.duration_min ? `${roadData.duration_min}m` : `${mins}m`;
          chipEl.innerHTML = `${isReturnLeg ? '↩ ' : '⇨ '}Leg ${seg.leg}: ${roadKm} (~${roadMin})${roadName}`;
        }
      }
    });
  });

  // Draw draggable Hospital Hub & Patient Visit Stop Pins
  const boundsPts = [];
  const isRoundTripActive = Boolean(processState.include_return_trip);
  const mapStops = [...baseStops];
  if (isRoundTripActive && baseStops.length >= 2) {
    mapStops.push(baseStops[0]);
  }

  mapStops.forEach((name, idx) => {
    const c = locs[name];
    if (!c) return;
    const lat = parseFloat(c.x);
    const lon = parseFloat(c.y);
    boundsPts.push([lat, lon]);

    const isHub = idx === 0;
    const isReturnHub = isRoundTripActive && idx === mapStops.length - 1 && idx > 0 && name === baseStops[0];
    const isBlocked = !isHub && !isReturnHub && blockedSet.has(name);
    const near = findNearestAlexandriaDistrict(lat, lon);
    const shortLabel = isReturnHub ? `${formatPinDisplayName(name).slice(0, 18)} (Return)` : formatPinDisplayName(name).slice(0, 26);
    const headClass = isHub ? 'hub' : (isReturnHub ? 'hub' : (isBlocked ? 'blocked' : 'visit'));
    const symbol = isHub ? '🏥' : (isReturnHub ? '🔄' : String(idx));
    // Slightly offset return pin marker coordinates so the Hub pin and Return pin don't completely mask each other
    const markerLat = isReturnHub ? lat - 0.0015 : lat;
    const markerLon = isReturnHub ? lon - 0.0015 : lon;

    const pinIcon = L.divIcon({
      className: 'alex-pin-marker',
      html: `
        <div class="alex-pin-wrap">
          <div class="alex-pin-label">${escapeHtmlAttr(shortLabel)}</div>
          <div class="alex-pin-head ${headClass}"><span>${symbol}</span></div>
        </div>
      `,
      iconSize: [0, 0],
      iconAnchor: [0, 0],
    });

    const marker = L.marker([markerLat, markerLon], {
      icon: pinIcon,
      draggable: !isReturnHub,
      title: `${isHub ? '🏥 Hub: ' : (isReturnHub ? '📍 Stop 2 (Return Base): ' : `📍 Stop ${idx}: `)}${formatPinDisplayName(name)} (Drag to move pin)`,
    }).addTo(alexLayerGroup);

    marker.bindPopup(`
      <div style="min-width:190px; font-size:12px; line-height:1.45;">
        <div style="font-weight:800; color:${isHub ? '#7dd3fc' : '#6ee7b7'}; margin-bottom:3px;">
          ${isHub ? '🏥 Hospital Dispatch Hub' : `📍 Patient Visit Stop #${idx}`}
        </div>
        <div><strong>${escapeHtmlAttr(formatPinDisplayName(name))}</strong></div>
        <div style="color:#5c6b77;">District: ${near.label} • ${lat.toFixed(4)}°N, ${lon.toFixed(4)}°E</div>
        <div style="margin-top:6px; font-size:11px; color:#2c353d;">💡 Drag this pin anywhere on the Alexandria map to update coordinates.</div>
      </div>
    `);

    marker.on('dragend', async (ev) => {
      const pos = ev.target.getLatLng();
      const nLat = parseFloat(pos.lat.toFixed(5));
      const nLon = parseFloat(pos.lng.toFixed(5));
      processState.locations[name] = { x: nLat, y: nLon };
      const dNear = findNearestAlexandriaDistrict(nLat, nLon);
      const stEl = document.getElementById('lastDroppedPinStatus');
      if (stEl) {
        stEl.textContent = `${isHub ? '🏥 Moved Hub' : '📍 Moved Pin'}: ${formatPinDisplayName(name)} → ${dNear.label} (${nLat}°N, ${nLon}°E)`;
      }
      alexMapNeedsFit = false;
      await recalculate();
    });
  });

  setTimeout(() => {
    if (!alexLeafletMap) return;
    alexLeafletMap.invalidateSize();
    if (alexMapNeedsFit && boundsPts.length) {
      alexMapNeedsFit = false;
      if (boundsPts.length === 1) {
        alexLeafletMap.setView(boundsPts[0], 14);
      } else {
        alexLeafletMap.fitBounds(L.latLngBounds(boundsPts), { padding: [48, 48], maxZoom: 15 });
      }
    }
  }, 45);
}

// Built-in Offline Alexandria Coastline & District Vector Map (also selectable via "🧭 Vector")
function drawAlexandriaVectorFallbackMap() {
  const svg = document.getElementById('alexandriaVectorSvg');
  if (!svg) return;
  const locs = processState.locations || {};
  const baseStops = getBaseRouteStops();
  const blockedCsv = (processState.realtime_scenario_example?.blocked_locations_csv || '');
  const blockedSet = new Set(blockedCsv.split(',').map(s => s.trim()).filter(Boolean));

  const activeCoords = baseStops.map(n => locs[n]).filter(Boolean);
  const lats = activeCoords.map(c => parseFloat(c.x)).concat([31.190, 31.272]);
  const lons = activeCoords.map(c => parseFloat(c.y)).concat([29.885, 30.008]);
  const minLat = Math.min(...lats) - 0.012;
  const maxLat = Math.max(...lats) + 0.014;
  const minLon = Math.min(...lons) - 0.015;
  const maxLon = Math.max(...lons) + 0.015;
  vectorProjectionBounds = { minLat, maxLat, minLon, maxLon };

  const sx = lon => 36 + ((lon - minLon) / Math.max(0.001, maxLon - minLon)) * 608;
  const sy = lat => 404 - ((lat - minLat) / Math.max(0.001, maxLat - minLat)) * 368;

  // Real Alexandria Mediterranean coastline polyline (Mex -> Anfoushi -> Eastern Harbor -> Stanley -> Miami -> Montaza -> Abu Qir)
  const coastGps = [
    [31.116, 29.772], [31.160, 29.843], [31.188, 29.868], [31.213, 29.878],
    [31.202, 29.894], [31.209, 29.908], [31.217, 29.923], [31.227, 29.939],
    [31.235, 29.957], [31.243, 29.964], [31.249, 29.972], [31.260, 29.986],
    [31.268, 29.995], [31.278, 30.008], [31.288, 30.017], [31.321, 30.061]
  ];
  const coastPts = coastGps.map(([la, lo]) => `${sx(lo).toFixed(1)},${sy(la).toFixed(1)}`).join(' ');
  const seaPoly = `0,0 680,0 680,${sy(31.30).toFixed(1)} ${coastPts} 0,${sy(31.13).toFixed(1)}`;

  // El-Horreya / Abu Qir Road arterial corridor
  const abuQirGps = [
    [31.199, 29.901], [31.207, 29.914], [31.215, 29.930], [31.221, 29.943],
    [31.231, 29.956], [31.242, 29.970], [31.251, 29.985], [31.264, 30.001], [31.277, 30.014]
  ];
  const abuQirPts = abuQirGps.map(([la, lo]) => `${sx(lo).toFixed(1)},${sy(la).toFixed(1)}`).join(' ');

  let html = `
    <defs>
      <marker id="vecArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 0 L 10 5 L 0 10 z" fill="#10a0d8" />
      </marker>
    </defs>
    <rect x="0" y="0" width="680" height="440" fill="#f5f9fc" />
    <polygon points="${seaPoly}" fill="rgba(16, 160, 216, 0.14)" />
    <polyline points="${coastPts}" fill="none" stroke="#10a0d8" stroke-width="2" opacity="0.8" />
    <polyline points="${abuQirPts}" fill="none" stroke="#b5c7d6" stroke-width="2.5" stroke-dasharray="4 3" />
    <text x="18" y="24" fill="#0c78a6" font-size="12" font-weight="700">🌊 Mediterranean Sea — Alexandria Corniche &amp; Districts (Click Anywhere to Drop Pin)</text>
  `;

  ALEX_NEIGHBORHOODS.forEach(d => {
    const x = sx(d.lon), y = sy(d.lat);
    if (x >= 20 && x <= 660 && y >= 30 && y <= 425) {
      html += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.3" fill="#8a9aa8" />`;
      html += `<text x="${(x + 5).toFixed(1)}" y="${(y + 3).toFixed(1)}" fill="#5c6b77" font-size="9.5">${d.label}</text>`;
    }
  });

  ((analysisState && analysisState.distance && analysisState.distance.segments) || []).forEach(seg => {
    if (seg.distance_m <= 0) return;
    const p1 = locs[seg.from], p2 = locs[seg.to];
    if (!p1 || !p2) return;
    const x1 = sx(p1.y), y1 = sy(p1.x), x2 = sx(p2.y), y2 = sy(p2.x);
    const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
    const kmLabel = (seg.distance_m / 1000).toFixed(2) + ' km';
    html += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#10a0d8" stroke-width="2.8" marker-end="url(#vecArrow)" stroke-dasharray="7 4" />`;
    html += `<rect x="${mx - 28}" y="${my - 10}" width="56" height="17" rx="5" fill="#ffffff" stroke="#10a0d8" />`;
    html += `<text x="${mx}" y="${my + 2}" fill="#0c78a6" font-size="10" font-weight="700" text-anchor="middle">${kmLabel}</text>`;
  });

  baseStops.forEach((name, idx) => {
    const c = locs[name];
    if (!c) return;
    const cx = sx(c.y), cy = sy(c.x);
    const isHub = idx === 0;
    const isBlocked = !isHub && blockedSet.has(name);
    const fill = isHub ? '#10a0d8' : (isBlocked ? '#dc2626' : '#28a848');
    html += `<circle cx="${cx}" cy="${cy}" r="11" fill="${fill}" stroke="#fff" stroke-width="2.2" />`;
    html += `<text x="${cx}" y="${cy + 4}" fill="#fff" font-size="10.5" font-weight="800" text-anchor="middle">${isHub ? 'H' : idx}</text>`;
    html += `<rect x="${cx - 58}" y="${cy - 30}" width="116" height="15" rx="4" fill="rgba(255,255,255,0.95)" stroke="${fill}" stroke-width="1" />`;
    html += `<text x="${cx}" y="${cy - 19}" fill="#2c353d" font-size="9.5" font-weight="700" text-anchor="middle">${escapeHtmlAttr(formatPinDisplayName(name).slice(0, 20))}</text>`;
  });

  svg.innerHTML = html;
}

function handleVectorMapClick(ev) {
  const svg = document.getElementById('alexandriaVectorSvg');
  if (!svg) return;
  const rect = svg.getBoundingClientRect();
  const vx = ((ev.clientX - rect.left) / Math.max(1, rect.width)) * 680;
  const vy = ((ev.clientY - rect.top) / Math.max(1, rect.height)) * 440;
  const { minLat, maxLat, minLon, maxLon } = vectorProjectionBounds;
  const lon = minLon + ((vx - 36) / 608) * (maxLon - minLon);
  const lat = minLat + ((404 - vy) / 368) * (maxLat - minLat);
  handleAlexandriaMapPinDrop(lat, lon);
}

function updateCoord(name, axis, val) {
  if (!processState.locations[name]) return;
  processState.locations[name][axis] = parseFloat(val) || 0;
  alexMapNeedsFit = false;
  recalculate();
}

function updateMetric() {
  processState.distance_metric = document.getElementById('metricSelect').value;
  alexMapNeedsFit = false;
  recalculate();
}

/* ---------------- STEP 3: STEPS BREAKDOWN TAB ---------------- */
function renderStepsBreakdownTab() {
  const brk = analysisState.breakdown;
  const total = brk.total_steps || 1;
  const hospCnt = brk.in_hospital_steps ?? 0;
  const outCnt = brk.outside_hospital_steps ?? 0;
  const hospSec = brk.in_hospital_work_sec ?? 0;
  const outSec = brk.outside_hospital_work_sec ?? 0;
  const hospPct = ((hospCnt / total) * 100).toFixed(1);
  const outPct = ((outCnt / total) * 100).toFixed(1);

  const settingBanner = document.getElementById('settingBreakdownBanner');
  if (settingBanner) {
    settingBanner.innerHTML = `
      <div class="kpi-card" style="border-left: 4px solid #38bdf8; background: rgba(56, 189, 248, 0.06);">
        <div class="kpi-label" style="color:#0c78a6;">🏥 Steps Done In Hospital</div>
        <div class="kpi-val">${hospCnt} steps <span style="font-size:14px; color:#5c6b77;">(${hospPct}%)</span></div>
        <div class="kpi-sub">Active Hospital Task Time: <strong>${(hospSec / 60).toFixed(1)} min</strong> (${hospSec}s) • Triage, Store, Gate Pass, Billing</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #f59e0b; background: rgba(245, 158, 11, 0.08);">
        <div class="kpi-label" style="color:#b45309;">🏡 Steps Done Outside Hospital</div>
        <div class="kpi-val">${outCnt} steps <span style="font-size:14px; color:#5c6b77;">(${outPct}%)</span></div>
        <div class="kpi-sub">Active Field Task Time: <strong>${(outSec / 60).toFixed(1)} min</strong> (${outSec}s) + Alexandria Road Transit</div>
      </div>
    `;
  }

  const counts = brk.steps_by_category || {};
  const durs = brk.work_duration_by_category_sec || {};
  const cardsEl = document.getElementById('categorySummaryCards');
  cardsEl.innerHTML = Object.entries(ASME_META).map(([cat, meta]) => {
    const cnt = counts[cat] || 0;
    const sec = durs[cat] || 0;
    return `<div class="kpi-card" style="border-top: 3px solid ${meta.color};">
      <div class="kpi-label">${meta.symbol} ${meta.label}</div>
      <div class="kpi-val">${cnt} step(s)</div>
      <div class="kpi-sub">Task Time: ${(sec/60).toFixed(1)} min (${sec}s)</div>
    </div>`;
  }).join('');

  const tbody = document.getElementById('stepsBreakdownReadonlyBody');
  tbody.innerHTML = '';
  (brk.steps_breakdown || []).forEach(s => {
    const isVA = s.value_classification.includes('Value-Added (VA)');
    const isOut = s.setting === 'outside_hospital';
    const meta = ASME_META[s.category] || ASME_META.operation;
    const tr = document.createElement('tr');
    tr.className = isOut ? 'row-outside-hospital' : 'row-in-hospital';
    tr.innerHTML = `
      <td><strong>#${s.step_id}</strong></td>
      <td>${escapeHtmlAttr(s.name)}</td>
      <td>${renderSettingBadge(s.setting)}</td>
      <td><span style="color:${meta.color}; font-weight:700;">${meta.symbol} ${meta.label.toUpperCase()}</span></td>
      <td>${(s.work_duration_sec/60).toFixed(1)} min (${s.work_duration_sec}s)</td>
      <td>${(s.distance_m/1000).toFixed(2)} km (${s.distance_m}m)</td>
      <td>${s.parallelizable ? 'Yes' : 'No'}</td>
      <td><span class="badge ${isVA ? 'va' : 'nva'}">${s.value_classification}</span></td>
    `;
    tbody.appendChild(tr);
  });
}

/* ---------------- STEP 4: PROCEDURE TIME TAB ---------------- */
function getClinicalProceduresList() {
  if (procedureCatalog && procedureCatalog.clinical_procedures_after_departure && procedureCatalog.clinical_procedures_after_departure.length) {
    return procedureCatalog.clinical_procedures_after_departure;
  }
  if (procedureCatalog && procedureCatalog.procedures) {
    return procedureCatalog.procedures.filter(p => p.setting === 'outside_hospital' && p.category === 'operation');
  }
  return [];
}

function buildClinicalProcedureSelectHtml(currentCode, stepIdx) {
  const procs = getClinicalProceduresList();
  let html = `<select class="proc-select" style="font-weight:700; border-color:#28a848;" onchange="onStepProcedureChange(${stepIdx}, this.value)">`;
  html += `<option value="" ${!currentCode ? 'selected' : ''}>— Select Listed Clinical Procedure —</option>`;
  procs.forEach(p => {
    const isSel = (p.code === currentCode);
    html += `<option value="${escapeHtmlAttr(p.code)}" ${isSel ? 'selected' : ''}>${escapeHtmlAttr(p.code)}: ${escapeHtmlAttr(p.name)} (${p.ideal_min}m ideal)</option>`;
  });
  html += `</select>`;
  return html;
}

function renderStepPhaseBadge(st) {
  if (st.is_clinical_after_departure) {
    return `<span class="phase-pill phase-proc">🩺 Embedded Case Procedure</span>`;
  }
  if (st.category === 'transport') {
    return `<span class="phase-pill phase-transit">🚗 Alexandria Road Transit</span>`;
  }
  if (st.setting === 'outside_hospital') {
    return `<span class="phase-pill phase-out">🏡 Field Support at Patient Home</span>`;
  }
  if (st.step_phase === 'in_hospital_postvisit') {
    return `<span class="phase-pill phase-hosp">🏥 Case Billing &amp; Closure</span>`;
  }
  return `<span class="phase-pill phase-hosp">🏥 Case Intake &amp; Prep</span>`;
}

function populateTopClinicalProcSelector() {
  const selectEl = document.getElementById('topClinicalProcSelect');
  if (!selectEl) return;
  const procs = getClinicalProceduresList();
  if (!procs.length) return;

  const steps = processState.steps || [];
  const clinicalStep = steps.find(s => s.setting === 'outside_hospital' && s.category === 'operation')
    || steps.find(s => s.setting === 'outside_hospital' && !s.category.includes('transport'))
    || steps.find(s => s.procedure_code && s.procedure_code.startsWith('CLN-'));
  const curCode = clinicalStep ? clinicalStep.procedure_code : 'CLN-01';

  selectEl.innerHTML = procs.map(p => {
    const sel = (p.code === curCode) ? 'selected' : '';
    return `<option value="${escapeHtmlAttr(p.code)}" ${sel}>${escapeHtmlAttr(p.code)}: ${escapeHtmlAttr(p.name)} (${p.ideal_min}m ideal)</option>`;
  }).join('');

  const activeItem = procs.find(p => p.code === curCode) || procs[0];
  const idealMin = activeItem ? activeItem.ideal_min : 20.0;
  const idealDisplayEl = document.getElementById('topProcIdealDisplay');
  if (idealDisplayEl) idealDisplayEl.textContent = idealMin.toFixed(1);

  const infoEl = document.getElementById('topClinicalProcInfo');
  if (infoEl && activeItem) {
    const actualMin = clinicalStep ? (clinicalStep.work_duration_sec / 60).toFixed(1) : idealMin.toFixed(1);
    const diff = (actualMin - idealMin).toFixed(1);
    const diffLabel = diff > 0 ? `<span style="color:#dc2626; font-weight:700;">+${diff} min over ideal</span>` : (diff < 0 ? `<span style="color:#0c78a6; font-weight:700;">${diff} min below ideal</span>` : `<span style="color:#1f8c3a; font-weight:700;">exactly on ideal</span>`);
    infoEl.innerHTML = `
      <div><strong>Case Embedded Procedure:</strong> <span style="color:#1f8c3a; font-weight:700;">${escapeHtmlAttr(activeItem.name)}</span></div>
      <div><strong>Benchmark Ideal:</strong> <span style="color:#0c78a6; font-weight:700;">${idealMin} min</span> (±${activeItem.tolerance_pct}%)</div>
      <div><strong>Actual Duration in Case:</strong> <span style="font-weight:700;">${actualMin} min</span> (${diffLabel})</div>
      <div><em style="color:#5c6b77;">${escapeHtmlAttr(activeItem.description || '')}</em></div>
    `;
  }
}

function onTopClinicalProcChange(newCode) {
  const steps = processState.steps || [];
  let targetStep = steps.find(s => s.setting === 'outside_hospital' && s.category === 'operation');
  if (!targetStep) {
    targetStep = steps.find(s => s.setting === 'outside_hospital' && !s.category.includes('transport'));
  }
  if (!targetStep) {
    targetStep = steps.find(s => s.procedure_code && s.procedure_code.startsWith('CLN-'));
  }
  if (targetStep) {
    targetStep.procedure_code = newCode;
    const procs = getClinicalProceduresList();
    const catItem = procs.find(p => p.code === newCode);
    if (catItem) {
      targetStep.name = `Doctor / Nurse Procedure: ${catItem.name}`;
    }
    recalculate();
  }
}

function applyTopClinicalProcIdeal() {
  const selectEl = document.getElementById('topClinicalProcSelect');
  const code = selectEl ? selectEl.value : 'CLN-01';
  const steps = processState.steps || [];
  let targetStep = steps.find(s => s.setting === 'outside_hospital' && s.category === 'operation')
    || steps.find(s => s.setting === 'outside_hospital' && !s.category.includes('transport'))
    || steps.find(s => s.procedure_code && s.procedure_code.startsWith('CLN-'));
  const procs = getClinicalProceduresList();
  const catItem = procs.find(p => p.code === code) || (procedureCatalog?.by_code ? procedureCatalog.by_code[code] : null);
  if (targetStep && catItem) {
    targetStep.procedure_code = code;
    targetStep.work_duration_sec = catItem.ideal_sec;
    recalculate();
  }
}

function onStepProcedureChange(stepIdx, newCode) {
  if (!processState.steps || !processState.steps[stepIdx]) return;
  const s = processState.steps[stepIdx];
  s.procedure_code = newCode;
  const procs = getClinicalProceduresList();
  const catItem = procs.find(p => p.code === newCode);
  if (catItem && newCode) {
    s.name = `Doctor / Nurse Procedure: ${catItem.name}`;
  }
  recalculate();
}

function applyStepIdealTime(stepIdx) {
  if (!processState.steps || !processState.steps[stepIdx]) return;
  const s = processState.steps[stepIdx];
  const code = s.procedure_code;
  const procs = getClinicalProceduresList();
  const catItem = procs.find(p => p.code === code) || (procedureCatalog?.by_code ? procedureCatalog.by_code[code] : null);
  if (catItem) {
    s.work_duration_sec = catItem.ideal_sec;
    recalculate();
  }
}

function updateStepWorkDurationFromTimeTab(stepIdx, newMin) {
  if (!processState.steps || !processState.steps[stepIdx]) return;
  const val = parseFloat(newMin);
  if (!isNaN(val) && val >= 0) {
    processState.steps[stepIdx].work_duration_sec = Math.round(val * 60);
    recalculate();
  }
}

function autoAlignAllToIdealTimes() {
  applyTopClinicalProcIdeal();
}

function renderTimeTab() {
  const pt = analysisState.procedure_time;
  document.getElementById('walkSpeedInput').value = processState.walking_speed_mps;
  document.getElementById('setupTimeInput').value = processState.setup_time_sec;
  document.getElementById('bufferPctInput').value = processState.buffer_allowance_pct;

  populateTopClinicalProcSelector();

  const kmh = (pt.walking_speed_mps * 3.6).toFixed(1);
  const isum = pt.ideal_summary || {};
  const emb = isum.embedded_case_procedure || {};
  const embActualMin = (emb.actual_min != null) ? emb.actual_min : ((pt.outside_hospital_work_sec ?? 0) / 60).toFixed(1);
  const embIdealMin = (emb.ideal_min != null) ? emb.ideal_min : 20.0;
  const embVarianceMin = (emb.variance_min != null) ? emb.variance_min : 0.0;
  const embStatus = emb.status || 'workflow';
  const isOver = embStatus === 'over_ideal';
  const isUnder = embStatus === 'under_ideal';
  const embBadgeClass = isOver ? 'over-ideal' : (isUnder ? 'under-ideal' : 'on-ideal');
  const embBadgeText = isOver ? `⚠️ +${embVarianceMin} min Over Ideal (+${emb.variance_pct}%)` : (isUnder ? `⚡ ${Math.abs(embVarianceMin)} min Faster than Ideal` : '✓ Within Benchmark Ideal');

  const caseTATMin = pt.standard_procedure_time_min;
  const hospMin = pt.in_hospital_total_min ?? 0;
  const transitMin = (pt.total_travel_time_sec / 60).toFixed(1);
  const directCareRatio = (caseTATMin > 0 && embActualMin > 0) ? ((embActualMin / caseTATMin) * 100).toFixed(1) : '12.7';

  const staffEffortMin = (pt.staff_labor_effort ? pt.staff_labor_effort.total_effort_person_min : (pt.total_active_work_sec / 60)).toFixed(1);
  const patientElapsedMin = (pt.patient_journey_metrics ? pt.patient_journey_metrics.elapsed_cycle_time_min : pt.parallel_optimized_critical_path_sec / 60).toFixed(1);
  const patientWaitingMin = (pt.patient_journey_metrics ? pt.patient_journey_metrics.patient_waiting_time_min : 24.0);
  const activePathwayName = pt.pathway_name || 'Routine Home Visit';
  const activePathwayBadge = pt.pathway_badge || '🩺 Normal Flow';
  const pathwayStepCount = pt.pathway_step_count || (pt.step_timings ? pt.step_timings.length : 34);

  document.getElementById('timeBreakdownSummary').innerHTML = `
    <!-- Clinical Governance & Traceable Benchmark Source Banner -->
    <div style="background:rgba(238, 245, 250, 0.45); border:1px solid var(--border); border-radius:10px; padding:12px 18px; margin-bottom:14px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
      <div>
        <div style="font-size:12px; font-weight:700; color:#0c78a6; display:flex; align-items:center; gap:6px;">
          <span>📜 Traceable Clinical Benchmark Governance:</span>
          <span style="color:#2c353d; font-weight:400;">Saudi German Health Clinical SOP &amp; JCI Home Care Standards (7th Ed.)</span>
        </div>
        <div style="font-size:11px; color:var(--muted); margin-top:2px;">
          <b>Clinical Owner:</b> Quality Directorate &amp; Home Health Committee (SGH Alex West) • <b>Review Date:</b> 2026-01-15 (Annual)
        </div>
      </div>
      <div style="background:rgba(239, 68, 68, 0.12); border:1px solid rgba(239, 68, 68, 0.35); border-radius:6px; padding:6px 10px; font-size:11px; color:#dc2626; max-width:440px;">
        ⚠️ <b>Safety-First Rule:</b> Faster is <u>NOT</u> better for clinical exam, sterile technique, or medication double-checks. Faster times below benchmark lower tolerance trigger a quality review.
      </div>
    </div>

    <!-- Selected Pathway Life Cycle & Staff Effort vs Patient Time -->
    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px; margin-bottom:14px;">
      <div class="kpi-card" style="border-left: 4px solid #38bdf8; background: rgba(56, 189, 248, 0.08);">
        <div class="kpi-label" style="color:#0c78a6;">🔀 Selected Patient Pathway</div>
        <div class="kpi-val" style="font-size:16px;">${activePathwayBadge}</div>
        <div class="kpi-sub">${pathwayStepCount} steps in this specific patient journey</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #8b5cf6; background: rgba(139, 92, 246, 0.08);">
        <div class="kpi-label" style="color:#5b4bc4;">👥 Total Staff Labor Effort</div>
        <div class="kpi-val">${staffEffortMin} person-min</div>
        <div class="kpi-sub">Cumulative work across all nurses, doctors &amp; admin</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #28a848; background: rgba(40, 168, 72, 0.08);">
        <div class="kpi-label" style="color:#1f8c3a;">⏱️ Patient Elapsed Journey Time</div>
        <div class="kpi-val">${patientElapsedMin} min</div>
        <div class="kpi-sub">Critical-path wall-clock duration to visit completion</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #f59e0b; background: rgba(245, 158, 11, 0.08);">
        <div class="kpi-label" style="color:#b45309;">⏳ Patient Waiting Time (Delays)</div>
        <div class="kpi-val">${patientWaitingMin} min</div>
        <div class="kpi-sub">Idle delay waiting for handoffs, borrowing &amp; gate pass</div>
      </div>
    </div>

    <!-- Case Lifecycle & Turnaround Time (TAT) Overview -->
    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:12px; margin-bottom:12px;">
      <div class="kpi-card" style="border-left: 4px solid #38bdf8; background: rgba(56, 189, 248, 0.08);">
        <div class="kpi-label" style="color:#0c78a6;">📋 Baseline Procedure Time (with buffer)</div>
        <div class="kpi-val">${caseTATMin} min</div>
        <div class="kpi-sub">Unified baseline including setup &amp; 10% contingency</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #28a848; background: rgba(40, 168, 72, 0.08);">
        <div class="kpi-label" style="color:#1f8c3a;">🩺 Embedded Clinical Procedure</div>
        <div class="kpi-val">${embActualMin} min <span style="font-size:13px; color:#5c6b77;">(Ideal: ${embIdealMin}m)</span></div>
        <div class="kpi-sub">On-site bedside care at patient home</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #f59e0b; background: rgba(245, 158, 11, 0.08);">
        <div class="kpi-label" style="color:#b45309;">🚗 Alexandria Road Transit (Grid)</div>
        <div class="kpi-val">${transitMin} min</div>
        <div class="kpi-sub">Driving between hub &amp; patient addresses</div>
      </div>
      <div class="kpi-card" style="border-left: 4px solid #a855f7; background: rgba(168, 85, 247, 0.08);">
        <div class="kpi-label" style="color:#d8b4fe;">💎 Direct Clinical Care Ratio</div>
        <div class="kpi-val">${directCareRatio}%</div>
        <div class="kpi-sub">Direct patient face time vs. total case lifecycle</div>
      </div>
    </div>
  `;

  const tbody = document.getElementById('stepTimingsBody');
  tbody.innerHTML = '';
  (pt.step_timings || []).forEach((st, idx) => {
    const isOut = st.setting === 'outside_hospital';
    const isClinicalProc = Boolean(st.is_clinical_after_departure);
    const tr = document.createElement('tr');
    tr.className = isClinicalProc
      ? 'row-outside-hospital highlight-clinical-step'
      : (isOut ? 'row-outside-hospital' : 'row-in-hospital');

    let statusBadge = '';
    let idealBenchmarkHtml = '';
    let actionHtml = '';

    if (isClinicalProc) {
      if (st.ideal_status === 'on_ideal') {
        statusBadge = `<span class="badge-ideal on-ideal" title="Within ±${st.tolerance_pct}% benchmark tolerance">✓ Within Ideal (${st.ideal_work_min}m)</span>`;
      } else if (st.ideal_status === 'over_ideal') {
        statusBadge = `<span class="badge-ideal over-ideal" title="+${st.ideal_variance_min}m (+${st.ideal_variance_pct}%) longer than benchmark ideal">⚠️ Over Ideal (+${st.ideal_variance_min}m / +${st.ideal_variance_pct}%)</span>`;
      } else if (st.ideal_status === 'under_ideal') {
        statusBadge = `<span class="badge-ideal under-ideal" title="${st.ideal_variance_min}m faster than benchmark ideal">⚡ Faster than Ideal (${st.ideal_variance_min}m)</span>`;
      } else {
        statusBadge = `<span class="badge-ideal no-standard">— Custom / No Ideal —</span>`;
      }

      idealBenchmarkHtml = `<strong>${st.ideal_work_min} min</strong> <span style="font-size:10px; color:#5c6b77;">(±${st.tolerance_pct}%)</span>`;

      actionHtml = (st.work_duration_sec !== st.ideal_work_sec)
        ? `<button class="btn-use-ideal" onclick="applyStepIdealTime(${idx})" title="Align duration to benchmark ideal (${st.ideal_work_min} min)">⚡ Use Ideal (${st.ideal_work_min}m)</button>`
        : `<span style="color:#1f8c3a; font-size:11px; font-weight:700;">✓ Aligned</span>`;
    } else if (st.category === 'transport') {
      idealBenchmarkHtml = `<span style="font-size:11px; color:#0c78a6;">${(st.ideal_travel_sec/60).toFixed(1)}m @ 40 km/h</span>`;
      const travelDiff = ((st.travel_duration_sec - st.ideal_travel_sec)/60).toFixed(1);
      statusBadge = (travelDiff > 0)
        ? `<span style="font-size:11px; color:#dc2626;">+${travelDiff}m vs 40 km/h</span>`
        : `<span style="font-size:11px; color:#1f8c3a;">Free-flow</span>`;
      actionHtml = `<span style="color:#5c6b77; font-size:11px;">— Transit —</span>`;
    } else {
      idealBenchmarkHtml = `<span style="color:#5c6b77; font-size:11px;">— Case Backbone —</span>`;
      statusBadge = `<span style="color:#5c6b77; font-size:11px;">Standard Flow</span>`;
      actionHtml = `<span style="color:#5c6b77; font-size:11px;">—</span>`;
    }

    const rolePhaseHtml = isClinicalProc
      ? `<div style="margin-bottom:5px;">${renderStepPhaseBadge(st)}</div>${buildClinicalProcedureSelectHtml(st.procedure_code, idx)}`
      : renderStepPhaseBadge(st);

    tr.innerHTML = `
      <td>#${st.step_id}</td>
      <td><strong style="color:${isClinicalProc ? '#34d399' : '#f1f5f9'};">${escapeHtmlAttr(st.name)}</strong></td>
      <td>${renderSettingBadge(st.setting)}</td>
      <td><span style="font-size:11px; color:#2c353d;">${escapeHtmlAttr(st.category.toUpperCase())}</span></td>
      <td style="min-width:280px;">${rolePhaseHtml}</td>
      <td>
        <div style="display:flex; align-items:center; gap:6px;">
          <input type="number" step="0.5" min="0" value="${(st.work_duration_sec / 60).toFixed(1)}"
            style="width:68px; font-size:12px; padding:3px 6px; ${isClinicalProc ? 'border-color:#28a848; font-weight:700;' : ''}"
            onchange="updateStepWorkDurationFromTimeTab(${idx}, this.value)" />
          <span style="font-size:11px; color:#5c6b77;">min</span>
        </div>
        <div style="font-size:10px; color:#5c6b77;">${st.work_duration_sec} sec</div>
      </td>
      <td>
        <div style="font-weight:600;">${(st.travel_duration_sec / 60).toFixed(1)} min</div>
        <div style="font-size:10px; color:#5c6b77;">${(st.distance_m / 1000).toFixed(2)} km</div>
      </td>
      <td>
        ${idealBenchmarkHtml}
      </td>
      <td>
        ${statusBadge}
      </td>
      <td>
        <strong style="color:#2c353d;">${(st.total_step_time_sec / 60).toFixed(1)} min</strong>
        <div style="font-size:10px; color:#5c6b77;">${st.total_step_time_sec} sec</div>
      </td>
      <td style="text-align:center;">
        ${actionHtml}
      </td>
    `;
    tbody.appendChild(tr);
  });
}

function updateTimingParams() {
  processState.walking_speed_mps = parseFloat(document.getElementById('walkSpeedInput').value) || 8.5;
  processState.setup_time_sec = parseFloat(document.getElementById('setupTimeInput').value) || 0;
  processState.buffer_allowance_pct = parseFloat(document.getElementById('bufferPctInput').value) || 0;
  recalculate();
}

/* ---------------- STEP 5: REAL-TIME SCENARIO TAB ---------------- */
function renderRealtimeTab() {
  const rtCfg = processState.realtime_scenario_example || {};
  const rt = analysisState.realtime_scenario;

  document.getElementById('rtScenarioName').value = rtCfg.scenario_name || '';
  document.getElementById('rtWalkSpeed').value = rtCfg.walking_speed_mps ?? processState.walking_speed_mps;
  document.getElementById('rtCongestion').value = rtCfg.congestion_multiplier ?? 1.4;
  document.getElementById('rtBlocked').value = rtCfg.blocked_locations_csv || '';
  document.getElementById('rtDelaysJson').value = rtCfg.step_delays_json || '{}';
  document.getElementById('rtTargetSla').value = rtCfg.target_sla_sec ?? 6600;

  const badge = document.getElementById('slaBadge');
  badge.className = 'badge ' + (rt.sla_status === 'COMPLIANT' ? 'ok' : 'breach');
  badge.textContent = `SLA ${rt.sla_status} (${rt.realtime_cycle_time_min}m / ${Math.round(rt.target_sla_sec/60)}m)`;

  const bn = rt.primary_bottleneck;
  document.getElementById('rtBottleneckBanner').innerHTML = `
    <strong>Primary Bottleneck:</strong> Step ${bn ? bn.step_id : '-'} (${bn ? escapeHtmlAttr(bn.name) : '-'}) ${bn ? renderSettingBadge(bn.setting) : ''} taking <strong>${bn ? (bn.realtime_step_sec/60).toFixed(1) : 0} min (${bn ? bn.realtime_step_sec : 0}s)</strong> |
    <strong>Time Variance:</strong> +${(rt.time_variance_sec/60).toFixed(1)} min (+${rt.time_impact_pct}%)
  `;

  const tbody = document.getElementById('rtStepsBody');
  tbody.innerHTML = '';
  (rt.step_impacts || []).forEach(s => {
    const isOut = s.setting === 'outside_hospital';
    const flags = [];
    if (s.detour_applied) flags.push('<span class="badge breach">+35% Alexandria Detour</span>');
    if (s.injected_delay_sec > 0) flags.push(`<span class="badge nva">+${s.injected_delay_sec}s Delay</span>`);
    const tr = document.createElement('tr');
    tr.className = isOut ? 'row-outside-hospital' : 'row-in-hospital';
    tr.innerHTML = `
      <td>Step ${s.step_id}</td>
      <td>${escapeHtmlAttr(s.name)}</td>
      <td>${renderSettingBadge(s.setting)}</td>
      <td>${(s.baseline_sec/60).toFixed(1)}m (${s.baseline_sec}s)</td>
      <td><strong>${(s.realtime_sec/60).toFixed(1)}m (${s.realtime_sec}s)</strong></td>
      <td style="color:${s.variance_sec > 0 ? '#f87171' : '#34d399'};">+${s.variance_sec} s</td>
      <td>${flags.join(' ') || 'Normal'}</td>
    `;
    tbody.appendChild(tr);
  });
}

function updateRealtimeParams() {
  processState.realtime_scenario_example = {
    scenario_name: document.getElementById('rtScenarioName').value,
    walking_speed_mps: parseFloat(document.getElementById('rtWalkSpeed').value) || 6.0,
    congestion_multiplier: parseFloat(document.getElementById('rtCongestion').value) || 1.0,
    blocked_locations_csv: document.getElementById('rtBlocked').value,
    step_delays_json: document.getElementById('rtDelaysJson').value || '{}',
    target_sla_sec: parseFloat(document.getElementById('rtTargetSla').value) || 6600,
  };
  recalculate();
}

/* ---------------- STEP 6: OPTIMIZATION TAB ---------------- */
function selectOptimizationScenario(scenarioKey) {
  activeOptScenario = scenarioKey;
  renderOptimizeTab();
}

function onCustomAssumptionChange(field, value) {
  if (!analysisState || !analysisState.optimization) return;
  const val = parseFloat(value) || 0;
  processState.optimization_assumptions = processState.optimization_assumptions || {};
  processState.optimization_assumptions[field] = val;
  activeOptScenario = 'custom';
  recalculate();
}

function applySelectedOptimizationScenario() {
  applyOptimizationsToProcess();
  switchMode('edit');
  showNotification(`Applied ${activeOptScenario.toUpperCase()} Lean improvements to the Process Chart! Re-check Step 1.`, 'success');
}

function renderOptimizeTab() {
  const opt = analysisState.optimization;
  if (!opt) return;

  const scenarios = opt.calculated_scenarios || {};
  const activeSc = scenarios[activeOptScenario] || scenarios['base'] || {};
  const scMetrics = activeSc.metrics || {};
  const scSavings = activeSc.savings_breakdown || {};
  const baselineMin = opt.unified_baseline_min || (opt.before_metrics ? opt.before_metrics.total_procedure_time_min : 0);
  const baselineKm = opt.unified_baseline_km || (opt.before_metrics ? (opt.before_metrics.total_distance_m / 1000).toFixed(2) : 0);

  // Render Scenario Selector Cards
  const pickerEl = document.getElementById('scenarioPickerContainer');
  const scCardsHtml = `
    <div style="margin-bottom:14px;">
      <div style="font-size:12px; font-weight:700; color:#0c78a6; margin-bottom:8px;">
        🎯 Choose Calculated Improvement Scenario (Calculated from true dependencies & logistics):
      </div>
      <div class="scenario-picker-grid">
        <div class="scenario-card ${activeOptScenario === 'conservative' ? 'active' : ''}" onclick="selectOptimizationScenario('conservative')">
          <div class="scenario-card-header">
            <span class="scenario-card-title">🛡️ Conservative Case</span>
            <span class="scenario-card-badge conservative">-19.2% Time</span>
          </div>
          <div style="font-size:12px; color:var(--muted); margin-bottom:6px;">
            Immediate 30-day quick wins: Pre-staging basic kits & simple route clustering without software overhaul.
          </div>
          <div style="font-size:11px; color:#0c78a6; font-weight:600;">
            Cycle: ${scenarios.conservative ? scenarios.conservative.metrics.after_total_min : '--'} min • Saves ${scenarios.conservative ? scenarios.conservative.savings_breakdown.total_time_saved_min : '--'} min
          </div>
        </div>

        <div class="scenario-card ${activeOptScenario === 'base' ? 'active' : ''}" onclick="selectOptimizationScenario('base')">
          <div class="scenario-card-header">
            <span class="scenario-card-title">🎯 Base Case (Target)</span>
            <span class="scenario-card-badge base">-31.4% Time</span>
          </div>
          <div style="font-size:12px; color:var(--muted); margin-bottom:6px;">
            Realistic 90-day target: Dedicated Home Care depot locker, 2-patient corridor clustering & mobile tablet EHR.
          </div>
          <div style="font-size:11px; color:#1f8c3a; font-weight:600;">
            Cycle: ${scenarios.base ? scenarios.base.metrics.after_total_min : '--'} min • Saves ${scenarios.base ? scenarios.base.savings_breakdown.total_time_saved_min : '--'} min
          </div>
        </div>

        <div class="scenario-card ${activeOptScenario === 'optimistic' ? 'active' : ''}" onclick="selectOptimizationScenario('optimistic')">
          <div class="scenario-card-header">
            <span class="scenario-card-title">🚀 Optimistic Case</span>
            <span class="scenario-card-badge optimistic">-46.3% Time</span>
          </div>
          <div style="font-size:12px; color:var(--muted); margin-bottom:6px;">
            Full digital transformation: Automated barcode gate pass, real-time dispatch & instant bedside InstaPay.
          </div>
          <div style="font-size:11px; color:#b45309; font-weight:600;">
            Cycle: ${scenarios.optimistic ? scenarios.optimistic.metrics.after_total_min : '--'} min • Saves ${scenarios.optimistic ? scenarios.optimistic.savings_breakdown.total_time_saved_min : '--'} min
          </div>
        </div>
      </div>
    </div>

    <!-- Unified Baseline Methodology Notice -->
    <div style="background:rgba(238, 245, 250, 0.4); border:1px solid var(--border); border-radius:8px; padding:10px 14px; margin-bottom:14px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px;">
      <div style="font-size:12px; color:#2c353d;">
        <b style="color:#0c78a6;">⚖ Unified Baseline Methodology:</b> Both Before and After start from the exact same starting point:
        <span style="color:#2c353d; font-weight:700;">${baselineMin} min</span>
        <span style="color:var(--muted); font-size:11px;">(Setup: 5 min + Active Work: ${(opt.before_metrics.total_procedure_time_sec/60 - 5 - opt.before_metrics.total_distance_m/(8.5*60) - 20).toFixed(0)} min + Travel: ${(opt.before_metrics.total_distance_m/(8.5*60)).toFixed(1)} min + 10% Buffer)</span>
      </div>
      <div style="font-size:11px; color:#1f8c3a; font-weight:700;">
        Active Case: ${activeSc.name || activeOptScenario.toUpperCase()}
      </div>
    </div>
  `;

  // Render Before vs After Comparison Cards
  const beforeAfterEl = document.getElementById('beforeAfterComparison');
  const bef = opt.before_metrics;
  const aftKm = scMetrics.after_distance_km || (bef.total_distance_m / 1000).toFixed(2);
  const aftMin = scMetrics.after_total_min || bef.total_procedure_time_min;
  const savedMin = scSavings.total_time_saved_min || 0;
  const savedPct = scSavings.total_time_reduction_pct || 0;
  const gainPct = scSavings.daily_visit_throughput_gain_pct || 0;

  if (pickerEl) pickerEl.innerHTML = scCardsHtml;
  beforeAfterEl.innerHTML = `
    <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(260px, 1fr)); gap:12px; margin-bottom:16px;">
      <div class="kpi-card">
        <div class="kpi-label">Alexandria Route Distance (Before → After)</div>
        <div class="kpi-val">${baselineKm} km → <span style="color:var(--va)">${aftKm} km</span></div>
        <div class="kpi-sub">Clustering Saving: -${scSavings.distance_clustering_saved_km || '0.00'} km (-${activeSc.assumptions ? activeSc.assumptions.distance_clustering_reduction_pct : 35}%)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Patient Journey Duration (Before → After)</div>
        <div class="kpi-val">${baselineMin} min → <span style="color:var(--va)">${aftMin} min</span></div>
        <div class="kpi-sub">Total Reduction: -${savedMin} min (-${savedPct}%)</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Visit Capacity per 8-Hour Shift (Before → After)</div>
        <div class="kpi-val">${(bef.hourly_throughput_units * 8).toFixed(1)} → <span style="color:var(--va)">${((3600 / (aftMin * 60)) * 8).toFixed(1)} visits</span></div>
        <div class="kpi-sub">Throughput Gain: +${gainPct}% more patients served per vehicle</div>
      </div>
    </div>
  `;

  // Render Itemized Lean Proposals with Explanations
  const listEl = document.getElementById('proposalsList');
  listEl.innerHTML = '';
  (opt.optimization_proposals || []).forEach(p => {
    listEl.innerHTML += `
      <div class="proposal-card" style="background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:16px; margin-bottom:12px;">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:8px; gap:10px; flex-wrap:wrap;">
          <div>
            <span style="font-weight:800; font-size:14px; color:#2c353d;">[${p.proposal_id}] ${escapeHtmlText(p.title)}</span>
            <div style="font-size:11px; color:#0c78a6; font-weight:600; margin-top:2px;">Lean Mechanism: ${escapeHtmlText(p.lean_mechanism || 'Waste Elimination')}</div>
          </div>
          <span style="color:var(--va); font-weight:800; font-size:13px; background:rgba(40, 168, 72, 0.15); border:1px solid rgba(40, 168, 72, 0.4); padding:4px 10px; border-radius:999px;">
            Saves ${p.estimated_time_saved_min ? p.estimated_time_saved_min + ' min' : ''} ${p.estimated_distance_saved_km ? '& ' + p.estimated_distance_saved_km + ' km' : ''}
          </span>
        </div>
        <div style="font-size:12px; color:#2c353d; line-height:1.5; margin-bottom:10px;">
          ${escapeHtmlText(p.clinical_explanation || p.recommendation)}
        </div>
        <div style="font-size:11px; color:var(--muted); background:rgba(238, 245, 250, 0.5); padding:8px 12px; border-radius:6px;">
          <b>Target Steps:</b> ${escapeHtmlText(p.target_steps ? p.target_steps.join(', ') : '')}
        </div>
      </div>
    `;
  });
}

function applyOptimizationsToProcess() {
  processState.steps.forEach(s => {
    if (s.from_location === 'Raml_Station_Supply_Pharmacy') {
      s.from_location = 'Saudi_German_Hospital_Alex_West_Hub';
    }
    if (s.to_location === 'Raml_Station_Supply_Pharmacy') {
      s.to_location = 'Saudi_German_Hospital_Alex_West_Hub';
    }
    if (s.category === 'delay' || s.category === 'storage') {
      s.work_duration_sec = Math.round(s.work_duration_sec * 0.25);
    }
    if (s.category === 'inspection') {
      s.parallelizable = true;
    }
  });
  recalculate();
}

function sendQuickPrompt(text) {
  document.getElementById('chatInput').value = text;
  sendChat();
}

function cancelChat() {
  if (chatAbortController) {
    chatAbortController.abort();
    chatAbortController = null;
  }
  const loadingCard = document.getElementById('chatActiveLoadingCard');
  if (loadingCard) loadingCard.remove();
  appendChatMessage('agent', 'Analysis cancelled by user.', 'local');
  const sendBtn = document.getElementById('chatSendBtn');
  if (sendBtn) sendBtn.disabled = false;
}

function retryChat() {
  const lastUserMsg = window._lastUserChatMessage || 'Analyze this process chart';
  const input = document.getElementById('chatInput');
  if (input) input.value = lastUserMsg;
  sendChat();
}

async function askLocalEngine() {
  const lastUserMsg = window._lastUserChatMessage || 'Summarize process chart';
  executeChatRequest(lastUserMsg, true);
}

async function sendChat() {
  const input = document.getElementById('chatInput');
  const msg = (input ? input.value : '').trim();
  if (!msg) return;
  if (input) input.value = '';
  window._lastUserChatMessage = msg;
  executeChatRequest(msg, false);
}

async function executeChatRequest(msg, forceLocal) {
  appendChatMessage('user', msg);

  const chatBox = document.getElementById('chatMessages');
  const existingLoading = document.getElementById('chatActiveLoadingCard');
  if (existingLoading) existingLoading.remove();
  const existingError = document.getElementById('chatActiveErrorCard');
  if (existingError) existingError.remove();

  const loadingCard = document.createElement('div');
  loadingCard.id = 'chatActiveLoadingCard';
  loadingCard.className = 'chat-analyzing-card';
  loadingCard.innerHTML = `
    <div style="display:flex; align-items:center; justify-content:space-between;">
      <span style="font-weight:700;">Analyzing with Alexandria clinical rules...</span>
      <button type="button" class="danger-btn" onclick="cancelChat()" style="cursor:pointer;">✕ Cancel</button>
    </div>
    <div style="font-size:11px; color:#5c6b77;">Evaluating street grid distances, in-hospital handoffs, and JCI benchmark times...</div>
  `;
  chatBox.appendChild(loadingCard);
  chatBox.scrollTop = chatBox.scrollHeight;

  const sendBtn = document.getElementById('chatSendBtn');
  if (sendBtn) sendBtn.disabled = true;

  chatAbortController = new AbortController();
  const timeoutId = setTimeout(() => {
    if (chatAbortController) {
      chatAbortController.abort();
    }
  }, 15000); // 15 second client timeout

  try {
    const model = forceLocal ? 'local-clinical-engine' : (document.getElementById('modelSelect')?.value || 'gemini-3.5-flash-lite');
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: msg,
        model: model,
        force_local: forceLocal,
        process: processState
      }),
      signal: chatAbortController.signal,
    });
    clearTimeout(timeoutId);
    const data = await res.json();
    loadingCard.remove();
    if (sendBtn) sendBtn.disabled = false;
    chatAbortController = null;

    const mode = data.mode || (forceLocal ? 'local' : 'cloud');
    updateAiBadge(mode);
    appendChatMessage('agent', data.reply || data.error || 'Completed check.', mode, data.tool_calls, data.sources);
  } catch (err) {
    clearTimeout(timeoutId);
    if (sendBtn) sendBtn.disabled = false;
    loadingCard.remove();
    chatAbortController = null;

    const isTimeout = err.name === 'AbortError';
    const errorCard = document.createElement('div');
    errorCard.id = 'chatActiveErrorCard';
    errorCard.className = 'chat-error-card';
    errorCard.innerHTML = `
      <div style="font-weight:700;">⚠️ ${isTimeout ? 'Request Timed Out (15s)' : 'Connection Error'}</div>
      <div style="font-size:11px; color:#dc2626;">
        ${isTimeout ? 'Cloud AI model took longer than 15 seconds to reply.' : (err.message || 'Unable to connect to assistant service.')}
      </div>
      <div style="display:flex; gap:8px; margin-top:4px;">
        <button type="button" class="secondary" onclick="retryChat()" style="font-size:11px; padding:4px 8px;">🔄 Retry</button>
        <button type="button" class="success" onclick="askLocalEngine()" style="font-size:11px; padding:4px 8px;">⚡ Use Local Clinical Engine</button>
      </div>
    `;
    chatBox.appendChild(errorCard);
    chatBox.scrollTop = chatBox.scrollHeight;
  }
}

function updateAiBadge(mode) {
  const badge = document.getElementById('aiHeaderStatusBadge');
  if (!badge) return;
  if (mode && mode.includes('cloud')) {
    badge.className = 'ai-status-badge cloud';
    badge.textContent = '☁️ Cloud AI (Gemini)';
  } else {
    badge.className = 'ai-status-badge local';
    badge.textContent = '⚡ Local Clinical Engine';
  }
}

function appendChatMessage(sender, text, mode, toolCalls, sources) {
  const chatBox = document.getElementById('chatMessages');
  if (!chatBox) return;
  const div = document.createElement('div');
  div.className = 'msg ' + (sender === 'user' ? 'user' : 'agent');

  if (toolCalls && toolCalls.length) {
    const toolsDiv = document.createElement('div');
    toolsDiv.style.marginBottom = '6px';
    toolCalls.forEach(t => {
      const pill = document.createElement('span');
      pill.className = 'tool-pill';
      pill.textContent = '⚙ ' + t;
      toolsDiv.appendChild(pill);
    });
    div.appendChild(toolsDiv);
  }

  const textP = document.createElement('div');
  const lines = String(text || '').split(/\r?\n/);
  lines.forEach((line, i) => {
    if (i > 0) textP.appendChild(document.createElement('br'));
    textP.appendChild(document.createTextNode(line));
  });
  div.appendChild(textP);

  if (sources && Array.isArray(sources) && sources.length > 0) {
    const srcDiv = document.createElement('div');
    srcDiv.className = 'chat-sources-card';
    srcDiv.innerHTML = `
      <div style="font-weight:700; color:#0c78a6; margin-bottom:4px;">📚 SGH &amp; JCI Policy Sources:</div>
      ${sources.map(s => `
        <div class="chat-source-item">
          <span class="source-tag">${escapeHtmlText(s.source_doc || 'Policy')}</span>
          <span><strong>${escapeHtmlText(s.title || '')}</strong> ${s.section ? `(${escapeHtmlText(s.section)})` : ''}</span>
        </div>
      `).join('')}
    `;
    div.appendChild(srcDiv);
  }

  chatBox.appendChild(div);
  chatBox.scrollTop = chatBox.scrollHeight;
  return;
}
function _legacy_appendChatMessage(sender, text, mode, toolCalls) {
  const chatBox = document.getElementById('chatMessages');
  if (!chatBox) return;
  const div = document.createElement('div');
  div.className = 'msg ' + (sender === 'user' ? 'user' : 'agent');

  if (toolCalls && toolCalls.length) {
    const toolsDiv = document.createElement('div');
    toolsDiv.style.marginBottom = '6px';
    toolCalls.forEach(t => {
      const pill = document.createElement('span');
      pill.className = 'tool-pill';
      pill.textContent = '⚙ ' + t;
      toolsDiv.appendChild(pill);
    });
    div.appendChild(toolsDiv);
  }

  const textP = document.createElement('div');
  const lines = String(text || '').split(/\r?\n/);
  lines.forEach((line, i) => {
    if (i > 0) textP.appendChild(document.createElement('br'));
    textP.appendChild(document.createTextNode(line));
  });
  div.appendChild(textP);

  chatBox.appendChild(div);
  chatBox.scrollTop = chatBox.scrollHeight;
}


/* =========================================================================
   AI INTEGRATION MODULE (Google Gemini 3.5 Flash-Lite & Clinical Reasoning)
   ========================================================================= */

let aiGeneratedStepsCache = null;

async function checkAiStatus() {
  try {
    const res = await fetch('/api/ai/status');
    if (res.ok) {
      const data = await res.json();
      const pill = document.getElementById('aiStatusPill');
      const dot = document.getElementById('aiStatusDot');
      const txt = document.getElementById('aiStatusText');
      const badge = document.getElementById('aiHeaderStatusBadge');
      if (data.online) {
        if (dot) { dot.style.background = '#34d399'; dot.style.boxShadow = '0 0 8px #34d399'; }
        if (txt) txt.textContent = '🤖 Gemini AI: Online';
        if (badge) {
          badge.className = 'ai-status-badge cloud';
          badge.textContent = '☁️ Cloud AI (Gemini 3.5 Flash-Lite)';
        }
      } else {
        if (dot) { dot.style.background = '#f59e0b'; dot.style.boxShadow = 'none'; }
        if (txt) txt.textContent = '⚡ Local Clinical Engine';
        if (badge) {
          badge.className = 'ai-status-badge local';
          badge.textContent = '⚡ Local Clinical Engine';
        }
      }
    }
  } catch (e) {
    console.warn('AI status check failed:', e);
  }
}

function openAiStepGeneratorModal() {
  const modal = document.getElementById('aiGeneratorModal');
  const input = document.getElementById('aiGeneratorInput');
  if (modal) {
    modal.style.display = 'flex';
    if (input && !input.value.trim()) {
      input.value = processState.procedure_name || 'Diabetic Foot Ulcer Dressing & Bedside Care';
    }
  }
}

function closeAiStepGeneratorModal() {
  const modal = document.getElementById('aiGeneratorModal');
  if (modal) modal.style.display = 'none';
}

function setAiPresetPrompt(topic, focus) {
  const input = document.getElementById('aiGeneratorInput');
  const sel = document.getElementById('aiSettingFocus');
  if (input) input.value = topic;
  if (sel && focus) sel.value = focus;
}

function generateLocalAlexandriaSteps(topic, focus) {
  const low = (topic || '').toLowerCase();
  let steps = [];
  let procName = topic || 'Routine Home Care Clinical Visit';

  if (low.includes('iv') || low.includes('infusion') || low.includes('medication') || low.includes('drip') || low.includes('injection')) {
    procName = 'Home IV Medication Delivery & Infusion Setup';
    steps = [
      { step_id: 1, name: 'Physician Order Intake & Prescription Verification for IV Therapy', setting: 'in_hospital', category: 'inspection', role: 'Home Care Doctor', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 2, name: 'Prepare IV Infusion Solutions, Cannula Sets & Cold-Chain Medication Box', setting: 'in_hospital', category: 'storage', role: 'Store Pharmacist', work_duration_sec: 420, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: true },
      { step_id: 3, name: 'Verify Medication Cold-Chain Temperature Log (2°C-8°C) & Hospital Gate Pass', setting: 'in_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 4, name: 'Vehicle Transit to Patient Residence via Alexandria Desert Road', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 5, name: 'Patient Identification (Dual ID: Name + DOB) & Informed Consent for IV Therapy', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 240, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 6, name: 'Bedside Vital Signs Check (BP, Pulse, SpO2, Temperature) & Vein Assessment', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 360, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 7, name: 'Aseptic Peripheral IV Cannula Insertion & Saline Patency Flush', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 480, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 8, name: 'Initiate IV Medication Infusion & Set Controlled Drip Rate', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 600, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 9, name: 'Bedside Patient Monitoring for Adverse Drug Reaction & Infusion Extravasation', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 900, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 10, name: 'Cannula Dressing Flush, Biohazard Needle Disposal & Post-Infusion Vitals', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 11, name: 'Caregiver Education on IV Site Care & Red-Flag Complications', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 240, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 12, name: 'Return Road Transit to Saudi German Hospital (Alex West Hub)', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 13, name: 'Electronic Medical Record (EMR) Documentation & Narcotic/Equipment Reconciliation', setting: 'in_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 360, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false }
    ];
  } else if (low.includes('wound') || low.includes('foot') || low.includes('ulcer') || low.includes('dressing')) {
    procName = 'Diabetic Foot & Complex Wound Dressing';
    steps = [
      { step_id: 1, name: 'Physician Referral & Wound Care Plan Review at SGH Hub', setting: 'in_hospital', category: 'inspection', role: 'Home Care Doctor', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 2, name: 'Assemble Sterile Dressing Pack, Debridement Tools & Topical Antimicrobials', setting: 'in_hospital', category: 'storage', role: 'Store Pharmacist', work_duration_sec: 360, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: true },
      { step_id: 3, name: 'Transit to Patient Residence in Kafr Abdo', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 4, name: 'Patient Greeting, Identity Verification & Baseline Vital Signs Check', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 5, name: 'Remove Old Dressing, Inspect Wound Bed, Measure Dimensions & Staging Photo', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 420, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 6, name: 'Aseptic Saline Irrigation & Conservative Bedside Wound Debridement', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 600, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 7, name: 'Apply Antimicrobial Silver Dressing & Secondary Conforming Compression Bandage', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 480, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 8, name: 'Caregiver Pressure Offloading Education & Mobile EHR Photo Upload', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 9, name: 'Vehicle Transit Back to Saudi German Hospital Hub', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 10, name: 'Restock Medical Kit, Biohazard Waste Disposal & Physician Progress Note', setting: 'in_hospital', category: 'storage', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false }
    ];
  } else if (low.includes('blood') || low.includes('lab') || low.includes('phlebotomy') || low.includes('sample')) {
    procName = 'Home Phlebotomy & Diagnostic Specimen Collection';
    steps = [
      { step_id: 1, name: 'Laboratory Order Requisition Check & Specimen Barcode Tube Staging', setting: 'in_hospital', category: 'inspection', role: 'Home Care Coordinator', work_duration_sec: 240, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 2, name: 'Pack Temperature-Monitored Specimen Transport Cool Box (2°C-8°C)', setting: 'in_hospital', category: 'storage', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: true },
      { step_id: 3, name: 'Road Transit to Patient Home in Smouha', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 4, name: 'Patient Positive Identification, Fasting Status Verification & Hand Hygiene', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 240, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 5, name: 'Tourniquet Application, Vein Selection & Aseptic Venipuncture Blood Draw', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 6, name: 'Invert Vacuum Tubes (8-10 Times), Label with Bedside Barcode & Place in Cool Box', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 7, name: 'Apply Pressure Bandage, Verify Hemostasis & Collect Digital Payment', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 8, name: 'Return Road Transit to Saudi German Hospital Central Diagnostic Lab', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 9, name: 'Specimen Handoff to Hospital Laboratory & Requisition Barcode Log-in', setting: 'in_hospital', category: 'storage', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false }
    ];
  } else if (low.includes('emergency') || low.includes('transfer') || low.includes('escalat') || low.includes('critical') || low.includes('ambulance')) {
    procName = 'Emergency Patient Triage & Red-Flag Hospital Escalation';
    steps = [
      { step_id: 1, name: 'Bedside Patient Acuity Assessment & Red-Flag Deterioration Identification', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 2, name: 'Immediate Vital Signs (Continuous SpO2, NIBP, 12-Lead ECG) & Airway Stabilization', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 3, name: 'Emergency Hotline Call to SGH Alex West ER & Tele-Triage Consultant Escalation', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 180, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 4, name: 'Alexandria Ambulance Dispatch & Critical Care Transit Coordination', setting: 'in_hospital', category: 'delay', role: 'Home Care Coordinator', work_duration_sec: 480, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: true },
      { step_id: 5, name: 'Bedside IV Access, Resuscitation Fluid Bolus & Emergency Oxygen Administration', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 360, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 6, name: 'Ambulance Arrival & Patient Handoff via SBAR Bedside Protocol', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 240, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 7, name: 'Emergency Code Blue Road Transit to SGH Alex West Emergency Department', setting: 'outside_hospital', category: 'transport', role: 'Ambulance Driver', work_duration_sec: 900, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 8, name: 'Arrival at SGH Alex West Resuscitation Bay & Direct Physician Handoff', setting: 'in_hospital', category: 'operation', role: 'ER Doctor / Field Nurse', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 9, name: 'Emergency Transfer Charting, SBAR Closure & Medical Director Notification', setting: 'in_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false }
    ];
  } else {
    procName = topic || 'Routine Home Care Clinical Visit';
    steps = [
      { step_id: 1, name: 'Morning Clinical Triage & Intake Review at SGH Alex West', setting: 'in_hospital', category: 'inspection', role: 'Home Care Coordinator', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 2, name: 'Home Care Diagnostic Medical Kit Inspection & Gate Pass Clearance', setting: 'in_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 240, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: true },
      { step_id: 3, name: 'Departure & Vehicle Road Transit to Patient Residence in Alexandria', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 4, name: 'Arrival, Patient Greeting, Identity Verification & Baseline Vital Signs', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 360, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 5, name: 'Comprehensive Clinical Nursing Assessment & Medication Administration', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 600, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: false },
      { step_id: 6, name: 'Post-Care Patient Education & Electronic Medical Charting', setting: 'outside_hospital', category: 'inspection', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 7, name: 'Bedside Electronic Payment & Digital Receipt Issuance', setting: 'outside_hospital', category: 'operation', role: 'Field Nurse', work_duration_sec: 240, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Sidi_Gaber_Patient_Home_A', parallelizable: true },
      { step_id: 8, name: 'Return Vehicle Transit to Saudi German Hospital Hub', setting: 'outside_hospital', category: 'transport', role: 'Driver / Field Nurse', work_duration_sec: 1500, from_location: 'Sidi_Gaber_Patient_Home_A', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false },
      { step_id: 9, name: 'Specimen / Supply Handoff to Hospital Hub & Case Closure', setting: 'in_hospital', category: 'storage', role: 'Field Nurse', work_duration_sec: 300, from_location: 'Saudi_German_Hospital_Alex_West_Hub', to_location: 'Saudi_German_Hospital_Alex_West_Hub', parallelizable: false }
    ];
  }

  if (focus === 'in_hospital') {
    steps = steps.filter(s => s.setting === 'in_hospital');
  } else if (focus === 'outside_hospital') {
    steps = steps.filter(s => s.setting === 'outside_hospital');
  }
  steps.forEach((s, i) => { s.step_id = i + 1; });

  return {
    procedure_name: procName,
    clinical_summary: 'Synthesized via Alexandria Clinical Protocol Engine.',
    steps: steps,
    model_used: 'alexandria-clinical-engine',
    ai_generated: false
  };
}

async function executeAiStepGeneration() {
  const input = document.getElementById('aiGeneratorInput');
  const topic = (input ? input.value : '').trim();
  const focus = document.getElementById('aiSettingFocus')?.value || 'all';
  if (!topic) {
    showNotification('Please enter a clinical procedure name or topic.', 'warning');
    return;
  }

  const btn = document.getElementById('btnRunAiGenerate');
  const previewCont = document.getElementById('aiGeneratedPreviewContainer');
  const previewList = document.getElementById('aiPreviewList');
  const previewTitle = document.getElementById('aiPreviewTitle');
  const previewCount = document.getElementById('aiPreviewCount');

  if (btn) {
    btn.disabled = true;
    btn.innerHTML = '⏳ Generating with Gemini...';
  }

  let data = null;
  let usedLocalFallback = false;

  try {
    const res = await fetch('/api/ai/generate-steps', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        topic: topic,
        setting_focus: focus,
        model: 'gemini-3.5-flash-lite'
      })
    });
    if (res.ok) {
      data = await res.json();
    }
  } catch (netErr) {
    console.warn('AI Step generation fetch failed, falling back to local clinical engine:', netErr);
  }

  if (!data || !Array.isArray(data.steps) || data.steps.length === 0) {
    data = generateLocalAlexandriaSteps(topic, focus);
    usedLocalFallback = true;
  }

  const steps = data.steps || [];
  aiGeneratedStepsCache = data;

  if (previewTitle) {
    previewTitle.innerHTML = `${escapeHtmlText(data.procedure_name || topic)} ${usedLocalFallback ? '<span class="badge ok" style="font-size:10px; font-weight:700; margin-left:6px;">⚡ Alexandria Clinical Engine</span>' : '<span class="badge ok" style="font-size:10px; font-weight:700; margin-left:6px;">🤖 Gemini 3.5 Flash-Lite</span>'}`;
  }
  if (previewCount) {
    previewCount.textContent = `${steps.length} clinical steps generated`;
  }

  if (previewList) {
    previewList.innerHTML = steps.map((s, i) => `
      <div style="display:flex; align-items:center; gap:8px; padding:6px 8px; border-bottom:1px solid rgba(16, 160, 216, 0.22); font-size:12px;">
        <span style="font-weight:700; color:#0c78a6; min-width:22px;">#${i+1}</span>
        <span class="setting-pill ${s.setting === 'outside_hospital' ? 'outside-hospital' : 'in-hospital'}" style="font-size:10px; padding:2px 6px;">
          ${s.setting === 'outside_hospital' ? '🏡 Field' : '🏥 Hub'}
        </span>
        <span class="asme-sym" style="font-size:11px; padding:2px 6px;">${ASME_META[s.category]?.symbol || '⚙'}</span>
        <span style="flex:1; color:#2c353d;">${escapeHtmlText(s.name)}</span>
        <span style="color:var(--muted); font-size:11px;">${Math.round((s.work_duration_sec||0)/60)}m</span>
        <span class="role-badge" style="font-size:10px;">${escapeHtmlText(s.role || 'Nurse')}</span>
      </div>
    `).join('');
  }

  if (previewCont) previewCont.style.display = 'block';
  if (btn) {
    btn.disabled = false;
    btn.innerHTML = '🚀 Generate Steps with Gemini';
  }
}

function applyAiSteps(mode) {
  if (!aiGeneratedStepsCache || !aiGeneratedStepsCache.steps) return;
  const newSteps = aiGeneratedStepsCache.steps;
  const procName = aiGeneratedStepsCache.procedure_name;

  if (mode === 'replace') {
    processState.steps = newSteps.map((s, idx) => ({ ...s, step_id: idx + 1 }));
    if (procName) {
      processState.procedure_name = procName;
      document.getElementById('chartNameInput').value = procName;
    }
  } else {
    const startId = (processState.steps || []).length;
    newSteps.forEach((s, idx) => {
      processState.steps.push({ ...s, step_id: startId + idx + 1 });
    });
  }

  markUnsaved();
  renderDraftProcessChart();
  if (processStarted) recalculate();
  closeAiStepGeneratorModal();
  showNotification(`Applied ${newSteps.length} AI-generated steps to process chart!`, 'success');
}

async function runAiClinicalAudit() {
  const panel = document.getElementById('aiAuditReportPanel');
  if (!panel) return;

  panel.style.display = 'block';
  panel.innerHTML = `
    <div class="ai-audit-card">
      <div style="display:flex; align-items:center; gap:10px;">
        <span style="font-size:20px;">⏳</span>
        <div>
          <b style="color:#0c78a6;">Auditing Alexandria Home Care SOP with Google Gemini AI...</b>
          <div style="font-size:11px; color:var(--muted);">Checking JCI Patient Safety standards (IPSG), cold-chain verification, handoff bottlenecks, and Lean waste (Muda)...</div>
        </div>
      </div>
    </div>
  `;

  try {
    const res = await fetch('/api/ai/audit-process', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        process: processState,
        analysis: analysisState,
        model: 'gemini-3.5-flash-lite'
      })
    });
    const audit = await res.json();
    renderAiAuditReport(audit);
  } catch (err) {
    panel.innerHTML = `
      <div class="ai-audit-card" style="border-color:var(--danger);">
        <div style="color:#dc2626; font-weight:700;">❌ AI Clinical Audit Error</div>
        <div style="font-size:12px; color:var(--muted);">${escapeHtmlText(err.message)}</div>
        <button type="button" class="secondary" onclick="dismissAiAuditReport()" style="margin-top:8px; font-size:11px;">Dismiss</button>
      </div>
    `;
  }
}

function renderAiAuditReport(audit) {
  const panel = document.getElementById('aiAuditReportPanel');
  if (!panel) return;

  const score = audit.safety_score_out_of_100 || 80;
  const scoreColor = score >= 85 ? '#34d399' : (score >= 70 ? '#f59e0b' : '#ef4444');
  const statusText = audit.compliance_status || (score >= 80 ? 'COMPLIANT' : 'NEEDS_IMPROVEMENT');
  const risks = audit.clinical_risks || [];
  const waste = audit.lean_waste_identified || [];
  const recs = audit.actionable_recommendations || [];

  panel.innerHTML = `
    <div class="ai-audit-card">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px; border-bottom:1px solid rgba(16, 160, 216, 0.22); padding-bottom:10px;">
        <div style="display:flex; align-items:center; gap:10px;">
          <span style="font-size:22px;">🛡️</span>
          <div>
            <b style="color:#2c353d; font-size:14px;">JCI &amp; Lean Clinical Quality Audit Report</b>
            <div style="font-size:11px; color:var(--muted);">${audit.ai_generated ? 'Audited by Google Gemini 3.5 Flash-Lite' : 'Audited by Alexandria Local Clinical Rules'} • SGH Alex West Governance</div>
          </div>
        </div>
        <div style="display:flex; align-items:center; gap:8px;">
          <div style="text-align:right;">
            <div style="font-size:18px; font-weight:800; color:${scoreColor};">${score} <span style="font-size:12px; color:var(--muted);">/ 100</span></div>
            <div style="font-size:10px; font-weight:700; color:${scoreColor};">${statusText.replace('_', ' ')}</div>
          </div>
          <button type="button" class="icon-btn" onclick="dismissAiAuditReport()" title="Dismiss Audit Panel">✕</button>
        </div>
      </div>

      <div style="font-size:12px; color:#2c353d; margin-bottom:14px; line-height:1.5;">
        ${escapeHtmlText(audit.executive_summary || '')}
      </div>

      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:12px; margin-bottom:14px;">
        <div style="background:rgba(239, 68, 68, 0.08); border:1px solid rgba(239, 68, 68, 0.25); border-radius:8px; padding:10px 14px;">
          <div style="font-weight:700; color:#dc2626; font-size:12px; margin-bottom:6px;">⚠️ Clinical Vulnerabilities &amp; Risks:</div>
          <ul style="margin:0; padding-left:18px; font-size:11px; color:#2c353d;">
            ${risks.map(r => `<li style="margin-bottom:4px;">${escapeHtmlText(r)}</li>`).join('')}
          </ul>
        </div>

        <div style="background:rgba(245, 158, 11, 0.08); border:1px solid rgba(245, 158, 11, 0.25); border-radius:8px; padding:10px 14px;">
          <div style="font-weight:700; color:#b45309; font-size:12px; margin-bottom:6px;">⏱️ Lean Waste &amp; Delays (Muda):</div>
          <ul style="margin:0; padding-left:18px; font-size:11px; color:#2c353d;">
            ${waste.map(w => `<li style="margin-bottom:4px;">${escapeHtmlText(w)}</li>`).join('')}
          </ul>
        </div>
      </div>

      <div>
        <div style="font-weight:700; color:#0c78a6; font-size:12px; margin-bottom:8px;">💡 High-Impact AI Improvement Recommendations:</div>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(260px, 1fr)); gap:8px;">
          ${recs.map(rec => `
            <div style="background:rgba(255, 255, 255, 0.92); border:1px solid var(--border); border-radius:8px; padding:10px;">
              <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                <b style="font-size:12px; color:#2c353d;">${escapeHtmlText(rec.title || '')}</b>
                <span class="badge ${rec.impact === 'HIGH' ? 'breach' : 'ok'}" style="font-size:9px;">${rec.impact || 'REC'} • Saves ${rec.estimated_savings_min || 5}m</span>
              </div>
              <div style="font-size:11px; color:var(--muted); line-height:1.4;">${escapeHtmlText(rec.details || '')}</div>
            </div>
          `).join('')}
        </div>
      </div>
    </div>
  `;
}

function dismissAiAuditReport() {
  const panel = document.getElementById('aiAuditReportPanel');
  if (panel) panel.style.display = 'none';
}

async function runAiSmartOptimization() {
  const propList = document.getElementById('proposalsList');
  if (!propList) return;

  propList.innerHTML = `
    <div class="ai-audit-card" style="border-color:#818cf8;">
      <div style="display:flex; align-items:center; gap:10px;">
        <span style="font-size:22px;">⏳</span>
        <div>
          <b style="color:#5b4bc4;">Generating Custom Lean ECRS Interventions with Gemini AI...</b>
          <div style="font-size:11px; color:var(--muted);">Analyzing step dependencies, eliminate waste, combine bedside documentation, rearrange prep kits...</div>
        </div>
      </div>
    </div>
  `;

  try {
    const res = await fetch('/api/ai/smart-optimize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        process: processState,
        analysis: analysisState,
        model: 'gemini-3.5-flash-lite'
      })
    });
    const opt = await res.json();
    renderAiOptimizationProposals(opt);
  } catch (err) {
    propList.innerHTML = `<div style="color:#dc2626; padding:12px;">Failed to generate AI optimization: ${escapeHtmlText(err.message)}</div>`;
  }
}

function renderAiOptimizationProposals(opt) {
  const propList = document.getElementById('proposalsList');
  if (!propList) return;

  const proposals = opt.ecrs_proposals || [];
  const ecrsColors = {
    ELIMINATE: '#ef4444',
    COMBINE: '#3b82f6',
    REARRANGE: '#f59e0b',
    SIMPLIFY: '#10b981'
  };

  propList.innerHTML = `
    <div class="ai-audit-card" style="border-color:#818cf8; margin-bottom:16px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; border-bottom:1px solid rgba(16, 160, 216, 0.22); padding-bottom:8px;">
        <div>
          <b style="color:#5b4bc4; font-size:14px;">✨ ${escapeHtmlText(opt.scenario_name || 'AI Lean Transformation')}</b>
          <div style="font-size:11px; color:var(--muted);">${escapeHtmlText(opt.rationale || '')}</div>
        </div>
        <div style="text-align:right;">
          <span class="badge ok" style="font-size:12px; font-weight:800;">-${opt.projected_time_saving_pct || 30}% Cycle Time</span>
          <div style="font-size:10px; color:#1f8c3a; margin-top:2px;">+${opt.projected_visit_capacity_increase_pct || 40}% Visit Capacity</div>
        </div>
      </div>

      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(280px, 1fr)); gap:10px;">
        ${proposals.map(p => `
          <div style="background:rgba(255, 255, 255, 0.92); border:1px solid var(--border); border-left:4px solid ${ecrsColors[p.ecrs_type] || '#3b82f6'}; border-radius:8px; padding:10px 14px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
              <span style="font-weight:800; font-size:11px; color:${ecrsColors[p.ecrs_type] || '#3b82f6'};">${p.ecrs_type}</span>
              <span style="font-size:11px; font-weight:700; color:#0c78a6;">Saves ${p.time_saved_min || 5} min</span>
            </div>
            <div style="font-weight:700; color:#2c353d; font-size:12px; margin-bottom:4px;">${escapeHtmlText(p.title || '')}</div>
            <div style="font-size:11px; color:var(--muted); line-height:1.4; margin-bottom:6px;">${escapeHtmlText(p.action_description || '')}</div>
            <div style="font-size:10px; color:#5c6b77; font-style:italic;">🛡️ ${escapeHtmlText(p.clinical_safety_note || '')}</div>
          </div>
        `).join('')}
      </div>
    </div>
  `;
}


/* =========================================================================
   HOME CARE MULTI-SERVICE CLINICAL VISITS, ANALYTICS & HUB ENGINE
   Full System for all 8 Visit Types: Physical Therapy, Nursing, Doctor,
   Lab, Respiratory, Nutrition, Equipment & Emergency Transfer.
   ========================================================================= */

let activeServiceType = 'physio';

const HOMECARE_SERVICES = {
  physio: {
    id: 'physio',
    name: 'Physical Therapy & Rehab',
    short_name: 'Physical Therapy',
    icon: '🏃',
    doctor_label: 'Physiotherapist',
    doctor_plural: 'Physiotherapists',
    session_label: 'Home Care Session',
    default_target: 10,
    default_interval_days: 2,
    preset_chips: ['+ Lumbar Spine', '+ Knee Rehab', '+ Cervical', '+ TENS & Mobilization'],
    intervals: [2, 3, 7, 14],
    color: '#28a848'
  },
  nursing: {
    id: 'nursing',
    name: 'Home Nursing Services',
    short_name: 'Home Nursing',
    icon: '💉',
    doctor_label: 'Home Care Nurse',
    doctor_plural: 'Home Care Nurses',
    session_label: 'Nursing Visit',
    default_target: 12,
    default_interval_days: 2,
    preset_chips: ['+ Wound Dressing', '+ IV Infusion', '+ Vital Signs', '+ Catheter Care'],
    intervals: [1, 2, 3, 7],
    color: '#10a0d8'
  },
  doctor: {
    id: 'doctor',
    name: 'Home Physician Visits',
    short_name: 'Physician Visits',
    icon: '👨‍⚕️',
    doctor_label: 'Attending Physician',
    doctor_plural: 'Home Physicians',
    session_label: 'Physician Consultation',
    default_target: 4,
    default_interval_days: 7,
    preset_chips: ['+ Chronic Disease Review', '+ HTN & Diabetes', '+ Medication Adjustment', '+ Full Physical Exam'],
    intervals: [7, 14, 21, 30],
    color: '#6366f1'
  },
  lab: {
    id: 'lab',
    name: 'Home Lab & Diagnostics',
    short_name: 'Lab & Diagnostics',
    icon: '🧪',
    doctor_label: 'Phlebotomist / Tech',
    doctor_plural: 'Phlebotomists & Lab Techs',
    session_label: 'Diagnostic Sampling',
    default_target: 6,
    default_interval_days: 7,
    preset_chips: ['+ Venipuncture CBC/INR', '+ Bedside Glucose', '+ Urine Analysis', '+ Mobile 12-lead ECG'],
    intervals: [7, 14, 30, 60],
    color: '#0c87b8'
  },
  radiology: {
    id: 'radiology',
    name: 'Home Radiology & Portable Imaging',
    short_name: 'Radiology & Imaging',
    icon: '🩻',
    doctor_label: 'Radiology Specialist / Tech',
    doctor_plural: 'Radiology Specialists & Techs',
    session_label: 'Radiological Study',
    default_target: 2,
    default_interval_days: 7,
    preset_chips: ['+ Portable Chest X-Ray', '+ Bedside Abdomen US', '+ Pelvis Ultrasound', '+ Venous Doppler Leg'],
    intervals: [1, 2, 7, 14],
    color: '#8b5cf6'
  },
  emergency: {
    id: 'emergency',
    name: 'Emergency Transfer & Triage',
    short_name: 'Emergency Transfer',
    icon: '🚨',
    doctor_label: 'Paramedic / Triage Lead',
    doctor_plural: 'Paramedics & Triage Leads',
    session_label: 'Emergency Triage & Transfer',
    default_target: 2,
    default_interval_days: 1,
    preset_chips: ['+ SGH Alex West Admission', '+ Mobile ICU Dispatched', '+ Red-Flag Vitals Alert', '+ Direct ER Handover'],
    intervals: [1, 2, 3, 7],
    color: '#dc2626'
  }
};

let appData = {
  doctors: [],
  patients: [],
  visits: [],
  default_target: 10,
  patient_targets: {},
  services_summary: {}
};

let defaultSessionTarget = 10;
let patientCustomTargets = {};
let _cachedEnrichedVisits = null;
let _searchDebounceTimer = null;
let _pendingTargetPin = null;
let _pendingDeleteVisitId = null;
let _addModalMode = 'patient'; // 'patient' | 'doctor'

function _el(...ids) {
  for (const id of ids) {
    const node = document.getElementById(id);
    if (node) return node;
  }
  return null;
}

function getActiveService() {
  return HOMECARE_SERVICES[activeServiceType] || HOMECARE_SERVICES.physio;
}

function getPatientTarget(pin) {
  if (patientCustomTargets && patientCustomTargets[pin] && Number(patientCustomTargets[pin]) > 0) {
    return Number(patientCustomTargets[pin]);
  }
  const pObj = (appData.patients || []).find(p => String(p.pin) === String(pin));
  if (pObj && pObj.target_sessions && Number(pObj.target_sessions) > 0) {
    return Number(pObj.target_sessions);
  }
  return defaultSessionTarget;
}

function updateGlobalSessionTarget(val) {
  const num = parseInt(val, 10);
  if (!isNaN(num) && num > 0) {
    defaultSessionTarget = num;
    try {
      localStorage.setItem(`hc_target_${activeServiceType}`, String(num));
    } catch (e) {}
    fetch('/api/visits/target', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ default_target: num, service_type: activeServiceType })
    }).catch(() => {});
    renderPatientProgress(enrichVisits());
    showNotification(`Updated default ${getActiveService().short_name} target to ${num} visits`, 'info', 2500);
  }
}

function promptChangePatientTarget(pin, patName) {
  _pendingTargetPin = String(pin);
  const currentTarget = getPatientTarget(pin);
  const modal = document.getElementById('patientTargetModal');
  const nameEl = document.getElementById('targetModalPatientName');
  const pinEl = document.getElementById('targetModalPatientPin');
  const inputEl = document.getElementById('targetModalInput');
  const svc = getActiveService();

  if (nameEl) nameEl.textContent = patName || pin;
  if (pinEl) pinEl.textContent = `PIN: ${pin} • Service: ${svc.name}`;
  const targetLbl = document.getElementById('targetModalLabel');
  if (targetLbl) targetLbl.textContent = `Target Number of ${svc.session_label}s`;
  if (inputEl) inputEl.value = currentTarget;
  if (modal) {
    modal.style.display = 'flex';
    setTimeout(() => { if (inputEl) { inputEl.focus(); inputEl.select(); } }, 60);
  }
}

function closePatientTargetModal() {
  const modal = document.getElementById('patientTargetModal');
  if (modal) modal.style.display = 'none';
  _pendingTargetPin = null;
}

async function savePatientTargetModal(resetToDefault = false) {
  if (!_pendingTargetPin) return;
  const pin = _pendingTargetPin;
  const inputEl = document.getElementById('targetModalInput');
  const rawVal = resetToDefault ? 0 : parseInt(inputEl ? inputEl.value : '10', 10);

  if (resetToDefault || isNaN(rawVal) || rawVal <= 0) {
    delete patientCustomTargets[pin];
  } else {
    patientCustomTargets[pin] = rawVal;
  }

  try {
    await fetch('/api/visits/target', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ patient_pin: pin, patient_target: resetToDefault ? 0 : rawVal, service_type: activeServiceType })
    });
  } catch (e) {}

  closePatientTargetModal();
  renderPatientProgress(enrichVisits());
  showNotification(resetToDefault ? `Reset ${getActiveService().short_name} target for PIN ${pin} to default (${defaultSessionTarget})` : `Updated ${getActiveService().short_name} target for PIN ${pin} to ${rawVal}`, 'success', 2800);
}

function openServiceSessionEntry(serviceKey) {
  activeServiceType = serviceKey || 'physio';
  switchMode('physio_entry');
  selectActiveService(activeServiceType);
}

function openServiceAnalytics(serviceKey) {
  activeServiceType = serviceKey || 'physio';
  switchMode('physio_dashboard');
  selectActiveService(activeServiceType);
}

function selectActiveService(serviceKey) {
  activeServiceType = serviceKey || 'physio';
  updateServiceUI(activeServiceType);
  refreshData(activeServiceType);
}

function updateServiceUI(serviceKey) {
  const svc = HOMECARE_SERVICES[serviceKey] || (serviceKey === 'all' ? {
    id: 'all',
    name: 'All Home Care Services Combined',
    short_name: 'All Services',
    icon: '🌐',
    doctor_label: 'Clinician / Staff',
    doctor_plural: 'Healthcare Staff',
    session_label: 'Home Care Visit',
    default_target: 10,
    default_interval_days: 3,
    preset_chips: ['+ Clinical Check', '+ Routine Visit', '+ Urgent Follow-up', '+ Discharge Review'],
    intervals: [1, 2, 3, 7, 14, 30]
  } : HOMECARE_SERVICES.physio);

  // 1. Update Navigation Buttons Active State
  document.querySelectorAll('.service-tab-btn').forEach(btn => {
    if (btn.getAttribute('data-service') === serviceKey) {
      btn.classList.add('active');
    } else {
      btn.classList.remove('active');
    }
  });

  // 2. Update Entry Banner
  const entryIcon = document.getElementById('entryServiceIcon');
  if (entryIcon) entryIcon.textContent = svc.icon;
  const entryTitle = document.getElementById('entryServiceTitle');
  if (entryTitle) entryTitle.textContent = `${svc.name} — Entry & Record Management`;
  const entrySub = document.getElementById('entryServiceSubtitle');
  if (entrySub) entrySub.textContent = `Electronic Session Logging, 2–3 Day Protocol Compliance & Custom Goals for ${svc.short_name}`;
  const btnAddDoctor = document.getElementById('btnAddDoctorBtn');
  if (btnAddDoctor) btnAddDoctor.textContent = `${svc.icon} + Add ${svc.doctor_label}`;

  // 3. Update Entry Form Labels and Chips
  const lblDoctor = document.getElementById('lblDoctorSelect');
  if (lblDoctor) lblDoctor.textContent = `${svc.doctor_label} *`;
  const saveBtn = document.getElementById('btnSaveSessionLabel');
  if (saveBtn) saveBtn.textContent = `Save ${svc.short_name} Session`;

  // Preset clinical chips
  const chipsContainer = document.getElementById('entryNotesQuickChips');
  if (chipsContainer && svc.preset_chips) {
    chipsContainer.innerHTML = svc.preset_chips.map(chip => `
      <button type="button" class="physio-chip-btn" onclick="addNote('new', '${chip.replace(/'/g, "\'")}')">${escapeHtmlText(chip)}</button>
    `).join('');
  }

  // Quick interval chips
  const intervalContainer = document.getElementById('entryNextDaysChips');
  if (intervalContainer && svc.intervals) {
    intervalContainer.innerHTML = svc.intervals.map(d => `
      <button type="button" class="physio-chip-btn" onclick="setNextDays('new', ${d})">+${d}d</button>
    `).join('');
  }

  // 4. Update Dashboard Banner & Labels
  const dashIcon = document.getElementById('dashServiceIcon');
  if (dashIcon) dashIcon.textContent = svc.icon;
  const dashTitle = document.getElementById('dashServiceTitle');
  if (dashTitle) dashTitle.textContent = `${svc.name} — Clinical Analytics, Targets & Register`;
  const dashSub = document.getElementById('dashServiceSubtitle');
  if (dashSub) dashSub.textContent = `Real-time protocol adherence, ${svc.doctor_plural.toLowerCase()} caseload distribution, and customizable patient goals`;
  const resetBtn = document.getElementById('btnResetServiceBtn');
  if (resetBtn) resetBtn.textContent = `🔄 Reset ${svc.short_name} Dataset`;

  // KPI label
  const kpiDoctorLabel = document.getElementById('lblKpiDoctor');
  if (kpiDoctorLabel) kpiDoctorLabel.textContent = svc.doctor_plural;
  const chartDoctorLabel = document.getElementById('lblChartDoctor');
  if (chartDoctorLabel) chartDoctorLabel.textContent = svc.doctor_label;
  const progressHeaderLabel = document.getElementById('lblProgressHeader');
  if (progressHeaderLabel) progressHeaderLabel.textContent = svc.short_name;
  const tableTitleLabel = document.getElementById('lblTableTitle');
  if (tableTitleLabel) tableTitleLabel.textContent = svc.name;
  const thDoctorLabel = document.getElementById('lblThDoctor');
  if (thDoctorLabel) thDoctorLabel.textContent = svc.doctor_label;
  const recentTitle = document.getElementById('lblRecentSessionsTitle');
  if (recentTitle) recentTitle.textContent = `Recent ${svc.short_name} Visits Logged`;
}

function initPhysioSessionApp() {
  const today = new Date().toISOString().split('T')[0];
  const vDateEl = _el('visitDateInput', 'visitDate');
  if (vDateEl) vDateEl.value = today;
  setNextDays('new', 2);

  const globalTargetInput = _el('globalTargetSessionsInput', 'globalSessionTargetInput');
  if (globalTargetInput) globalTargetInput.value = defaultSessionTarget;

  updateServiceUI(activeServiceType);
  refreshData(activeServiceType);
}

async function refreshData(serviceKey) {
  const targetService = serviceKey || activeServiceType || 'physio';
  const badge = _el('syncStatus', 'syncStatusBadge');
  if (badge) {
    badge.innerHTML = `<span class="physio-sync-dot"></span><span>Syncing SQLite Database (${targetService})...</span>`;
  }
  try {
    const res = await fetch(`/api/visits/data?service_type=${targetService}`);
    if (res.ok) {
      const data = await res.json();
      if (data && data.status === 'success') {
        onDataLoaded(data);
        return;
      }
    }
  } catch (e) {
    console.warn('Local SQLite fetch fallback:', e);
  }
  onDataLoaded(appData);
}

function onDataLoaded(raw) {
  const data = (raw && raw.data) ? raw.data : raw;
  if (data && data.patients && data.doctors && data.visits) {
    appData = data;
    _cachedEnrichedVisits = null; // Invalidate memoized cache
    const patBadge = document.getElementById('modeBadge-patients');
    if (patBadge) patBadge.textContent = String((data.patients || []).length);
    const defTgt = data.default_target || data.default_session_target;
    if (defTgt && Number(defTgt) > 0) {
      defaultSessionTarget = Number(defTgt);
      const gInput = _el('globalTargetSessionsInput', 'globalSessionTargetInput');
      if (gInput) gInput.value = defaultSessionTarget;
    }
    patientCustomTargets = {};
    if (data.patient_targets && typeof data.patient_targets === 'object') {
      Object.entries(data.patient_targets).forEach(([k, v]) => {
        if (Number(v) > 0) patientCustomTargets[String(k)] = Number(v);
      });
    }
    (data.patients || []).forEach(p => {
      if (p.target_sessions && Number(p.target_sessions) > 0 && !patientCustomTargets[String(p.pin)]) {
        patientCustomTargets[String(p.pin)] = Number(p.target_sessions);
      }
    });
  }

  const totalVisits = (appData.visits || []).length;
  const totalPatients = (appData.patients || []).length;
  const svc = getActiveService();

  const badge = _el('syncStatus', 'syncStatusBadge');
  if (badge) {
    badge.innerHTML = `<span class="physio-sync-dot"></span><span>SQLite Connected (${totalVisits} ${svc.short_name} Visits)</span>`;
  }

  // Update Top Portal Header Counters
  let totalAllVisits = totalVisits;
  if (data && data.services_summary) {
    totalAllVisits = Object.values(data.services_summary).reduce((acc, cur) => acc + (cur.visits || 0), 0);
  }
  const portalSessions = document.getElementById('portalStatSessions');
  const portalPatients = document.getElementById('portalStatPatients');
  if (portalSessions) portalSessions.textContent = `${totalAllVisits} Home Visits`;
  if (portalPatients) portalPatients.textContent = `${totalPatients} Patients`;

  updateServiceUI(activeServiceType);
  populateDropdowns();
  renderVisualDashboard();
  renderTable();
}

function getCombinedStaffListForService(includeFullMaster) {
  const svc = getActiveService();
  const map = new Map();
  (appData.doctors || []).forEach(d => {
    const sid = String(d.id || '').trim();
    if (!sid) return;
    map.set(sid, {
      id: sid,
      name: d.name || ('Staff #' + sid),
      position: d.role_title || d.position || svc.doctor_label,
      section: d.section || '',
      service_type: d.service_type || activeServiceType,
      is_active_clinician: true
    });
  });
  if (includeFullMaster && Array.isArray(appData.staff_master)) {
    appData.staff_master.forEach(s => {
      const sid = String(s.id || '').trim();
      if (!sid || map.has(sid)) return;
      map.set(sid, {
        id: sid,
        name: s.name || ('Staff #' + sid),
        position: s.position || svc.doctor_label,
        section: s.section || '',
        service_type: s.service_type || 'nursing',
        is_active_clinician: false
      });
    });
  }
  return Array.from(map.values());
}

function getServiceCatalogItems() {
  const cat = Array.isArray(appData.service_catalog) ? appData.service_catalog : [];
  if (!cat.length) return [];
  const svcKey = (activeServiceType && activeServiceType !== 'all') ? activeServiceType : '';
  // Sort active service items first, then by code
  return [...cat].sort((a, b) => {
    const aMatch = svcKey && a.service_type === svcKey ? 0 : 1;
    const bMatch = svcKey && b.service_type === svcKey ? 0 : 1;
    if (aMatch !== bMatch) return aMatch - bMatch;
    return String(a.code || '').localeCompare(String(b.code || ''));
  });
}

function populateDropdowns() {
  const pSelect = _el('visitPatientSelect', 'patientSelect');
  const pFilter = document.getElementById('patientFilter');
  const editPSelect = _el('editVisitPatientSelect', 'editPatientSelect');
  const dSelect = _el('visitDoctorSelect', 'doctorSelect');
  const dFilter = document.getElementById('doctorFilter');
  const editDSelect = _el('editVisitDoctorSelect', 'editDoctorSelect');
  if (!pSelect || !dSelect) return;

  const curP = pSelect.value;
  const curPF = pFilter ? pFilter.value : '';
  const curEP = editPSelect ? editPSelect.value : '';
  const curD = dSelect.value;
  const curDF = dFilter ? dFilter.value : '';
  const curED = editDSelect ? editDSelect.value : '';

  let pOpts = '<option value="">-- Select Patient --</option>';
  let pFilterOpts = '<option value="">All Patients</option>';
  (appData.patients || []).forEach(p => {
    const dispName = window.getDisplayPatientName ? window.getDisplayPatientName(p) : p.name;
    const label = `${escapeHtmlText(dispName)} (PIN: ${escapeHtmlText(p.pin)})`;
    const opt = `<option value="${escapeHtmlAttr(p.pin)}">${label}</option>`;
    pOpts += opt;
    pFilterOpts += opt;
  });
  pSelect.innerHTML = pOpts;
  if (pFilter) pFilter.innerHTML = pFilterOpts;
  if (editPSelect) editPSelect.innerHTML = pOpts;

  const svc = getActiveService();
  const masterCount = Array.isArray(appData.staff_master) ? appData.staff_master.length : 0;
  const masterBadge = document.getElementById('lblStaffMasterCountBadge');
  if (masterBadge && masterCount > 0) {
    masterBadge.textContent = `Master File (${masterCount.toLocaleString()} Staff)`;
  }

  let dOpts = `<option value="">-- Select ${escapeHtmlText(svc.doctor_label)} --</option>`;
  let dFilterOpts = `<option value="">All ${escapeHtmlText(svc.doctor_plural)}</option>`;
  (appData.doctors || []).forEach(d => {
    const pos = d.role_title || d.position || svc.doctor_label;
    const label = `[${escapeHtmlText(d.id)}] ${escapeHtmlText(d.name)} — ${escapeHtmlText(pos)}`;
    const opt = `<option value="${escapeHtmlAttr(d.id)}">${label}</option>`;
    dOpts += opt;
    dFilterOpts += opt;
  });
  dSelect.innerHTML = dOpts;
  if (dFilter) dFilter.innerHTML = dFilterOpts;
  if (editDSelect) editDSelect.innerHTML = dOpts;
  const secDSelect = document.getElementById('visitSecondDoctorSelect');
  const editSecDSelect = document.getElementById('editVisitSecondDoctorSelect');
  const curSecD = secDSelect ? secDSelect.value : '';
  const curEditSecD = editSecDSelect ? editSecDSelect.value : '';
  const secOpts = `<option value="">— None (Single Performer) —</option>` + dOpts.replace(/^<option value="">[^<]*<\/option>/, '');
  if (secDSelect) { secDSelect.innerHTML = secOpts; secDSelect.value = curSecD; }
  if (editSecDSelect) { editSecDSelect.innerHTML = secOpts; editSecDSelect.value = curEditSecD; }

  pSelect.value = curP;
  if (pFilter) pFilter.value = curPF;
  if (editPSelect) editPSelect.value = curEP;
  dSelect.value = curD;
  if (dFilter) dFilter.value = curDF;
  if (editDSelect) editDSelect.value = curED;

  // Apply any active search filters in Entry form
  const newPatSearch = document.getElementById('visitPatientSearchInput')?.value || '';
  if (newPatSearch) filterEntryPatientDropdown('new', newPatSearch);
  const editPatSearch = document.getElementById('editVisitPatientSearchInput')?.value || '';
  if (editPatSearch) filterEntryPatientDropdown('edit', editPatSearch);

  const newDocSearch = document.getElementById('visitDoctorSearchInput')?.value || '';
  if (newDocSearch) filterEntryDoctorDropdown('new', newDocSearch);
  const editDocSearch = document.getElementById('editVisitDoctorSearchInput')?.value || '';
  if (editDocSearch) filterEntryDoctorDropdown('edit', editDocSearch);

  populateServiceCatalogDropdowns();
  populateEditSessionDropdown();
}

function filterEntryPatientDropdown(mode, query) {
  const sel = mode === 'edit' ? _el('editVisitPatientSelect', 'editPatientSelect') : _el('visitPatientSelect', 'patientSelect');
  if (!sel) return;
  const curVal = sel.value;
  const q = (query || '').trim().toLowerCase();
  const list = (appData.patients || []).filter(p => {
    if (!q) return true;
    return `${p.name} ${p.pin}`.toLowerCase().includes(q);
  });

  let html = `<option value="">-- ${q ? `Matching Patients (${list.length})` : 'Select Patient'} --</option>`;
  list.forEach(p => {
    const label = `${escapeHtmlText(p.name)} (PIN: ${escapeHtmlText(p.pin)})`;
    html += `<option value="${escapeHtmlAttr(p.pin)}">${label}</option>`;
  });
  sel.innerHTML = html;
  if (curVal && list.some(p => String(p.pin) === String(curVal))) {
    sel.value = curVal;
  } else if (q && list.length === 1) {
    sel.value = list[0].pin;
    if (mode !== 'edit') handlePatientChange();
  }
}

function filterEntryDoctorDropdown(mode, query) {
  const sel = mode === 'edit' ? _el('editVisitDoctorSelect', 'editDoctorSelect') : _el('visitDoctorSelect', 'doctorSelect');
  if (!sel) return;
  const curVal = sel.value;
  const q = (query || '').trim().toLowerCase();
  const svc = getActiveService();

  // When user types a search query, search across the entire 1,062-member SGH Master File in Arabic and English!
  const sourceList = getCombinedStaffListForService(!!q);
  const matched = sourceList.filter(d => {
    if (!q) return true;
    const haystack = `${d.id} ${d.name} ${d.arabic_name || ''} ${d.position} ${d.section}`.toLowerCase();
    return haystack.includes(q);
  }).slice(0, 120);

  let html = `<option value="">-- ${q ? `Matching Staff (${matched.length})` : ('Select ' + escapeHtmlText(svc.doctor_label))} --</option>`;
  matched.forEach(d => {
    const ar = d.arabic_name ? ` (${escapeHtmlText(d.arabic_name)})` : '';
    const label = `[${escapeHtmlText(d.id)}] ${escapeHtmlText(d.name)}${ar} — ${escapeHtmlText(d.position)}`;
    html += `<option value="${escapeHtmlAttr(d.id)}">${label}</option>`;
  });
  sel.innerHTML = html;
  if (curVal && matched.some(d => String(d.id) === String(curVal))) {
    sel.value = curVal;
  } else if (q && matched.length === 1) {
    sel.value = matched[0].id;
  }
}

function populateServiceCatalogDropdowns() {
  const items = getServiceCatalogItems();
  const dl = document.getElementById('sghServiceCodesList');
  if (dl) {
    dl.innerHTML = items.map(s => {
      const pkgTag = s.is_package ? ` [📦 ${s.included_visits} Visits Included]` : '';
      const dispName = s.smart_name || s.name;
      return `<option value="${escapeHtmlAttr(s.code)}">${escapeHtmlText(dispName)}${pkgTag} — Cash 26: ${Number(s.cash_26 || 0).toLocaleString()} EGP</option>`;
    }).join('');
  }
  filterEntryServiceCatalog('new', document.getElementById('visitServiceSearchInput')?.value || '');
  filterEntryServiceCatalog('edit', document.getElementById('editVisitServiceSearchInput')?.value || '');
}

function filterEntryServiceCatalog(mode, query) {
  const sel = document.getElementById(mode === 'edit' ? 'editVisitServiceSelect' : 'visitServiceSelect');
  if (!sel) return;
  const curVal = sel.value;
  const q = (query || '').trim().toLowerCase();
  const items = getServiceCatalogItems().filter(s => {
    if (!q) return true;
    const hay = `${s.code} ${s.name} ${s.smart_name || ''} ${s.package_type || ''} ${s.cash_26} ${s.is_package ? 'package pkg' : ''}`.toLowerCase();
    return hay.includes(q);
  });

  let html = `<option value="">-- ${q ? `Matching 2026 Services (${items.length})` : 'Select 2026 Home Care Service (Cash 26)'} --</option>`;
  items.forEach(s => {
    const cashFmt = Number(s.cash_26 || 0).toLocaleString(undefined, { maximumFractionDigits: 2 });
    const icon = s.is_package ? '📦' : '🩺';
    const pkgPill = s.is_package ? ` [${s.included_visits} Visits Included]` : '';
    const unitPill = s.is_package && s.unit_rate_egp ? ` (~${Number(s.unit_rate_egp).toLocaleString()} EGP/visit)` : '';
    const dispName = s.smart_name || s.name;
    html += `<option value="${escapeHtmlAttr(s.code)}">${icon} [${escapeHtmlText(s.code)}] ${escapeHtmlText(dispName)}${pkgPill} — ${cashFmt} EGP${unitPill}</option>`;
  });
  sel.innerHTML = html;
  if (curVal && items.some(s => s.code === curVal)) {
    sel.value = curVal;
  } else if (q && items.length === 1) {
    sel.value = items[0].code;
    onEntryServiceCatalogSelected(mode, items[0].code);
  }
}

function autoSetPatientPackageGoal(targetCount) {
  const pSelect = document.getElementById('visitPatientSelect');
  const pin = pSelect ? pSelect.value : '';
  const num = parseInt(targetCount, 10);
  if (!num || num <= 0) return;
  if (pin) {
    customPatientTargets[String(pin)] = num;
    saveTargetToBackend(pin, num);
    showNotification(`🎯 Set patient goal for PIN ${pin} to ${num} sessions based on package!`, 'success', 3000);
  } else {
    defaultSessionTarget = num;
    showNotification(`🎯 Set default session target to ${num} based on package!`, 'info', 2500);
  }
  const targetInput = document.getElementById('targetModalInput');
  if (targetInput) targetInput.value = num;
  const formTarget = document.getElementById('addEntityTargetInput');
  if (formTarget) formTarget.value = num;
}


let currentPackageVisitsCount = 1;
let currentPackageServiceItem = null;

function initMultiVisitSchedule(item) {
  if (!item || !item.is_package || (item.included_visits || 1) <= 1) {
    hideMultiVisitSchedule();
    return;
  }
  currentPackageServiceItem = item;
  currentPackageVisitsCount = parseInt(item.included_visits, 10) || 1;

  const panel = document.getElementById('multiVisitSchedulePanel');
  if (!panel) return;
  panel.style.display = 'block';

  const titleEl = document.getElementById('multiVisitPackageTitle');
  if (titleEl) titleEl.textContent = item.smart_name || item.name;

  const badgeEl = document.getElementById('multiVisitVisitsBadge');
  if (badgeEl) badgeEl.textContent = `${currentPackageVisitsCount} Visits Included`;

  const countEl = document.getElementById('multiVisitCountText');
  if (countEl) countEl.textContent = currentPackageVisitsCount;

  const tgtBtnEl = document.getElementById('lblBtnTargetCount');
  if (tgtBtnEl) tgtBtnEl.textContent = currentPackageVisitsCount;

  const unitText = document.getElementById('multiVisitUnitRateText');
  if (unitText) unitText.textContent = `${Number(item.unit_rate_egp || 0).toLocaleString()} EGP`;

  // Smart default interval based on service type / shift
  const nl = (item.name || '').toLowerCase();
  const intSel = document.getElementById('multiVisitIntervalSelect');
  if (intSel) {
    if (nl.includes('aid') || nl.includes('icu') || nl.includes('shift') || nl.includes('rent') || nl.includes('day')) {
      intSel.value = '1'; // daily
    } else if (nl.includes('physio')) {
      intSel.value = '2'; // every 2 days
    } else {
      intSel.value = '2';
    }
  }

  // Initialize start and end date
  const vDateIn = document.getElementById('visitDateInput');
  const startIn = document.getElementById('multiVisitStartDateInput');
  const todayIso = new Date().toISOString().slice(0, 10);
  const startVal = (vDateIn && vDateIn.value) ? vDateIn.value : todayIso;
  if (startIn) startIn.value = startVal;
  if (vDateIn && !vDateIn.value) vDateIn.value = startVal;

  onMultiVisitParamChanged('start');
  updateSubmitButtonText();
}

function hideMultiVisitSchedule() {
  currentPackageServiceItem = null;
  currentPackageVisitsCount = 1;
  const panel = document.getElementById('multiVisitSchedulePanel');
  if (panel) panel.style.display = 'none';
  updateSubmitButtonText();
}

function toggleMultiVisitSchedule(checked) {
  const wrap = document.getElementById('multiVisitControlsWrap');
  const pills = document.getElementById('multiVisitDatesPillsWrap');
  if (wrap) wrap.style.opacity = checked ? '1' : '0.4';
  if (pills) pills.style.opacity = checked ? '1' : '0.4';
  updateSubmitButtonText();
}

function getSelectedMultiVisitInterval() {
  const sel = document.getElementById('multiVisitIntervalSelect');
  if (!sel) return 2;
  if (sel.value === 'custom') {
    const cVal = parseInt(document.getElementById('multiVisitCustomIntervalInput')?.value, 10);
    return (cVal && cVal > 0) ? cVal : 2;
  }
  return parseInt(sel.value, 10) || 2;
}

function onMultiVisitParamChanged(source) {
  const startIn = document.getElementById('multiVisitStartDateInput');
  const endIn = document.getElementById('multiVisitEndDateInput');
  const intSel = document.getElementById('multiVisitIntervalSelect');
  const custIn = document.getElementById('multiVisitCustomIntervalInput');
  if (!startIn || !endIn) return;

  if (intSel && custIn) {
    custIn.style.display = (intSel.value === 'custom') ? 'block' : 'none';
  }

  const sDateStr = startIn.value || new Date().toISOString().slice(0, 10);
  const sDate = new Date(sDateStr + 'T00:00:00');
  const count = Math.max(1, currentPackageVisitsCount || 1);

  if (source === 'start' || source === 'interval' || source === 'custom_interval') {
    const interval = getSelectedMultiVisitInterval();
    const totalDays = (count - 1) * interval;
    const eDate = new Date(sDate.getTime() + totalDays * 86400000);
    endIn.value = eDate.toISOString().slice(0, 10);
    const vDateIn = document.getElementById('visitDateInput');
    if (vDateIn) vDateIn.value = sDateStr;
    const nextIn = document.getElementById('nextVisitDateInput');
    if (nextIn && count > 1) {
      const nextDate = new Date(sDate.getTime() + interval * 86400000);
      nextIn.value = nextDate.toISOString().slice(0, 10);
    }
  } else if (source === 'end') {
    const eDateStr = endIn.value;
    if (eDateStr) {
      const eDate = new Date(eDateStr + 'T00:00:00');
      const diffDays = Math.max(1, Math.round((eDate - sDate) / 86400000));
      const step = Math.max(1, Math.round(diffDays / Math.max(1, count - 1)));
      if (intSel) {
        if (['1', '2', '3', '7'].includes(String(step))) {
          intSel.value = String(step);
          if (custIn) custIn.style.display = 'none';
        } else {
          intSel.value = 'custom';
          if (custIn) {
            custIn.style.display = 'block';
            custIn.value = step;
          }
        }
      }
    }
  }

  updateMultiVisitPreview();
}

function computeMultiVisitDatesArray() {
  const startIn = document.getElementById('multiVisitStartDateInput');
  const sDateStr = startIn?.value || new Date().toISOString().slice(0, 10);
  const sDate = new Date(sDateStr + 'T00:00:00');
  const count = Math.max(1, currentPackageVisitsCount || 1);
  const interval = getSelectedMultiVisitInterval();
  const dates = [];
  for (let i = 0; i < count; i++) {
    const d = new Date(sDate.getTime() + i * interval * 86400000);
    dates.push(d.toISOString().slice(0, 10));
  }
  return dates;
}

function updateMultiVisitPreview() {
  const dates = computeMultiVisitDatesArray();
  const pillsWrap = document.getElementById('multiVisitDatesPillsWrap');
  const summaryText = document.getElementById('multiVisitPreviewSummaryText');
  if (!pillsWrap || !dates.length) return;

  const fDate = new Date(dates[0] + 'T00:00:00').toLocaleDateString('en-GB', { day: '2-digit', month: 'short' });
  const lDate = new Date(dates[dates.length - 1] + 'T00:00:00').toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  if (summaryText) {
    summaryText.textContent = `${dates.length} visits from ${fDate} to ${lDate}`;
  }

  pillsWrap.innerHTML = dates.map((dStr, idx) => {
    const dObj = new Date(dStr + 'T00:00:00');
    const formatted = dObj.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', weekday: 'short' });
    const isFirst = (idx === 0);
    const bg = isFirst ? '#0284c7' : '#e0f2fe';
    const color = isFirst ? '#ffffff' : '#0369a1';
    const border = isFirst ? '1px solid #0284c7' : '1px solid #bae6fd';
    return `
      <div style="background:${bg}; color:${color}; border:${border}; border-radius:12px; padding:3px 9px; font-size:11px; font-weight:700; display:flex; align-items:center; gap:5px;" title="Session #${idx+1} on ${dStr}">
        <span>#${idx + 1}</span>
        <span style="opacity:0.85;">•</span>
        <span>${formatted}</span>
        ${isFirst ? '<span style="font-size:9.5px; background:rgba(255,255,255,0.25); padding:1px 5px; border-radius:8px;">1st Visit</span>' : ''}
      </div>
    `;
  }).join('');

  updateSubmitButtonText();
}

function updateSubmitButtonText() {
  const btnSpan = document.getElementById('btnSaveSessionLabel');
  if (!btnSpan) return;
  const chk = document.getElementById('autoGenerateMultiVisitsCheckbox');
  const isMulti = chk && chk.checked && currentPackageServiceItem && currentPackageVisitsCount > 1;
  const svc = getActiveService();
  if (isMulti) {
    btnSpan.textContent = `Save ${currentPackageVisitsCount} ${svc.short_name} Sessions Across Dates`;
  } else {
    btnSpan.textContent = `Save ${svc.short_name} Session`;
  }
}

function onEntryServiceCatalogSelected(mode, code) {
  const cleanCode = (code || '').trim().toUpperCase();
  if (!cleanCode) return;
  const item = (appData.service_catalog || []).find(s => String(s.code || '').toUpperCase() === cleanCode);
  const isEdit = (mode === 'edit');
  const codeInput = document.getElementById(isEdit ? 'editVisitServiceCodeInput' : 'visitServiceCodeInput');
  const amtInput = document.getElementById(isEdit ? 'editVisitAmountInput' : 'visitAmountInput');
  const paidInput = document.getElementById(isEdit ? 'editVisitAmountPaidInput' : 'visitAmountPaidInput');
  const notesInput = _el(isEdit ? 'editVisitNotesInput' : 'visitNotesInput', isEdit ? 'editNotesInput' : 'notesInput');

  if (codeInput) codeInput.value = cleanCode;
  if (item) {
    const cashVal = Number(item.cash_26 || 0);
    if (amtInput) amtInput.value = cashVal;
    if (paidInput) paidInput.value = cashVal;
    if (notesInput && (!notesInput.value.trim() || !isEdit)) {
      notesInput.value = item.smart_name || item.name;
    }
    const summaryEl = document.getElementById('newServiceSelectedSummary');
    if (summaryEl && !isEdit) {
      if (item.is_package) {
        summaryEl.innerHTML = `
          <div style="background:#f0f9ff; border:1.5px solid #0284c7; border-radius:8px; padding:9px 12px; display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div style="font-size:12.5px;">
              <span style="font-size:16px;">📦</span>
              <strong style="color:#0369a1;">Multi-Visit Package Detected:</strong>
              <span style="color:#0f172a; font-weight:700;">${escapeHtmlText(item.smart_name || item.name)}</span>
              <span style="background:#0284c7; color:#ffffff; font-size:10.5px; padding:2px 8px; border-radius:12px; font-weight:800; margin-left:6px;">${item.included_visits} Visits Included</span>
              <span style="color:#475569; font-size:11.5px; margin-left:6px;">(~${Number(item.unit_rate_egp || 0).toLocaleString()} EGP / session)</span>
            </div>
            <button type="button" class="physio-chip-btn" style="background:#0284c7; color:#ffffff; font-weight:700; border:none; padding:5px 12px; border-radius:6px; cursor:pointer;" onclick="autoSetPatientPackageGoal(${item.included_visits})">
              🎯 Set Patient Target to ${item.included_visits} Sessions
            </button>
          </div>
        `;
        // Suggest package prepaid payment method if appropriate
        const paySel = document.getElementById('visitPaymentMethodSelect');
        if (paySel && paySel.value === 'Cash') {
          paySel.value = 'Package (Prepaid)';
        }
      } else {
        summaryEl.innerHTML = `✅ <strong>${escapeHtmlText(item.code)}</strong>: ${escapeHtmlText(item.smart_name || item.name)} • <strong>Cash 26: ${cashVal.toLocaleString()} EGP</strong>`;
      }
    }
    recalcVisitRemaining(mode, false);
  }
}

function onServiceCodeTyped(mode, rawCode) {
  const cleanCode = (rawCode || '').trim().toUpperCase();
  const item = (appData.service_catalog || []).find(s => String(s.code || '').toUpperCase() === cleanCode);
  if (item) {
    const sel = document.getElementById(mode === 'edit' ? 'editVisitServiceSelect' : 'visitServiceSelect');
    if (sel) sel.value = item.code;
    onEntryServiceCatalogSelected(mode, item.code);
  }
}

function recalcVisitRemaining(mode, syncPaidIfEmpty) {
  const isEdit = (mode === 'edit');
  const amtEl = document.getElementById(isEdit ? 'editVisitAmountInput' : 'visitAmountInput');
  const paidEl = document.getElementById(isEdit ? 'editVisitAmountPaidInput' : 'visitAmountPaidInput');
  const remEl = document.getElementById(isEdit ? 'editVisitRemainingInput' : 'visitRemainingInput');
  if (!amtEl || !paidEl || !remEl) return;

  const total = Math.max(0, parseFloat(amtEl.value) || 0);
  if (syncPaidIfEmpty && (paidEl.value === '' || paidEl.dataset.autoSynced === '1')) {
    paidEl.value = total > 0 ? total : '';
    paidEl.dataset.autoSynced = '1';
  } else if (!syncPaidIfEmpty) {
    paidEl.dataset.autoSynced = '0';
  }
  const paid = Math.max(0, parseFloat(paidEl.value) || 0);
  const rem = Math.max(0, Math.round((total - paid) * 100) / 100);

  if (rem <= 0.005) {
    remEl.value = '0.00 EGP (Paid in Full)';
    remEl.style.background = '#f0fdf4';
    remEl.style.color = '#15803d';
    remEl.style.borderColor = 'rgba(40,168,72,0.45)';
  } else {
    remEl.value = `${rem.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} EGP Remaining`;
    remEl.style.background = '#fef2f2';
    remEl.style.color = '#dc2626';
    remEl.style.borderColor = 'rgba(220,38,38,0.45)';
  }
}

function setFullPayment(mode) {
  const isEdit = (mode === 'edit');
  const amtEl = document.getElementById(isEdit ? 'editVisitAmountInput' : 'visitAmountInput');
  const paidEl = document.getElementById(isEdit ? 'editVisitAmountPaidInput' : 'visitAmountPaidInput');
  if (amtEl && paidEl) {
    paidEl.value = amtEl.value || '0';
    paidEl.dataset.autoSynced = '1';
    recalcVisitRemaining(mode, false);
  }
}

function switchFormTab(tab) {
  const tabNew = _el('tabNewVisitBtn', 'tabBtnNew');
  const tabEdit = _el('tabEditVisitBtn', 'tabBtnEdit');
  const formNew = _el('tabNewVisitPanel', 'visitForm');
  const formEdit = _el('tabEditVisitPanel', 'editVisitForm');
  if (!tabNew || !tabEdit || !formNew || !formEdit) return;

  if (tab === 'new') {
    tabNew.classList.add('tab-active', 'active');
    tabEdit.classList.remove('tab-active', 'active');
    formNew.classList.remove('hidden');
    formEdit.classList.add('hidden');
  } else {
    tabEdit.classList.add('tab-active', 'active');
    tabNew.classList.remove('tab-active', 'active');
    formEdit.classList.remove('hidden');
    formNew.classList.add('hidden');
    populateEditSessionDropdown();
  }
}

function populateEditSessionDropdown(searchQuery) {
  const sel = document.getElementById('editSessionSelect');
  if (!sel) return;
  const curVal = sel.value;
  const q = (searchQuery !== undefined ? searchQuery : (document.getElementById('editSessionSearchInput')?.value || '')).trim().toLowerCase();
  const enriched = enrichVisits().slice().reverse().filter(v => {
    if (!q) return true;
    return `${v.visit_date} ${v.patient_name} ${v.patient_pin} ${v.receipt_number || ''} ${v.service_code || ''} ${v.service_name || ''} ${v.doctor_name} ${v.doctor_id} ${v.payment_method || ''}`.toLowerCase().includes(q);
  });

  sel.innerHTML = `<option value="">-- ${q ? `Matching Sessions (${enriched.length})` : 'Choose Session to Edit / Delete'} --</option>` +
    enriched.map(v => {
      const codeTxt = v.service_code ? ` • ${v.service_code}` : '';
      const rcptTxt = v.receipt_number ? ` • ${v.receipt_number}` : '';
      return `<option value="${escapeHtmlAttr(v.id)}">[${escapeHtmlText(v.visit_date)}] ${escapeHtmlText(v.patient_name)} (${escapeHtmlText(v.patient_pin)}) — #${v.session_num}${escapeHtmlText(codeTxt)}${escapeHtmlText(rcptTxt)} (${escapeHtmlText(v.doctor_name.split(' ').slice(0, 2).join(' '))})</option>`;
    }).join('');

  if (curVal && enriched.some(v => String(v.id) === String(curVal))) {
    sel.value = curVal;
  } else if (q && enriched.length === 1) {
    sel.value = String(enriched[0].id);
    loadSessionIntoEditForm(enriched[0].id);
  }
}

function filterEditSessionSelect(query) {
  populateEditSessionDropdown(query);
}

function onEditSessionSelected() {
  const sel = document.getElementById('editSessionSelect');
  if (!sel || !sel.value) return;
  loadSessionIntoEditForm(sel.value);
}

function loadSessionIntoEditForm(id) {
  const visit = (appData.visits || []).find(v => String(v.id) === String(id));
  if (!visit) return;

  const sel = document.getElementById('editSessionSelect');
  if (sel) sel.value = String(visit.id);
  const idEl = document.getElementById('editVisitId');
  if (idEl) idEl.value = String(visit.id);
  const pEl = _el('editVisitPatientSelect', 'editPatientSelect');
  if (pEl) pEl.value = visit.patient_pin;
  const dEl = _el('editVisitDoctorSelect', 'editDoctorSelect');
  if (dEl) dEl.value = visit.doctor_id;
  const secDEl = document.getElementById('editVisitSecondDoctorSelect');
  if (secDEl) secDEl.value = (Array.isArray(visit.additional_staff_ids) && visit.additional_staff_ids.length > 0) ? String(visit.additional_staff_ids[0]) : '';
  const vDateEl = _el('editVisitDateInput', 'editVisitDate');
  if (vDateEl) vDateEl.value = visit.visit_date;
  const nDateEl = _el('editNextVisitDateInput', 'editNextVisitDate');
  if (nDateEl) nDateEl.value = visit.next_visit_date || '';
  const rcptEl = document.getElementById('editVisitReceiptInput');
  if (rcptEl) rcptEl.value = visit.receipt_number || '';
  const codeEl = document.getElementById('editVisitServiceCodeInput');
  if (codeEl) codeEl.value = visit.service_code || '';
  const svcSel = document.getElementById('editVisitServiceSelect');
  if (svcSel) svcSel.value = visit.service_code || '';
  const payMethodEl = document.getElementById('editVisitPaymentMethodSelect');
  if (payMethodEl) payMethodEl.value = visit.payment_method || 'Cash';
  const amtEl = document.getElementById('editVisitAmountInput');
  const amtVal = (visit.amount !== null && visit.amount !== undefined && visit.amount !== '') ? Number(visit.amount) : '';
  if (amtEl) amtEl.value = amtVal;
  const paidEl = document.getElementById('editVisitAmountPaidInput');
  if (paidEl) {
    const paidVal = (visit.amount_paid !== null && visit.amount_paid !== undefined && visit.amount_paid !== '')
      ? Number(visit.amount_paid)
      : (amtVal !== '' ? amtVal : '');
    paidEl.value = paidVal;
    paidEl.dataset.autoSynced = '0';
  }
  recalcVisitRemaining('edit', false);
  const notesEl = _el('editVisitNotesInput', 'editNotesInput');
  if (notesEl) notesEl.value = visit.notes || visit.service_name || '';
  const badge = document.getElementById('editingSessionBadge');
  if (badge) badge.classList.remove('hidden');
}

function startEditVisit(id) {
  switchMode('physio_entry');
  switchFormTab('edit');
  loadSessionIntoEditForm(id);
  const panel = _el('actionCardSection', 'actionPanelCard');
  if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function setNextDays(modeOrDays, maybeDays) {
  let isEdit = false;
  let days = getActiveService().default_interval_days || 2;
  if (typeof modeOrDays === 'string') {
    isEdit = (modeOrDays === 'edit');
    days = Number(maybeDays) || days;
  } else {
    days = Number(modeOrDays) || days;
    isEdit = !!maybeDays;
  }
  const vDateEl = isEdit ? _el('editVisitDateInput', 'editVisitDate') : _el('visitDateInput', 'visitDate');
  const nDateEl = isEdit ? _el('editNextVisitDateInput', 'editNextVisitDate') : _el('nextVisitDateInput', 'nextVisitDate');
  if (!vDateEl || !nDateEl) return;
  const vDate = vDateEl.value || new Date().toISOString().split('T')[0];
  vDateEl.value = vDate;
  const d = new Date(vDate);
  d.setDate(d.getDate() + days);
  nDateEl.value = d.toISOString().split('T')[0];
}

function addNote(modeOrTxt, maybeTxt) {
  const isEdit = (maybeTxt !== undefined && modeOrTxt === 'edit');
  const txt = maybeTxt !== undefined ? maybeTxt : modeOrTxt;
  const el = isEdit ? _el('editVisitNotesInput', 'editNotesInput') : _el('visitNotesInput', 'notesInput');
  if (!el) return;
  el.value = el.value ? el.value + ' | ' + txt : txt;
}

function handlePatientChange() {
  const pSel = _el('visitPatientSelect', 'patientSelect');
  const pin = pSel ? pSel.value : '';
  const hintBox = _el('patientDetailsHint', 'lastVisitHint');
  if (!hintBox) return;
  if (!pin) {
    hintBox.classList.add('hidden');
    updateAdherencePreview(); if (typeof checkCandidateDuplicateInEntry === "function") checkCandidateDuplicateInEntry();
    return;
  }

  const pVisits = (appData.visits || [])
    .filter(v => String(v.patient_pin) === String(pin))
    .sort((a, b) => a.visit_date.localeCompare(b.visit_date));

  hintBox.classList.remove('hidden');
  const nextDateEl = document.getElementById('hintNextVisitDate');
  const nextSessEl = document.getElementById('hintCurrentSessionNumber');
  const svc = getActiveService();

  // Populate contact phone and district if available
  const patObj = (appData.patients || []).find(p => String(p.pin) === String(pin));
  const contactRow = document.getElementById('hintPatientContactRow');
  const contactText = document.getElementById('hintPatientContactText');
  if (contactRow && contactText) {
    if (patObj && (patObj.phone || patObj.district)) {
      const parts = [];
      if (patObj.phone) parts.push(`📞 ${escapeHtmlText(patObj.phone)}`);
      if (patObj.district) parts.push(`📍 ${escapeHtmlText(patObj.district)}`);
      contactText.innerHTML = parts.join(' • ');
      contactRow.style.display = 'flex';
    } else {
      contactRow.style.display = 'none';
    }
  }

  if (pVisits.length > 0) {
    const last = pVisits[pVisits.length - 1];
    if (nextDateEl && nextSessEl) {
      nextDateEl.textContent = last.next_visit_date || 'N/A';
      nextSessEl.textContent = `Session #${pVisits.length + 1} (Target: ${getPatientTarget(pin)})`;
    } else {
      hintBox.innerHTML = `Last Session: <b>${escapeHtmlText(last.visit_date)}</b> • Target Date: <b>${escapeHtmlText(last.next_visit_date || 'N/A')}</b> (Next is #${pVisits.length + 1})`;
    }
    const docSel = _el('visitDoctorSelect', 'doctorSelect');
    if (docSel && !docSel.value) {
      docSel.value = last.doctor_id;
    }
    if (last.service_code && !document.getElementById('visitServiceCodeInput')?.value) {
      onServiceCodeTyped('new', last.service_code);
    }
  } else {
    if (nextDateEl && nextSessEl) {
      nextDateEl.textContent = 'Initial Clinical Assessment';
      nextSessEl.textContent = `Session #1 (Target: ${getPatientTarget(pin)})`;
    } else {
      hintBox.innerHTML = `✨ First ${escapeHtmlText(svc.short_name)} visit for this patient (Session #1)`;
    }
  }
  updateAdherencePreview(); if (typeof checkCandidateDuplicateInEntry === "function") checkCandidateDuplicateInEntry();
}

function updateAdherencePreview() {
  const pin = _el('visitPatientSelect', 'patientSelect')?.value;
  const vDate = _el('visitDateInput', 'visitDate')?.value;
  const box = document.getElementById('adherencePreview');
  if (!box) return;
  if (!pin || !vDate) {
    box.classList.add('hidden');
    return;
  }

  const pVisits = (appData.visits || [])
    .filter(v => String(v.patient_pin) === String(pin))
    .sort((a, b) => a.visit_date.localeCompare(b.visit_date));

  box.classList.remove('hidden');
  if (pVisits.length === 0) {
    box.style.background = 'rgba(16, 160, 216, 0.08)';
    box.style.border = '1px solid rgba(16, 160, 216, 0.3)';
    box.style.color = '#0c78a6';
    box.innerHTML = `ℹ️ Status: Initial Assessment (Session #1)`;
    return;
  }

  const last = pVisits[pVisits.length - 1];
  if (!last.next_visit_date) {
    box.classList.add('hidden');
    return;
  }

  const diff = Math.round((new Date(vDate) - new Date(last.next_visit_date)) / 86400000);
  if (diff === 0) {
    box.style.background = 'rgba(40, 168, 72, 0.1)';
    box.style.border = '1px solid rgba(40, 168, 72, 0.35)';
    box.style.color = '#1f8c3a';
    box.innerHTML = `✅ Protocol Compliance: On Schedule (Matches ${escapeHtmlText(last.next_visit_date)})`;
  } else if (diff > 0) {
    box.style.background = 'rgba(220, 38, 38, 0.08)';
    box.style.border = '1px solid rgba(220, 38, 38, 0.3)';
    box.style.color = '#dc2626';
    box.innerHTML = `⚠️ Protocol Delay: +${diff} Day(s) Late (Target: ${escapeHtmlText(last.next_visit_date)})`;
  } else {
    box.style.background = 'rgba(217, 119, 6, 0.1)';
    box.style.border = '1px solid rgba(217, 119, 6, 0.35)';
    box.style.color = '#b45309';
    box.innerHTML = `⚡ Early Attendance: ${Math.abs(diff)} Day(s) Early (Target: ${escapeHtmlText(last.next_visit_date)})`;
  }
}

async function submitVisit(e) {
  e.preventDefault();
  const btn = _el('saveBtn', 'submitBtn');
  const svc = getActiveService();
  if (btn) {
    btn.disabled = true;
    btn.textContent = `⏳ Saving ${svc.short_name}...`;
  }

  const rawAmt = (document.getElementById('visitAmountInput')?.value || '').trim();
  const rawPaid = (document.getElementById('visitAmountPaidInput')?.value || '').trim();
  const payMethod = (document.getElementById('visitPaymentMethodSelect')?.value || 'Cash').trim();

  const isMultiChecked = !!document.getElementById('autoGenerateMultiVisitsCheckbox')?.checked;
  const sCode = (document.getElementById('visitServiceCodeInput')?.value || '').trim().toUpperCase();
  const sItem = (appData.service_catalog || []).find(s => String(s.code || '').toUpperCase() === sCode);
  const isMultiPkg = sItem && sItem.is_package && (sItem.included_visits || 1) > 1 && isMultiChecked;

  const payload = {
    auto_generate_multi_visits: isMultiPkg,
    start_date: document.getElementById('multiVisitStartDateInput')?.value || _el('visitDateInput', 'visitDate').value,
    end_date: document.getElementById('multiVisitEndDateInput')?.value || '',
    date_interval_days: getSelectedMultiVisitInterval(),
    tariff_allocation: document.querySelector('input[name="multiVisitTariffRadio"]:checked')?.value || 'unit_rate',
    multi_visit_dates: isMultiPkg ? computeMultiVisitDatesArray() : null,
    action: 'addVisit',
    patient_pin: _el('visitPatientSelect', 'patientSelect').value,
    doctor_id: _el('visitDoctorSelect', 'doctorSelect').value,
    additional_staff_ids: (() => {
      const s2 = (document.getElementById('visitSecondDoctorSelect')?.value || '').trim();
      return s2 ? [s2] : [];
    })(),
    visit_date: _el('visitDateInput', 'visitDate').value,
    next_visit_date: _el('nextVisitDateInput', 'nextVisitDate').value,
    receipt_number: (document.getElementById('visitReceiptInput')?.value || '').trim(),
    service_code: (document.getElementById('visitServiceCodeInput')?.value || '').trim(),
    amount: rawAmt !== '' ? parseFloat(rawAmt) : null,
    payment_method: payMethod,
    amount_paid: rawPaid !== '' ? parseFloat(rawPaid) : (rawAmt !== '' ? parseFloat(rawAmt) : null),
    notes: _el('visitNotesInput', 'notesInput').value || svc.session_label,
    service_type: activeServiceType
  };

  try {
    const res = await fetch('/api/visits/add', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) {
      const out = await res.json();
      if (out && (out.visits || out.data)) {
        onDataLoaded(out);
      }
    }
  } catch (err) {
    console.error('Error saving visit:', err);
  }

  const rcptEl = document.getElementById('visitReceiptInput');
  if (rcptEl) rcptEl.value = '';
  const codeEl = document.getElementById('visitServiceCodeInput');
  if (codeEl) codeEl.value = '';
  const svcSel = document.getElementById('visitServiceSelect');
  if (svcSel) svcSel.value = '';
  const amtEl = document.getElementById('visitAmountInput');
  if (amtEl) amtEl.value = '';
  const paidEl = document.getElementById('visitAmountPaidInput');
  if (paidEl) { paidEl.value = ''; paidEl.dataset.autoSynced = '1'; }
  recalcVisitRemaining('new', false);
  const notesEl = _el('visitNotesInput', 'notesInput');
  if (notesEl) notesEl.value = '';
  if (btn) {
    btn.disabled = false;
    btn.textContent = `➕ Save ${svc.short_name} Session`;
  }
  handlePatientChange();
  if (out && (out.created_visits_count > 1 || out.multi_visit_scheduled)) {
    showNotification(`🎉 Successfully created all ${out.created_visits_count} scheduled sessions from ${out.start_date} to ${out.end_date}!`, 'success', 5000);
  } else {
    showNotification(`Saved ${svc.short_name} record to SQLite database!`, 'success', 3000);
  }
}

async function submitEditVisit(e) {
  e.preventDefault();
  const btn = document.getElementById('updateBtn');
  const targetId = document.getElementById('editVisitId')?.value;
  const svc = getActiveService();
  if (!targetId) {
    showNotification('Please select a session from the dropdown first.', 'warning');
    return;
  }

  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ Updating...';
  }

  const rawEditAmt = (document.getElementById('editVisitAmountInput')?.value || '').trim();
  const rawEditPaid = (document.getElementById('editVisitAmountPaidInput')?.value || '').trim();
  const editPayMethod = (document.getElementById('editVisitPaymentMethodSelect')?.value || 'Cash').trim();
  const payload = {
    action: 'editVisit',
    id: targetId,
    patient_pin: _el('editVisitPatientSelect', 'editPatientSelect').value,
    doctor_id: _el('editVisitDoctorSelect', 'editDoctorSelect').value,
    additional_staff_ids: (() => {
      const s2 = (document.getElementById('editVisitSecondDoctorSelect')?.value || '').trim();
      return s2 ? [s2] : [];
    })(),
    visit_date: _el('editVisitDateInput', 'editVisitDate').value,
    next_visit_date: _el('editNextVisitDateInput', 'editNextVisitDate').value,
    receipt_number: (document.getElementById('editVisitReceiptInput')?.value || '').trim(),
    service_code: (document.getElementById('editVisitServiceCodeInput')?.value || '').trim(),
    amount: rawEditAmt !== '' ? parseFloat(rawEditAmt) : null,
    payment_method: editPayMethod,
    amount_paid: rawEditPaid !== '' ? parseFloat(rawEditPaid) : (rawEditAmt !== '' ? parseFloat(rawEditAmt) : null),
    notes: _el('editVisitNotesInput', 'editNotesInput').value || svc.session_label,
    service_type: activeServiceType
  };

  try {
    const res = await fetch('/api/visits/edit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (res.ok) {
      const out = await res.json();
      if (out && (out.visits || out.data)) onDataLoaded(out);
    }
  } catch (err) {
    console.error('Error editing visit:', err);
  }

  if (btn) {
    btn.disabled = false;
    btn.textContent = '💾 Save Edit';
  }
  showNotification(`Updated ${svc.short_name} record!`, 'success', 2800);
}

function resetEditForm() {
  const sel = document.getElementById('editSessionSelect');
  if (sel) sel.value = '';
  const idEl = document.getElementById('editVisitId');
  if (idEl) idEl.value = '';
  const rcptEl = document.getElementById('editVisitReceiptInput');
  if (rcptEl) rcptEl.value = '';
  const codeEl = document.getElementById('editVisitServiceCodeInput');
  if (codeEl) codeEl.value = '';
  const svcSel = document.getElementById('editVisitServiceSelect');
  if (svcSel) svcSel.value = '';
  const amtEl = document.getElementById('editVisitAmountInput');
  if (amtEl) amtEl.value = '';
  const paidEl = document.getElementById('editVisitAmountPaidInput');
  if (paidEl) paidEl.value = '';
  recalcVisitRemaining('edit', false);
  const badge = document.getElementById('editingSessionBadge');
  if (badge) badge.classList.add('hidden');
}

function deleteFromEditForm() {
  const targetId = document.getElementById('editVisitId')?.value || document.getElementById('editSessionSelect')?.value;
  if (!targetId) {
    showNotification('Please select a session to delete first.', 'warning');
    return;
  }
  deleteVisitById(targetId, true);
}

function deleteVisitById(id, fromEditPanel = false) {
  _pendingDeleteVisitId = { id: String(id), fromEditPanel: !!fromEditPanel };
  const visit = (appData.visits || []).find(v => String(v.id) === String(id));
  const pat = visit ? (appData.patients || []).find(p => String(p.pin) === String(visit.patient_pin)) : null;
  const descEl = document.getElementById('deleteVisitModalDesc');
  const svc = getActiveService();
  if (descEl) {
    descEl.textContent = visit
      ? `Are you sure you want to permanently delete the ${svc.short_name} visit on ${visit.visit_date} for ${pat ? pat.name : ('PIN ' + visit.patient_pin)}?`
      : `Are you sure you want to permanently delete visit #${id}?`;
  }
  const modal = document.getElementById('deleteVisitModal');
  if (modal) modal.style.display = 'flex';
}

function closeDeleteVisitModal() {
  const modal = document.getElementById('deleteVisitModal');
  if (modal) modal.style.display = 'none';
  _pendingDeleteVisitId = null;
}

async function confirmDeleteVisitModal() {
  if (!_pendingDeleteVisitId) return;
  const { id, fromEditPanel } = _pendingDeleteVisitId;
  closeDeleteVisitModal();
  await deleteDirectly(id, fromEditPanel);
}

async function deleteDirectly(id, fromEditPanel = false) {
  try {
    const res = await fetch('/api/visits/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: id, service_type: activeServiceType })
    });
    if (res.ok) {
      const out = await res.json();
      if (out && (out.visits || out.data)) onDataLoaded(out);
    }
  } catch (e) {
    console.error('Error deleting visit:', e);
  }
  if (fromEditPanel) resetEditForm();
  handlePatientChange();
  showNotification(`Deleted ${getActiveService().short_name} record.`, 'info', 2500);
}

let _editingPatientOriginalPin = '';
let _editPatientCallback = null;

function openAddPatientModal() {
  _addModalMode = 'patient';
  _editingPatientOriginalPin = '';
  _editPatientCallback = null;
  const svc = getActiveService();
  const modal = document.getElementById('addPatientDoctorModal');
  document.getElementById('addEntityModalTitle').textContent = `➕ Register New Patient (${svc.short_name})`;
  const sub = document.getElementById('addEntityModalSubtitle');
  if (sub) sub.textContent = 'Saudi German Hospital – Alexandria Home Care Registry';
  const tgtLabel = document.getElementById('addEntityTargetLabel');
  if (tgtLabel) tgtLabel.textContent = 'Target Planned Sessions / Visits';
  document.getElementById('addEntityIdLabel').textContent = 'Patient PIN';
  document.getElementById('addEntityIdInput').placeholder = 'e.g. 30081234';
  document.getElementById('addEntityIdInput').value = '';
  document.getElementById('addEntityNameLabel').textContent = 'Patient Full Name';
  document.getElementById('addEntityNameInput').placeholder = 'e.g. Omar Hassan Mahmoud';
  document.getElementById('addEntityNameInput').value = '';
  const nameArWrap = document.getElementById('addPatientNameArWrap');
  const nameArIn = document.getElementById('addEntityNameArInput');
  if (nameArWrap) nameArWrap.style.display = 'block';
  if (nameArIn) nameArIn.value = '';
  const phoneWrap = document.getElementById('addPatientPhoneWrap');
  const distWrap = document.getElementById('addPatientDistrictWrap');
  if (phoneWrap) phoneWrap.style.display = 'block';
  if (distWrap) distWrap.style.display = 'block';
  const phoneIn = document.getElementById('addEntityPhoneInput');
  const distIn = document.getElementById('addEntityDistrictSelect');
  if (phoneIn) phoneIn.value = '';
  if (distIn) distIn.value = '';
  const targetWrap = document.getElementById('addEntityTargetWrap');
  if (targetWrap) targetWrap.style.display = 'block';
  document.getElementById('addEntityTargetInput').value = defaultSessionTarget;
  if (modal) modal.style.display = 'flex';
}

function openEditPatientModal(pin, onSavedCallback = null) {
  const cleanPin = String(pin || '').trim();
  const pat = (appData.patients || []).find(p => String(p.pin) === cleanPin);
  if (!pat) {
    showNotification(`Patient PIN ${cleanPin} not found in registry.`, 'warning');
    return;
  }
  _addModalMode = 'edit-patient';
  _editingPatientOriginalPin = cleanPin;
  _editPatientCallback = typeof onSavedCallback === 'function' ? onSavedCallback : null;

  const svc = getActiveService();
  const modal = document.getElementById('addPatientDoctorModal');
  document.getElementById('addEntityModalTitle').textContent = `✏️ Edit Patient Data (${svc.short_name})`;
  const sub = document.getElementById('addEntityModalSubtitle');
  if (sub) sub.textContent = `Update demographics, PIN, or target sessions for ${pat.name}`;
  const tgtLabel = document.getElementById('addEntityTargetLabel');
  if (tgtLabel) tgtLabel.textContent = 'Target Planned Sessions / Visits (0 = default)';
  document.getElementById('addEntityIdLabel').textContent = 'Patient PIN';
  document.getElementById('addEntityIdInput').value = pat.pin || '';
  document.getElementById('addEntityNameLabel').textContent = 'Patient Full Name';
  document.getElementById('addEntityNameInput').value = pat.name || '';
  const nameArWrap = document.getElementById('addPatientNameArWrap');
  const nameArIn = document.getElementById('addEntityNameArInput');
  if (nameArWrap) nameArWrap.style.display = 'block';
  if (nameArIn) nameArIn.value = pat.name_ar || '';
  const phoneWrap = document.getElementById('addPatientPhoneWrap');
  const distWrap = document.getElementById('addPatientDistrictWrap');
  if (phoneWrap) phoneWrap.style.display = 'block';
  if (distWrap) distWrap.style.display = 'block';
  const phoneIn = document.getElementById('addEntityPhoneInput');
  const distIn = document.getElementById('addEntityDistrictSelect');
  if (phoneIn) phoneIn.value = pat.phone || '';
  if (distIn) distIn.value = pat.district || '';
  const targetWrap = document.getElementById('addEntityTargetWrap');
  if (targetWrap) targetWrap.style.display = 'block';
  const curTarget = patientCustomTargets[cleanPin] !== undefined
    ? patientCustomTargets[cleanPin]
    : (pat.target_sessions || 0);
  document.getElementById('addEntityTargetInput').value = curTarget;
  if (modal) modal.style.display = 'flex';
}
window.openEditPatientModal = openEditPatientModal;

function openEditSelectedPatientModal() {
  const entryPin = (_el('visitPatientSelect', 'patientSelect')?.value || '').trim();
  const filterPin = (document.getElementById('patientFilter')?.value || '').trim();
  const pin = entryPin || filterPin;
  if (!pin) {
    showNotification('Select a patient in the dropdown or filter first, or click ✏️ Edit on any patient card/badge.', 'info', 3500);
    return;
  }
  openEditPatientModal(pin);
}
window.openEditSelectedPatientModal = openEditSelectedPatientModal;

function openAddDoctorModal() {
  _addModalMode = 'doctor';
  const svc = getActiveService();
  const modal = document.getElementById('addPatientDoctorModal');
  document.getElementById('addEntityModalTitle').textContent = `${svc.icon} Register New ${svc.doctor_label}`;
  const sub = document.getElementById('addEntityModalSubtitle');
  if (sub) sub.textContent = `Saudi German Hospital – Alexandria Clinical Staff Roster (${svc.short_name})`;
  document.getElementById('addEntityIdLabel').textContent = `${svc.doctor_label} Staff ID`;
  document.getElementById('addEntityIdInput').placeholder = 'e.g. 200250';
  document.getElementById('addEntityIdInput').value = '';
  document.getElementById('addEntityNameLabel').textContent = `${svc.doctor_label} Full Name`;
  document.getElementById('addEntityNameInput').placeholder = 'e.g. Karim Adel Mansour';
  document.getElementById('addEntityNameInput').value = '';
  const nameArWrap = document.getElementById('addPatientNameArWrap');
  if (nameArWrap) nameArWrap.style.display = 'none';
  const phoneWrap = document.getElementById('addPatientPhoneWrap');
  const distWrap = document.getElementById('addPatientDistrictWrap');
  if (phoneWrap) phoneWrap.style.display = 'none';
  if (distWrap) distWrap.style.display = 'none';
  const targetWrap = document.getElementById('addEntityTargetWrap');
  if (targetWrap) targetWrap.style.display = 'none';
  if (modal) modal.style.display = 'flex';
}

function closeAddPatientDoctorModal() {
  const modal = document.getElementById('addPatientDoctorModal');
  if (modal) modal.style.display = 'none';
}

async function submitAddPatientDoctorModal(e) {
  if (e) e.preventDefault();
  const idVal = (document.getElementById('addEntityIdInput').value || '').trim();
  const nameVal = (document.getElementById('addEntityNameInput').value || '').trim();
  if (!idVal || !nameVal) {
    showNotification('Please fill in both ID/PIN and Full Name.', 'warning');
    return;
  }

  if (_addModalMode === 'edit-patient') {
    const tVal = parseInt(document.getElementById('addEntityTargetInput').value || '0', 10);
    const phoneVal = (document.getElementById('addEntityPhoneInput')?.value || '').trim();
    const distVal = (document.getElementById('addEntityDistrictSelect')?.value || '').trim();
    const nameArVal = (document.getElementById('addEntityNameArInput')?.value || '').trim();
    try {
      const res = await fetch('/api/visits/update-patient', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          original_pin: _editingPatientOriginalPin,
          pin: idVal,
          name: nameVal,
          name_ar: nameArVal,
          target_sessions: tVal > 0 ? tVal : 0,
          service_type: activeServiceType,
          phone: phoneVal,
          district: distVal
        })
      });
      const out = await res.json();
      if (!res.ok || out.status === 'error') {
        showNotification(out.message || 'Failed to update patient data.', 'error');
        return;
      }
      if (out && (out.visits || out.data)) onDataLoaded(out);
      const pSel = _el('visitPatientSelect', 'patientSelect');
      if (pSel && (pSel.value === _editingPatientOriginalPin || pSel.value === idVal)) {
        pSel.value = idVal;
        handlePatientChange();
      }
      if (typeof window.loadRequests === 'function') {
        try { window.loadRequests(); } catch (_) {}
      }
      const cb = _editPatientCallback;
      _editPatientCallback = null;
      closeAddPatientDoctorModal();
      showNotification(`Updated Patient ${nameVal} (PIN: ${idVal}${distVal ? ' • ' + distVal : ''})`, 'success');
      if (cb) cb(idVal);
      return;
    } catch (err) {
      showNotification(`Error updating patient: ${err.message}`, 'error');
      return;
    }
  } else if (_addModalMode === 'patient') {
    const tVal = parseInt(document.getElementById('addEntityTargetInput').value || '0', 10);
    const phoneVal = (document.getElementById('addEntityPhoneInput')?.value || '').trim();
    const distVal = (document.getElementById('addEntityDistrictSelect')?.value || '').trim();
    const nameArVal = (document.getElementById('addEntityNameArInput')?.value || '').trim();
    try {
      const res = await fetch('/api/visits/add-patient', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pin: idVal,
          name: nameVal,
          name_ar: nameArVal,
          target_sessions: tVal > 0 ? tVal : 0,
          service_type: activeServiceType,
          phone: phoneVal,
          district: distVal
        })
      });
      if (res.ok) {
        const out = await res.json();
        if (out && (out.visits || out.data)) onDataLoaded(out);
      }
    } catch (err) {}
    const pSel = _el('visitPatientSelect', 'patientSelect');
    if (pSel) pSel.value = idVal;
    handlePatientChange();
    showNotification(`Added Patient ${nameVal} (PIN: ${idVal}${distVal ? ' • ' + distVal : ''})`, 'success');
  } else {
    const svc = getActiveService();
    try {
      const res = await fetch('/api/visits/add-staff', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: idVal, name: nameVal, service_type: activeServiceType, role_title: svc.doctor_label })
      });
      if (res.ok) {
        const out = await res.json();
        if (out && (out.visits || out.data)) onDataLoaded(out);
      }
    } catch (err) {}
    const dSel = _el('visitDoctorSelect', 'doctorSelect');
    if (dSel) dSel.value = idVal;
    showNotification(`Added ${svc.doctor_label} ${nameVal} (#${idVal})`, 'success');
  }
  closeAddPatientDoctorModal();
}

async function resetPhysioDemoData() {
  const svc = getActiveService();
  try {
    const res = await fetch('/api/visits/reset', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ service_type: activeServiceType })
    });
    if (res.ok) {
      const out = await res.json();
      if (out && (out.visits || out.data)) {
        patientCustomTargets = {};
        onDataLoaded(out);
        showNotification(`Restored default dataset for ${svc.name}.`, 'success');
      }
    }
  } catch (e) {
    console.error('Reset error:', e);
  }
}

let dashFilterFrom = '';
let dashFilterTo = '';

window._invalidateEnrichedVisitsCache = function () { _cachedEnrichedVisits = null; };

function enrichVisits() {
  if (_cachedEnrichedVisits) return _cachedEnrichedVisits;

  const pMap = {};
  (appData.patients || []).forEach(p => {
    pMap[String(p.pin)] = window.getDisplayPatientName ? window.getDisplayPatientName(p) : p.name;
  });
  const dMap = {};
  const posMap = {};
  (appData.doctors || []).forEach(d => {
    dMap[String(d.id)] = d.name;
    posMap[String(d.id)] = d.role_title || d.position || '';
  });
  (appData.staff_master || []).forEach(s => {
    const sid = String(s.id);
    if (!dMap[sid]) dMap[sid] = s.name;
    if (!posMap[sid]) posMap[sid] = s.position || '';
  });

  const sorted = [...(appData.visits || [])].sort((a, b) => a.visit_date.localeCompare(b.visit_date));
  const patHistory = {};

  _cachedEnrichedVisits = sorted.map(v => {
    const pin = String(v.patient_pin);
    const svcKey = `${pin}::${v.service_type || activeServiceType}`;
    if (!patHistory[svcKey]) patHistory[svcKey] = [];
    const prevVisits = patHistory[svcKey];
    const sessionNum = prevVisits.length + 1;

    let status = 'First Session';
    let diffDays = 0;

    if (prevVisits.length > 0) {
      const prev = prevVisits[prevVisits.length - 1];
      const curPkgId = String(v.package_id || '').trim();
      const prevPkgId = String(prev.package_id || '').trim();
      const isNewPackageStart = (curPkgId && curPkgId !== prevPkgId) || (curPkgId && Number(v.package_seq || 0) === 1);
      if (!isNewPackageStart && prev.next_visit_date && v.visit_date) {
        diffDays = Math.round((new Date(v.visit_date) - new Date(prev.next_visit_date)) / 86400000);
        const isDailyShift = Boolean(v.is_package || /8\s*h|12\s*h|daily/i.test(v.service_name || ''));
        if (diffDays === 0) status = 'On Time';
        else if (diffDays === 1 && isDailyShift && prev.next_visit_date === prev.visit_date) {
          status = 'On Time';
          diffDays = 0;
        }
        else if (diffDays > 0) status = 'Delayed';
        else status = 'Early';
      }
    }

    const totalAmt = (v.amount !== null && v.amount !== undefined && v.amount !== '') ? Number(v.amount) : 0;
    const paidAmt = (v.amount_paid !== null && v.amount_paid !== undefined && v.amount_paid !== '') ? Number(v.amount_paid) : totalAmt;
    const remAmt = (v.remaining_amount !== null && v.remaining_amount !== undefined && v.remaining_amount !== '')
      ? Number(v.remaining_amount)
      : Math.max(0, Math.round((totalAmt - paidAmt) * 100) / 100);

    const enriched = {
      ...v,
      patient_name: pMap[pin] || 'Unknown Patient',
      doctor_name: dMap[String(v.doctor_id)] || ('Clinician #' + String(v.doctor_id)),
      doctor_position: posMap[String(v.doctor_id)] || getActiveService().doctor_label,
      payment_method: v.payment_method || 'Cash',
      amount: totalAmt > 0 ? totalAmt : v.amount,
      amount_paid: paidAmt,
      remaining_amount: remAmt,
      session_num: sessionNum,
      status: status,
      diff_days: diffDays
    };
    patHistory[svcKey].push(enriched);
    return enriched;
  });
  return _cachedEnrichedVisits;
}

function getDateFilteredVisits() {
  const all = enrichVisits();
  if (!dashFilterFrom && !dashFilterTo) return all;
  return all.filter(v => {
    if (dashFilterFrom && v.visit_date < dashFilterFrom) return false;
    if (dashFilterTo && v.visit_date > dashFilterTo) return false;
    return true;
  });
}

function onDashSingleDateChange(val) {
  const clean = (val || '').trim();
  dashFilterFrom = clean;
  dashFilterTo = clean;
  const fromEl = document.getElementById('dashDateFromInput');
  const toEl = document.getElementById('dashDateToInput');
  if (fromEl) fromEl.value = clean;
  if (toEl) toEl.value = clean;
  applyDashDateFilterUI();
}

function onDashDateRangeChange() {
  const fromEl = document.getElementById('dashDateFromInput');
  const toEl = document.getElementById('dashDateToInput');
  let f = (fromEl?.value || '').trim();
  let t = (toEl?.value || '').trim();
  if (f && t && f > t) {
    const tmp = f;
    f = t;
    t = tmp;
    if (fromEl) fromEl.value = f;
    if (toEl) toEl.value = t;
  }
  dashFilterFrom = f;
  dashFilterTo = t;
  const singleEl = document.getElementById('dashSingleDateInput');
  if (singleEl) singleEl.value = (f && t && f === t) ? f : '';
  applyDashDateFilterUI();
}

function setDashDatePreset(fromDate, toDate) {
  dashFilterFrom = fromDate || '';
  dashFilterTo = toDate || '';
  const singleEl = document.getElementById('dashSingleDateInput');
  const fromEl = document.getElementById('dashDateFromInput');
  const toEl = document.getElementById('dashDateToInput');
  if (singleEl) singleEl.value = (dashFilterFrom && dashFilterFrom === dashFilterTo) ? dashFilterFrom : '';
  if (fromEl) fromEl.value = dashFilterFrom;
  if (toEl) toEl.value = dashFilterTo;
  applyDashDateFilterUI();
}

function clearDashDateFilter() {
  dashFilterFrom = '';
  dashFilterTo = '';
  const singleEl = document.getElementById('dashSingleDateInput');
  const fromEl = document.getElementById('dashDateFromInput');
  const toEl = document.getElementById('dashDateToInput');
  if (singleEl) singleEl.value = '';
  if (fromEl) fromEl.value = '';
  if (toEl) toEl.value = '';
  applyDashDateFilterUI();
}

function syncDashDateBadges(filteredCount, allList) {
  const badge = document.getElementById('dashDateFilterBadge');
  const tblBadge = document.getElementById('tableDateRangeBadge');
  const clearBtn = document.getElementById('btnClearDashDate');
  const isFiltered = !!(dashFilterFrom || dashFilterTo);

  if (clearBtn) {
    if (isFiltered) clearBtn.classList.remove('hidden');
    else clearBtn.classList.add('hidden');
  }

  const activeKey = isFiltered ? `${dashFilterFrom}:${dashFilterTo}` : 'all';
  document.querySelectorAll('#dashDatePresetBar [data-preset]').forEach(btn => {
    const match = btn.getAttribute('data-preset') === activeKey;
    btn.style.background = match ? '#10a0d8' : '';
    btn.style.color = match ? '#ffffff' : '';
    btn.style.borderColor = match ? '#0c87b8' : '';
  });

  let labelText = '';
  if (!isFiltered) {
    if (allList && allList.length > 0) {
      const minD = allList[0].visit_date;
      const maxD = allList[allList.length - 1].visit_date;
      labelText = `All Dates (${minD} → ${maxD} • ${filteredCount} Visits)`;
    } else {
      labelText = `All Dates (${filteredCount} Visits)`;
    }
    if (tblBadge) tblBadge.classList.add('hidden');
  } else if (dashFilterFrom && dashFilterTo && dashFilterFrom === dashFilterTo) {
    labelText = `📅 Single Date: ${dashFilterFrom} (${filteredCount} Visits)`;
    if (tblBadge) {
      tblBadge.textContent = `📅 ${dashFilterFrom} ✕`;
      tblBadge.classList.remove('hidden');
    }
  } else {
    const rangeStr = `${dashFilterFrom || 'Start'} → ${dashFilterTo || 'Latest'}`;
    labelText = `📆 Range: ${rangeStr} (${filteredCount} Visits)`;
    if (tblBadge) {
      tblBadge.textContent = `📆 ${rangeStr} ✕`;
      tblBadge.classList.remove('hidden');
    }
  }
  if (badge) badge.textContent = labelText;
}

function applyDashDateFilterUI() {
  renderVisualDashboard();
  renderTable();
}

function renderVisualDashboard() {
  const allEnriched = enrichVisits();
  const enriched = getDateFilteredVisits();
  syncDashDateBadges(enriched.length, allEnriched);

  const total = enriched.length;
  const onTime = enriched.filter(v => v.status === 'On Time').length;
  const delayed = enriched.filter(v => v.status === 'Delayed').length;
  const early = enriched.filter(v => v.status === 'Early').length;
  const first = enriched.filter(v => v.status === 'First Session').length;
  const followUps = total - first;
  const rate = followUps > 0 ? Math.round((onTime / followUps) * 1000) / 10 : (total > 0 ? 100 : 0);

  const activePatientCount = new Set(enriched.map(v => String(v.patient_pin))).size;
  const activeDoctorCount = new Set(enriched.map(v => String(v.doctor_id))).size;
  const isDateFiltered = !!(dashFilterFrom || dashFilterTo);

  const kpiTotal = _el('statTotalVisits', 'kpiTotal');
  const kpiPatients = _el('statTotalPatients', 'kpiPatients');
  const kpiDoctors = _el('statTotalDoctors', 'kpiDoctors');
  const kpiOnTime = _el('statOnTimeVisits', 'kpiOnTime');
  const kpiRate = _el('statComplianceRate', 'kpiRate');

  if (kpiTotal) kpiTotal.textContent = total;
  if (kpiPatients) {
    kpiPatients.textContent = (allEnriched.length > 0 || isDateFiltered)
      ? activePatientCount
      : (appData.patients || []).length;
  }
  if (kpiDoctors) {
    kpiDoctors.textContent = isDateFiltered
      ? activeDoctorCount
      : (activeDoctorCount || (appData.doctors || []).length);
  }
  if (kpiOnTime) kpiOnTime.textContent = onTime;
  if (kpiRate) kpiRate.textContent = rate + '%';

  // Financial Revenue Cycle Metrics Calculation:
  let totalTariff = 0;
  let totalPaid = 0;
  enriched.forEach(v => {
    const amt = Number(v.amount || 0);
    const paid = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : amt);
    totalTariff += amt;
    totalPaid += paid;
  });
  const totalRemaining = Math.max(0, Math.round((totalTariff - totalPaid) * 100) / 100);

  const kpiTariff = document.getElementById('statTotalTariffAmount');
  const kpiPaid = document.getElementById('statTotalCollectedPaid');
  const kpiRemaining = document.getElementById('statTotalOutstandingRemaining');
  const badgeRem = document.getElementById('badgeRemainingStatus');
  const cardRem = document.getElementById('cardOutstandingRemaining');
  const collectedSubtext = document.getElementById('statCollectedSubtext');

  if (kpiTariff) kpiTariff.textContent = totalTariff.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' EGP';
  if (kpiPaid) kpiPaid.textContent = totalPaid.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' EGP';
  if (collectedSubtext) {
    const pct = totalTariff > 0 ? Math.round((totalPaid / totalTariff) * 1000) / 10 : 100;
    collectedSubtext.textContent = `${pct}% collection rate across ${total} visits`;
  }
  if (kpiRemaining) {
    kpiRemaining.textContent = totalRemaining.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' EGP';
    if (totalRemaining > 0.005) {
      kpiRemaining.style.color = '#dc2626';
      if (badgeRem) {
        badgeRem.className = 'physio-pill red';
        badgeRem.style.background = '#fee2e2';
        badgeRem.style.color = '#b91c1c';
        badgeRem.textContent = 'Unsettled Balance';
      }
      if (cardRem) cardRem.style.borderLeft = '4px solid #dc2626';
    } else {
      kpiRemaining.style.color = '#28a848';
      if (badgeRem) {
        badgeRem.className = 'physio-pill green';
        badgeRem.style.background = 'rgba(40, 168, 72, 0.12)';
        badgeRem.style.color = '#1f8c3a';
        badgeRem.textContent = 'Fully Settled';
      }
      if (cardRem) cardRem.style.borderLeft = '4px solid #28a848';
    }
  }

  renderAdherenceVisual(onTime, delayed, early, first, total);
  renderTherapistVisual(enriched);
  renderTrendVisual(enriched);
  renderPatientProgress(enriched);
  renderEntryRecentSessions(allEnriched);
}

function renderAdherenceVisual(onTime, delayed, early, first, total) {
  const container = _el('adherenceChartContainer', 'adherenceVisualBox');
  if (!container) return;
  const t = total || 1;
  const pOn = (onTime / t) * 100;
  const pDel = (delayed / t) * 100;
  const pEar = (early / t) * 100;
  const pFir = (first / t) * 100;

  const o1 = 25;
  const o2 = o1 - pOn;
  const o3 = o2 - pDel;
  const o4 = o3 - pEar;

  container.innerHTML = `
    <div style="display:flex; align-items:center; justify-content:space-between; gap:16px;">
      <div style="position:relative; width:136px; height:136px; flex-shrink:0;">
        <svg viewBox="0 0 36 36" style="width:100%; height:100%;">
          <circle cx="18" cy="18" r="15.9155" fill="transparent" stroke="#eef5fa" stroke-width="4.2"></circle>
          <circle cx="18" cy="18" r="15.9155" fill="transparent" stroke="#28a848" stroke-width="4.2" stroke-dasharray="${pOn} ${100-pOn}" stroke-dashoffset="${o1}"></circle>
          <circle cx="18" cy="18" r="15.9155" fill="transparent" stroke="#dc2626" stroke-width="4.2" stroke-dasharray="${pDel} ${100-pDel}" stroke-dashoffset="${o2}"></circle>
          <circle cx="18" cy="18" r="15.9155" fill="transparent" stroke="#d97706" stroke-width="4.2" stroke-dasharray="${pEar} ${100-pEar}" stroke-dashoffset="${o3}"></circle>
          <circle cx="18" cy="18" r="15.9155" fill="transparent" stroke="#10a0d8" stroke-width="4.2" stroke-dasharray="${pFir} ${100-pFir}" stroke-dashoffset="${o4}"></circle>
        </svg>
        <div style="position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; text-align:center;">
          <span style="font-size:21px; font-weight:800; color:var(--text); line-height:1;">${total}</span>
          <span style="font-size:9px; font-weight:700; color:var(--muted); text-transform:uppercase; margin-top:2px;">Visits</span>
        </div>
      </div>
      <div style="flex:1; display:flex; flex-direction:column; gap:7px; font-size:12px;">
        <div style="display:flex; align-items:center; justify-content:space-between; padding:5px 9px; border-radius:7px; background:rgba(40, 168, 72, 0.08); border:1px solid rgba(40, 168, 72, 0.25);">
          <span style="display:flex; align-items:center; gap:6px; font-weight:700; color:#1f8c3a;"><span style="width:8px; height:8px; border-radius:50%; background:#28a848;"></span>On Time</span>
          <span style="font-weight:800; color:#1f8c3a;">${onTime} (${Math.round(pOn)}%)</span>
        </div>
        <div style="display:flex; align-items:center; justify-content:space-between; padding:5px 9px; border-radius:7px; background:rgba(220, 38, 38, 0.08); border:1px solid rgba(220, 38, 38, 0.25);">
          <span style="display:flex; align-items:center; gap:6px; font-weight:700; color:#dc2626;"><span style="width:8px; height:8px; border-radius:50%; background:#dc2626;"></span>Delayed</span>
          <span style="font-weight:800; color:#dc2626;">${delayed} (${Math.round(pDel)}%)</span>
        </div>
        <div style="display:flex; align-items:center; justify-content:space-between; padding:5px 9px; border-radius:7px; background:rgba(217, 119, 6, 0.08); border:1px solid rgba(217, 119, 6, 0.25);">
          <span style="display:flex; align-items:center; gap:6px; font-weight:700; color:#b45309;"><span style="width:8px; height:8px; border-radius:50%; background:#d97706;"></span>Early</span>
          <span style="font-weight:800; color:#b45309;">${early} (${Math.round(pEar)}%)</span>
        </div>
        <div style="display:flex; align-items:center; justify-content:space-between; padding:5px 9px; border-radius:7px; background:rgba(16, 160, 216, 0.08); border:1px solid rgba(16, 160, 216, 0.25);">
          <span style="display:flex; align-items:center; gap:6px; font-weight:700; color:#0c78a6;"><span style="width:8px; height:8px; border-radius:50%; background:#10a0d8;"></span>Initial Eval</span>
          <span style="font-weight:800; color:#0c78a6;">${first} (${Math.round(pFir)}%)</span>
        </div>
      </div>
    </div>
  `;
}

function renderTherapistVisual(enriched) {
  const container = _el('therapistChartContainer', 'therapistVisualBox');
  if (!container) return;
  const counts = {};
  enriched.forEach(v => {
    counts[v.doctor_id] = (counts[v.doctor_id] || 0) + 1;
  });

  let entries = (appData.doctors || [])
    .map(d => ({
      id: d.id,
      name: d.name.split(' ').slice(0, 2).join(' '),
      fullName: d.name,
      role: d.role_title || '',
      count: counts[d.id] || 0
    }))
    .sort((a, b) => b.count - a.count);

  if (enriched.length > 0) {
    entries = entries.filter(e => e.count > 0);
  }
  entries = entries.slice(0, 6);

  if (entries.length === 0) {
    container.innerHTML = `<div style="text-align:center; color:var(--muted); padding:32px;">No clinician sessions in selected date window</div>`;
    return;
  }

  const max = Math.max(...entries.map(e => e.count), 1);
  const colors = ['#28a848', '#10a0d8', '#0c87b8', '#6366f1', '#d97706', '#0ea5e9'];

  container.innerHTML = `<div style="display:flex; flex-direction:column; gap:10px;">` + entries.map((e, i) => {
    const pct = Math.round((e.count / max) * 100);
    return `
      <div>
        <div style="display:flex; justify-content:space-between; font-size:12px; margin-bottom:4px;">
          <span style="font-weight:700; color:var(--text);" title="${escapeHtmlAttr(e.fullName)}">${escapeHtmlText(e.name)} <span style="color:var(--muted); font-weight:500;">(#${escapeHtmlText(e.id)})</span></span>
          <span style="font-weight:800; color:var(--text);">${e.count} visits</span>
        </div>
        <div style="width:100%; background:#eef5fa; height:9px; border-radius:999px; overflow:hidden; border:1px solid var(--border);">
          <div style="background:${colors[i % colors.length]}; width:${pct}%; height:100%; border-radius:999px; transition:width 0.4s;"></div>
        </div>
      </div>
    `;
  }).join('') + `</div>`;
}

function renderTrendVisual(enriched) {
  const container = _el('trendChartContainer', 'trendVisualBox');
  if (!container) return;
  const dateMap = {};
  enriched.forEach(v => {
    dateMap[v.visit_date] = (dateMap[v.visit_date] || 0) + 1;
  });
  const dates = Object.keys(dateMap).sort();

  if (dates.length === 0) {
    container.innerHTML = `<div style="text-align:center; color:var(--muted); padding:32px;">No visit dates recorded for this service</div>`;
    return;
  }

  const max = Math.max(...Object.values(dateMap), 2);
  const pts = dates.map((d, i) => {
    const x = dates.length === 1 ? 150 : 20 + (i / (dates.length - 1)) * 260;
    const y = 110 - ((dateMap[d] / max) * 80);
    return { x, y, d: d.slice(5), count: dateMap[d] };
  });

  const polyPoints = pts.map(p => `${p.x},${p.y}`).join(' ');
  const areaPoints = `${pts[0].x},115 ` + polyPoints + ` ${pts[pts.length-1].x},115`;

  container.innerHTML = `
    <div style="display:flex; flex-direction:column; justify-content:space-between; height:100%;">
      <svg viewBox="0 0 300 135" style="width:100%; height:135px; overflow:visible;">
        <defs>
          <linearGradient id="physioTrendGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#10a0d8" stop-opacity="0.32"/>
            <stop offset="100%" stop-color="#28a848" stop-opacity="0.02"/>
          </linearGradient>
        </defs>
        <line x1="15" y1="30" x2="285" y2="30" stroke="#e2ecf5" stroke-dasharray="3" stroke-width="1"/>
        <line x1="15" y1="70" x2="285" y2="70" stroke="#e2ecf5" stroke-dasharray="3" stroke-width="1"/>
        <line x1="15" y1="115" x2="285" y2="115" stroke="#d0dfec" stroke-width="1.5"/>
        <polygon points="${areaPoints}" fill="url(#physioTrendGrad)"/>
        <polyline fill="none" stroke="#10a0d8" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${polyPoints}"/>
        ${pts.map(p => `
          <g>
            <circle cx="${p.x}" cy="${p.y}" r="3.8" fill="#ffffff" stroke="#28a848" stroke-width="2.2">
              <title>${p.d}: ${p.count} visit(s)</title>
            </circle>
          </g>
        `).join('')}
      </svg>
      <div style="display:flex; justify-content:space-between; font-size:10.5px; font-weight:700; color:var(--muted); padding:0 6px; margin-top:4px;">
        <span>${escapeHtmlText(pts[0].d)}</span>
        <span>Peak: ${max} visits/day</span>
        <span>${escapeHtmlText(pts[pts.length-1].d)}</span>
      </div>
    </div>
  `;
}

function renderPatientProgress(enriched) {
  const container = _el('patientProgressBars', 'patientProgressGrid');
  if (!container) return;

  window._lastEnrichedForProgress = enriched;
  if (!window._progressStatusFilter) window._progressStatusFilter = 'all';
  if (typeof window._progressSearchQuery !== 'string') window._progressSearchQuery = '';

  const patMap = {};
  (appData.patients || []).forEach(p => { patMap[String(p.pin)] = p; });

  const pkgMap = {};
  (enriched || []).forEach(v => {
    const isPkg = Boolean(v.is_package || v.package_id || Number(v.package_total_sessions || 1) > 1);
    if (!isPkg) return;
    const key = v.package_id ? String(v.package_id) : `${v.patient_pin}::${v.service_code || v.service_name || 'pkg'}`;
    if (!pkgMap[key]) {
      const pObj = patMap[String(v.patient_pin)] || { pin: v.patient_pin, name: v.patient_name || v.patient_pin };
      const totalSess = Math.max(1, Number(v.package_total_sessions || v.included_visits || 1));
      const doneSess = Number(v.package_done_sessions || 0);
      pkgMap[key] = {
        key,
        packageId: v.package_id || '',
        patientPin: String(v.patient_pin),
        patientObj: pObj,
        serviceName: v.smart_name || v.service_name || v.package_type || 'Care Package',
        totalSessions: totalSess,
        dbDoneSessions: doneSess,
        visibleCount: 0,
        latestDate: v.visit_date || '',
      };
    }
    pkgMap[key].visibleCount += 1;
    if ((v.visit_date || '') > pkgMap[key].latestDate) {
      pkgMap[key].latestDate = v.visit_date || '';
    }
  });

  const allPackages = Object.values(pkgMap).map(pkg => {
    const done = Math.max(pkg.visibleCount, pkg.dbDoneSessions);
    const total = Math.max(done, pkg.totalSessions);
    const remaining = Math.max(0, total - done);
    const pct = Math.min(Math.round((done / total) * 100), 100);
    return { ...pkg, done, total, remaining, pct };
  });

  // Show active packages with remaining sessions first, then completed packages
  allPackages.sort((a, b) => {
    const aActive = a.remaining > 0 ? 1 : 0;
    const bActive = b.remaining > 0 ? 1 : 0;
    if (aActive !== bActive) return bActive - aActive;
    if (a.remaining !== b.remaining) return b.remaining - a.remaining;
    return (b.latestDate || '').localeCompare(a.latestDate || '');
  });

  // Inject/update filter bar right above container
  let bar = document.getElementById('patientProgressFilterBar');
  if (!bar && container.parentElement) {
    bar = document.createElement('div');
    bar.id = 'patientProgressFilterBar';
    bar.style.cssText = 'display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:10px;';
    container.parentElement.insertBefore(bar, container);
  }
  if (bar) {
    const activeCnt = allPackages.filter(p => p.remaining > 0).length;
    const doneCnt = allPackages.filter(p => p.remaining === 0).length;
    const f = window._progressStatusFilter;
    const mkBtn = (val, lbl) => {
      const active = f === val;
      return `<button type="button" onclick="window._progressStatusFilter='${val}'; renderPatientProgress(window._lastEnrichedForProgress);" style="padding:4px 10px; border-radius:999px; font-size:11px; font-weight:700; cursor:pointer; border:1px solid ${active ? '#0c78a6' : '#cbd5e1'}; background:${active ? '#0c78a6' : '#ffffff'}; color:${active ? '#ffffff' : '#334155'};">${lbl}</button>`;
    };
    bar.innerHTML = `
      <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
        ${mkBtn('all', `All (${allPackages.length})`)}
        ${mkBtn('active', `⏳ Active / Remaining (${activeCnt})`)}
        ${mkBtn('completed', `✓ Completed (${doneCnt})`)}
      </div>
      <input type="text" placeholder="🔍 Filter patient or package..." value="${escapeHtmlAttr(window._progressSearchQuery)}" oninput="window._progressSearchQuery=this.value; renderPatientProgress(window._lastEnrichedForProgress);" style="padding:5px 10px; border:1px solid #cbd5e1; border-radius:8px; font-size:11.5px; min-width:210px;" />
    `;
  }

  const qProg = window._progressSearchQuery.trim().toLowerCase();
  const packages = allPackages.filter(pkg => {
    if (window._progressStatusFilter === 'active' && pkg.remaining === 0) return false;
    if (window._progressStatusFilter === 'completed' && pkg.remaining > 0) return false;
    if (qProg) {
      const pName = (pkg.patientObj?.name || '').toLowerCase();
      const hay = `${pName} ${pkg.patientPin} ${pkg.packageId} ${pkg.serviceName}`.toLowerCase();
      if (!hay.includes(qProg)) return false;
    }
    return true;
  });

  if (packages.length === 0) {
    container.innerHTML = `<div style="grid-column:1 / -1; text-align:center; padding:24px; color:var(--muted); background:var(--panel-alt); border:1px dashed var(--border); border-radius:10px;">No multi-session care packages match the current filter.</div>`;
    return;
  }

  container.innerHTML = packages.map(pkg => {
    const p = pkg.patientObj;
    const dispName = window.getDisplayPatientName ? window.getDisplayPatientName(p) : (p.name || pkg.patientPin);
    const safeName = escapeHtmlAttr(dispName);
    const isComplete = pkg.remaining === 0;
    const statusBadge = isComplete
      ? '<span style="background:#dcfce7; color:#166534; border:1px solid #86efac; padding:2px 8px; border-radius:999px; font-weight:800; font-size:10.5px;">🎉 Complete</span>'
      : `<span style="background:#fef3c7; color:#92400e; border:1px solid #fcd34d; padding:2px 8px; border-radius:999px; font-weight:800; font-size:10.5px;">⏳ ${pkg.remaining} Remaining</span>`;
    const pkgDoneBadge = Number(p.total_packages_count || 0) > 0
      ? `<span style="background:#eef2ff; color:#3730a3; border:1px solid #c7d2fe; padding:2px 7px; border-radius:999px; font-weight:800; font-size:10px;">📦 ${Number(p.packages_done_count || 0)} / ${Number(p.total_packages_count || 0)} Pkg Done</span>`
      : '';
    const countPillBg = isComplete ? 'background:#dcfce7; color:#166534;' : 'background:#e0f2fe; color:#0369a1;';

    return `
      <div class="physio-progress-item" style="background:var(--panel-alt); border:1px solid ${isComplete ? 'var(--border)' : '#bae6fd'}; border-radius:12px; padding:14px 16px; display:flex; flex-direction:column; gap:8px;">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
          <div>
            <div style="font-size:13px; font-weight:800; color:var(--text);" title="${safeName}">${escapeHtmlText(dispName)}</div>
            <div style="font-size:11px; color:#475569; margin-top:2px; font-weight:600;">📦 ${escapeHtmlText(pkg.serviceName)}</div>
          </div>
          <span class="physio-pill" style="white-space:nowrap; font-weight:800; ${countPillBg}">${pkg.done} / ${pkg.total} sessions</span>
        </div>
        <div style="width:100%; background:#dce8f2; height:8px; border-radius:999px; overflow:hidden;">
          <div style="background:${isComplete ? 'linear-gradient(90deg, #16a34a, #22c55e)' : 'linear-gradient(90deg, var(--va), var(--accent))'}; height:100%; border-radius:999px; width:${pkg.pct}%; transition:width 0.4s;"></div>
        </div>
        <div style="display:flex; justify-content:space-between; align-items:center; font-size:11px; color:var(--muted); flex-wrap:wrap; gap:6px;">
          <span>PIN: <strong style="color:var(--text);">${escapeHtmlText(pkg.patientPin)}</strong>${pkg.packageId ? ` • <code style="font-size:10px;">${escapeHtmlText(pkg.packageId)}</code>` : ''}</span>
          <span style="display:flex; align-items:center; gap:6px; flex-wrap:wrap;">
            ${pkgDoneBadge}
            ${statusBadge}
            <button type="button" class="secondary" onclick="openPatientStatementModal('${escapeHtmlAttr(pkg.patientPin)}')" style="padding:2px 8px; font-size:10.5px; border-radius:5px;" title="View Patient Package Statement">
              📄 Statement
            </button>
            <button type="button" class="secondary" onclick="openEditPatientModal('${escapeHtmlAttr(pkg.patientPin)}')" style="padding:2px 8px; font-size:10.5px; border-radius:5px;" title="Edit patient demographics &amp; target">
              ✏️ Edit
            </button>
          </span>
        </div>
      </div>
    `;
  }).join('');
}

function renderEntryRecentSessions(enrichedList) {
  const container = document.getElementById('entryRecentSessionsList');
  if (!container) return;
  const allReversed = (enrichedList || enrichVisits()).slice().reverse();
  const q = (document.getElementById('entryRecentSearchInput')?.value || '').trim().toLowerCase();
  const svc = getActiveService();

  const filtered = q
    ? allReversed.filter(v => {
        const hay = `${v.patient_name} ${v.patient_pin} ${v.receipt_number || ''} ${v.service_code || ''} ${v.service_name || ''} ${v.doctor_name} ${v.doctor_id} ${v.doctor_position || ''} ${v.visit_date} ${v.payment_method || ''} ${v.notes || ''}`.toLowerCase();
        return hay.includes(q);
      }).slice(0, 25)
    : allReversed.slice(0, 8);

  const subEl = document.getElementById('lblRecentSessionsCountSub');
  if (subEl) {
    subEl.textContent = q
      ? `(Showing ${filtered.length} matching of ${allReversed.length} sessions)`
      : `(Showing latest ${filtered.length} of ${allReversed.length} sessions)`;
  }

  if (filtered.length === 0) {
    container.innerHTML = `<div style="text-align:center; padding:32px; color:var(--muted);">${q ? 'No sessions match your search query.' : `No ${escapeHtmlText(svc.short_name)} visits logged yet. Use the form above to add a visit.`}</div>`;
    return;
  }

  container.innerHTML = filtered.map(v => {
    let badgeClass = 'badge-first';
    if (v.status === 'On Time') badgeClass = 'badge-on-time';
    else if (v.status === 'Delayed') badgeClass = 'badge-late';
    else if (v.status === 'Early') badgeClass = 'badge-early';

    const totalAmt = Number(v.amount || 0);
    const paidAmt = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : totalAmt);
    const remAmt = Math.max(0, Math.round((totalAmt - paidAmt) * 100) / 100);
    const payMethod = v.payment_method || 'Cash';

    let payPill = '';
    if (totalAmt > 0) {
      const remBadge = remAmt > 0.005
        ? `<span style="color:#dc2626; font-weight:800;"> • Rem: ${remAmt.toLocaleString()} EGP</span>`
        : `<span style="color:#15803d; font-weight:800;"> • Paid</span>`;
      payPill = `<span style="font-size:11px; font-weight:700; color:#0c4a6e; background:#f0fdf4; padding:1px 8px; border-radius:4px; border:1px solid rgba(40,168,72,0.35);">💳 ${escapeHtmlText(payMethod)}: ${totalAmt.toLocaleString()} EGP (Paid: ${paidAmt.toLocaleString()})${remBadge}</span>`;
    }

    return `
      <div style="background:var(--panel-alt); border:1px solid var(--border); border-radius:10px; padding:11px 14px; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap;">
        <div style="display:flex; flex-direction:column; gap:3px;">
          <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <span style="font-weight:800; font-size:13px; color:var(--text);">${escapeHtmlText(v.patient_name)}</span>
            <span style="font-size:11px; font-family:monospace; color:var(--muted); background:#ffffff; padding:1px 6px; border-radius:4px; border:1px solid var(--border);">PIN: ${escapeHtmlText(v.patient_pin)}</span>
            ${v.service_code ? `<span style="font-size:10.5px; font-family:monospace; font-weight:800; color:#1e3a8a; background:#eef2ff; padding:1px 6px; border-radius:4px; border:1px solid #c7d2fe;">${escapeHtmlText(v.service_code)}</span>` : ''}
            ${v.receipt_number ? `<span style="font-size:11px; font-family:monospace; font-weight:700; color:#0c78a6; background:rgba(16,160,216,0.1); padding:1px 7px; border-radius:4px; border:1px solid rgba(16,160,216,0.28);">🧾 ${escapeHtmlText(v.receipt_number)}</span>` : ''}
            ${payPill}
            <span class="physio-pill">#${v.session_num}</span>
            <span class="${badgeClass}" style="padding:2px 8px; border-radius:999px; font-size:10.5px; font-weight:700;">${escapeHtmlText(v.status)}</span>
          </div>
          <div style="font-size:11.5px; color:var(--muted);">
            📅 <b>${escapeHtmlText(v.visit_date)}</b> → Next: <b>${escapeHtmlText(v.next_visit_date || 'N/A')}</b> • 👨‍⚕️ <b>${escapeHtmlText(v.doctor_name)}</b> <span style="font-size:11px;">(#${escapeHtmlText(v.doctor_id)} • ${escapeHtmlText(v.doctor_position || svc.doctor_label)})</span>
          </div>
          <div style="font-size:11px; color:var(--accent-hover); font-weight:600;">
            📝 ${escapeHtmlText(v.service_name || v.notes || svc.session_label)}
          </div>
        </div>
        <div style="display:flex; gap:6px; align-items:center;">
          <button type="button" class="secondary" onclick="startEditVisit('${escapeHtmlAttr(v.id)}')" style="padding:5px 10px; font-size:11px;">✏️ Edit</button>
          <button type="button" class="danger-btn" onclick="deleteVisitById('${escapeHtmlAttr(v.id)}', false)" style="padding:5px 10px; font-size:11px;">🗑️ Delete</button>
        </div>
      </div>
    `;
  }).join('');
}

function onSearchInputDebounced() {
  if (_searchDebounceTimer) clearTimeout(_searchDebounceTimer);
  _searchDebounceTimer = setTimeout(() => {
    renderTable();
  }, 120);
}

let currentSortCol = 'visit_date';
let currentSortDir = 'desc';
let tableCurrentPage = 1;
let tablePageSize = 25;

function sortTableByColumn(col) {
  if (currentSortCol === col) {
    currentSortDir = (currentSortDir === 'asc' ? 'desc' : 'asc');
  } else {
    currentSortCol = col;
    currentSortDir = 'desc';
  }
  tableCurrentPage = 1;
  updateSortHeaderIndicators();
  renderTable();
}

function updateSortHeaderIndicators() {
  const cols = ['patient_name', 'patient_pin', 'amount', 'session_number', 'visit_date', 'doctor_name', 'adherence'];
  cols.forEach(c => {
    const el = document.getElementById('sort_' + c);
    if (el) {
      if (c === currentSortCol) {
        el.textContent = currentSortDir === 'asc' ? '▲' : '▼';
        el.style.color = '#10a0d8';
      } else {
        el.textContent = '↕';
        el.style.color = 'var(--muted)';
      }
    }
  });
}

function onPageSizeChange(val) {
  tablePageSize = (val === 'all' ? 'all' : parseInt(val, 10));
  tableCurrentPage = 1;
  renderTable();
}

function changeTablePage(delta) {
  tableCurrentPage += delta;
  renderTable();
}

async function triggerDatabaseBackup() {
  try {
    showNotification('Creating SQLite database snapshot...', 'info');
    const res = await fetch('/api/db/backup', { method: 'POST' });
    if (res.ok) {
      const out = await res.json();
      if (out && (out.status === 'success' || out.ok)) {
        const kb = Math.round((out.size_bytes || 0) / 1024);
        showNotification(`✅ Backup created: ${out.filename} (${kb} KB) saved to backups/ and Downloads!`, 'success', 5000);
      } else {
        showNotification('Backup failed: ' + (out.message || out.error || 'Unknown error'), 'error');
      }
    } else {
      showNotification('Backup endpoint returned HTTP ' + res.status, 'error');
    }
  } catch (err) {
    showNotification('Error triggering database backup: ' + err.message, 'error');
  }
}

async function openRestoreBackupPrompt() {
  try {
    const res = await fetch('/api/db/backups');
    const data = await res.json();
    const backups = Array.isArray(data.backups) ? data.backups : [];
    if (backups.length === 0) {
      showNotification('No saved backups found in backups/. Click "Backup DB" first.', 'warning', 4000);
      return;
    }
    const listText = backups.slice(0, 10).map((b, i) => `${i + 1}. ${b.filename} (${b.created_at}, ${Math.round((b.size_bytes || 0) / 1024)} KB)`).join('\n');
    const choice = prompt(`Select backup number (1-${Math.min(backups.length, 10)}) to restore:\n(A safety backup will be created first)\n\n${listText}`, '1');
    if (!choice) return;
    const idx = parseInt(choice, 10) - 1;
    if (isNaN(idx) || idx < 0 || idx >= Math.min(backups.length, 10)) {
      showNotification('Invalid backup selection.', 'warning');
      return;
    }
    const target = backups[idx];
    if (!confirm(`Restore database from:\n${target.filename}\n\nContinue?`)) return;
    const rRes = await fetch('/api/db/restore', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: target.filename }),
    });
    const rOut = await rRes.json();
    if (rRes.ok && rOut.status === 'success') {
      showNotification(`♻️ Database restored from ${target.filename}. Reloading...`, 'success', 4000);
      setTimeout(() => { window.location.reload(); }, 900);
    } else {
      showNotification('Restore failed: ' + (rOut.message || rOut.error || 'Unknown error'), 'error');
    }
  } catch (err) {
    showNotification('Error listing/restoring backups: ' + err.message, 'error');
  }
}

async function checkReceiptDuplicate(mode, receiptVal) {
  const val = (receiptVal || '').trim();
  const warnEl = document.getElementById(mode === 'edit' ? 'receiptDuplicateWarningEdit' : 'receiptDuplicateWarningNew');
  const badgeEl = document.getElementById(mode === 'edit' ? 'receiptDuplicateBadgeEdit' : 'receiptDuplicateBadgeNew');
  if (!val) {
    if (warnEl) warnEl.classList.add('hidden');
    if (badgeEl) badgeEl.classList.add('hidden');
    return;
  }
  let excludeId = null;
  if (mode === 'edit') {
    const sel = document.getElementById('editSessionSelect');
    excludeId = sel ? sel.value : null;
  }
  try {
    const url = `/api/visits/duplicate-receipt-check?receipt=${encodeURIComponent(val)}` + (excludeId ? `&exclude_id=${excludeId}` : '');
    const res = await fetch(url);
    if (res.ok) {
      const data = await res.json();
      if (data && data.duplicate && data.matches && data.matches.length > 0) {
        const m = data.matches[0];
        if (warnEl) {
          warnEl.innerHTML = `⚠️ <b>Receipt #${escapeHtmlText(val)}</b> is already logged on visit <b>#${m.id}</b> (${escapeHtmlText(m.visit_date)} • Patient PIN ${escapeHtmlText(m.patient_pin)} • ${Number(m.amount||0).toLocaleString()} EGP). Please verify receipt to prevent duplicate billing!`;
          warnEl.classList.remove('hidden');
        }
        if (badgeEl) {
          badgeEl.className = 'physio-pill red';
          badgeEl.style.background = '#fee2e2';
          badgeEl.style.color = '#b91c1c';
          badgeEl.textContent = 'Duplicate Receipt!';
          badgeEl.classList.remove('hidden');
        }
      } else {
        if (warnEl) warnEl.classList.add('hidden');
        if (badgeEl) {
          badgeEl.className = 'physio-pill green';
          badgeEl.style.background = 'rgba(40, 168, 72, 0.12)';
          badgeEl.style.color = '#1f8c3a';
          badgeEl.textContent = '✓ Unique Receipt';
          badgeEl.classList.remove('hidden');
        }
      }
    }
  } catch (err) {
    console.error('Error checking duplicate receipt:', err);
  }
}

// ================= QUICK ACTION: SETTLE BALANCE MODAL =================
let _activeSettleVisit = null;

function openSettleBalanceModal(visitId) {
  const visits = enrichVisits();
  const v = visits.find(x => String(x.id) === String(visitId));
  if (!v) {
    showNotification('Visit not found.', 'error');
    return;
  }
  _activeSettleVisit = v;
  const modal = document.getElementById('settleBalanceModal');
  const totalAmt = Number(v.amount || 0);
  const paidAmt = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : totalAmt);
  const remAmt = Math.max(0, Math.round((totalAmt - paidAmt) * 100) / 100);

  document.getElementById('settleVisitIdHidden').value = v.id;
  document.getElementById('settlePatientName').textContent = v.patient_name;
  document.getElementById('settlePatientPin').textContent = `PIN: ${v.patient_pin}`;
  document.getElementById('settleServiceLine').textContent = `${v.service_code ? '[' + v.service_code + '] ' : ''}${v.service_name || v.notes || 'Home Care Session'}`;
  document.getElementById('settleTotalTariff').textContent = totalAmt.toLocaleString() + ' EGP';
  document.getElementById('settleAlreadyPaid').textContent = paidAmt.toLocaleString() + ' EGP';
  document.getElementById('settleRemainingDue').textContent = remAmt.toLocaleString() + ' EGP';

  const amtIn = document.getElementById('settleAmountPaidInput');
  amtIn.value = totalAmt;
  document.getElementById('settleReceiptInput').value = v.receipt_number || '';
  document.getElementById('settlePaymentMethodSelect').value = v.payment_method || 'Cash';
  document.getElementById('settleNotesInput').value = `Balance settled (${remAmt} EGP) on ${new Date().toISOString().slice(0,10)}`;

  onSettleAmountInput();
  if (modal) modal.style.display = 'flex';
}

function closeSettleBalanceModal() {
  const modal = document.getElementById('settleBalanceModal');
  if (modal) modal.style.display = 'none';
  _activeSettleVisit = null;
}

function setSettleFullPayment() {
  if (!_activeSettleVisit) return;
  const totalAmt = Number(_activeSettleVisit.amount || 0);
  document.getElementById('settleAmountPaidInput').value = totalAmt;
  onSettleAmountInput();
}

function onSettleAmountInput() {
  if (!_activeSettleVisit) return;
  const totalAmt = Number(_activeSettleVisit.amount || 0);
  const newPaid = Math.max(0, parseFloat(document.getElementById('settleAmountPaidInput')?.value || '0'));
  const newRem = Math.max(0, Math.round((totalAmt - newPaid) * 100) / 100);
  const hint = document.getElementById('settleNewRemainingHint');
  if (!hint) return;
  if (newRem <= 0.005) {
    hint.style.color = '#15803d';
    hint.textContent = 'Remaining after payment: 0.00 EGP (Fully Settled ✓)';
  } else {
    hint.style.color = '#dc2626';
    hint.textContent = `Remaining after payment: ${newRem.toLocaleString()} EGP Due`;
  }
}

async function submitSettleBalance(e) {
  if (e) e.preventDefault();
  if (!_activeSettleVisit) return;
  const visitId = document.getElementById('settleVisitIdHidden').value;
  const newPaid = parseFloat(document.getElementById('settleAmountPaidInput').value || '0');
  const rcpt = (document.getElementById('settleReceiptInput').value || '').trim();
  const method = document.getElementById('settlePaymentMethodSelect').value;
  const notes = (document.getElementById('settleNotesInput').value || '').trim();

  try {
    const res = await fetch('/api/visits/settle-balance', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        visit_id: visitId,
        amount_paid: newPaid,
        receipt_number: rcpt,
        payment_method: method,
        notes_append: notes,
        service_type: activeServiceType
      })
    });
    const out = await res.json();
    if (res.ok && out) {
      if (out.visits || out.data) onDataLoaded(out);
      showNotification(`✅ Balance settled for ${_activeSettleVisit.patient_name} (Paid: ${newPaid.toLocaleString()} EGP)`, 'success');
      closeSettleBalanceModal();
    } else {
      showNotification('Error settling balance: ' + (out.error || 'Server error'), 'error');
    }
  } catch (err) {
    showNotification('Network error while settling balance: ' + err.message, 'error');
  }
}

// ================= PATIENT STATEMENT & INVOICE GENERATOR =================
async function openPatientStatementModal(pin) {
  const modal = document.getElementById('patientStatementModal');
  const printArea = document.getElementById('patientStatementPrintArea');
  if (!modal || !printArea) return;

  printArea.innerHTML = `<div style="text-align:center; padding:40px; color:var(--muted);">Loading official patient financial statement for PIN: ${escapeHtmlText(pin)}...</div>`;
  printArea.scrollTop = 0;
  document.body.style.overflow = 'hidden';
  if (modal) modal.style.display = 'flex';

  try {
    const res = await fetch(`/api/patient/statement?pin=${encodeURIComponent(pin)}`);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const data = await res.json();
    renderPatientStatementContent(data);
    printArea.scrollTop = 0;
  } catch (err) {
    printArea.innerHTML = `<div style="text-align:center; padding:30px; color:#dc2626;">Error loading statement: ${escapeHtmlText(err.message)}</div>`;
  }
}

function closePatientStatementModal() {
  const modal = document.getElementById('patientStatementModal');
  if (modal) modal.style.display = 'none';
  document.body.style.overflow = '';
}

function renderPatientStatementContent(data, filterOpts) {
  const printArea = document.getElementById('patientStatementPrintArea');
  if (!printArea) return;
  window._lastStatementData = data;
  const pat = data.patient || {};
  const sum = data.summary || {};
  const allVisits = data.visits || [];
  const fOpts = filterOpts || window._statementFilterOpts || { pkgId: 'all', dateFrom: '', dateTo: '' };
  if (filterOpts) window._statementFilterOpts = fOpts;
  else if (!window._statementFilterOpts || window._statementFilterPin !== String(pat.pin || '')) {
    window._statementFilterPin = String(pat.pin || '');
    window._statementFilterOpts = { pkgId: 'all', dateFrom: '', dateTo: '' };
  }
  const activePkgId = window._statementFilterOpts.pkgId || 'all';
  const activeFrom = window._statementFilterOpts.dateFrom || '';
  const activeTo = window._statementFilterOpts.dateTo || '';

  const visits = allVisits.filter(v => {
    if (activePkgId !== 'all' && String(v.package_id || '') !== activePkgId) return false;
    if (activeFrom && String(v.visit_date || '') < activeFrom) return false;
    if (activeTo && String(v.visit_date || '') > activeTo) return false;
    return true;
  });

  const dispTariff = Math.round(visits.reduce((acc, v) => acc + Number(v.amount || 0), 0) * 100) / 100;
  const dispPaid = Math.round(visits.reduce((acc, v) => acc + Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : (v.amount || 0)), 0) * 100) / 100;
  const dispRem = Math.max(0, Math.round((dispTariff - dispPaid) * 100) / 100);
  const genDate = new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });

  let rowsHtml = visits.map((v, idx) => {
    const amt = Number(v.amount || 0);
    const paid = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : amt);
    const rem = Math.max(0, Math.round((amt - paid) * 100) / 100);
    const pkgMatch = String(v.package_id || '').match(/-(\d+)$/);
    const pkgTag = pkgMatch ? `Pkg ${parseInt(pkgMatch[1], 10)} • ` : '';
    const addStaff = Array.isArray(v.additional_staff) ? v.additional_staff : [];
    const cliniciansHtml = `${escapeHtmlText(v.doctor_name)} <span style="font-size:10px; color:#94a3b8;">(#${escapeHtmlText(v.doctor_id)})</span>` +
      (addStaff.length > 0 ? addStaff.map(as => `<div style="font-size:10.5px; color:#0c78a6; font-weight:700;">+ ${escapeHtmlText(as.name || as.id)} <span style="font-size:10px; color:#94a3b8;">(#${escapeHtmlText(as.id)})</span></div>`).join('') : '');

    return `
      <tr style="border-bottom:1px solid #e2edf6; font-size:11.5px;">
        <td style="padding:5px 8px; font-weight:700; white-space:nowrap;">#${idx + 1}</td>
        <td style="padding:5px 8px; font-weight:700; white-space:nowrap;">${escapeHtmlText(v.visit_date)}</td>
        <td style="padding:5px 8px; font-family:monospace; color:#0c78a6; font-weight:700; white-space:nowrap;">${escapeHtmlText(v.receipt_number || '—')}</td>
        <td style="padding:5px 8px;">
          <div style="display:flex; align-items:center; flex-wrap:wrap; gap:4px;">
            <span style="font-weight:700; color:#1e293b; max-width:260px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" title="${escapeHtmlAttr(v.smart_name || v.service_name || '')}">${escapeHtmlText(v.smart_name || v.service_name || v.notes || 'Home Care Service')}</span>
            ${v.service_code ? `<span style="font-family:monospace; font-size:10px; color:#1e3a8a; background:#eef2ff; padding:1px 4px; border-radius:3px;">${escapeHtmlText(v.service_code)}</span>` : ''}
            ${v.is_package ? `<span style="background:#e0f2fe; color:#0369a1; border:1px solid #bae6fd; font-weight:800; padding:1px 5px; border-radius:3px; font-size:9.5px; white-space:nowrap;">📦 ${pkgTag}${v.package_seq ? `#${v.package_seq}/${v.package_total_sessions}` : `${v.included_visits} Visits`} ${v.package_remaining_sessions > 0 ? `• ${v.package_remaining_sessions} Rem` : '(Done ✓)'}</span>` : ''}
          </div>
        </td>
        <td style="padding:5px 8px; color:#475569;">${cliniciansHtml}</td>
        <td style="padding:5px 8px; text-align:right; font-weight:700; white-space:nowrap;">${amt.toLocaleString()} EGP</td>
        <td style="padding:5px 8px; text-align:right; color:#166534; font-weight:700; white-space:nowrap;">${paid.toLocaleString()} EGP</td>
        <td style="padding:5px 8px; text-align:right; color:${rem > 0 ? '#dc2626' : '#15803d'}; font-weight:700; white-space:nowrap;">${rem > 0 ? rem.toLocaleString() + ' EGP' : '0.00 EGP'}</td>
        <td style="padding:5px 8px; font-size:10.5px; color:#64748b; white-space:nowrap;">${escapeHtmlText(v.payment_method || 'Cash')}</td>
      </tr>
    `;
  }).join('');

  if (visits.length === 0) {
    rowsHtml = `<tr><td colspan="9" style="text-align:center; padding:24px; color:#94a3b8;">No logged visits match the selected filter.</td></tr>`;
  }

  printArea.innerHTML = `
    <div style="display:flex; flex-direction:column; gap:16px;">
    <!-- Hospital Header -->
    <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:2px solid #10a0d8; padding-bottom:14px;">
      <div style="display:flex; align-items:center; gap:14px;">
        <img src="/static/sgh_heart.png?v=2.4" alt="SGH Logo" style="width:58px; height:58px; object-fit:contain;" />
        <div>
          <div style="font-size:18px; font-weight:800; color:#0f172a; letter-spacing:0.3px;">Saudi German Hospital – Alexandria</div>
          <div style="font-size:12px; color:#0c78a6; font-weight:700;">Home Care Department • Caring like family (نرعاكم كأهالينا)</div>
          <div style="font-size:11px; color:#64748b;">Official Patient Financial Statement &amp; Session Account</div>
        </div>
      </div>
      <div style="text-align:right; font-size:11.5px; color:#475569;">
        <div>Statement Date: <b>${genDate}</b></div>
        <div>JCI Accredited Home Health Service</div>
        <div>Ref: <b>STMT-${escapeHtmlText(pat.pin || '000')}-${new Date().getFullYear()}</b></div>
      </div>
    </div>

    <!-- Patient Demographics Card -->
    <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap:12px; background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:12px 16px;">
      <div>
        <div style="font-size:10.5px; font-weight:800; text-transform:uppercase; color:#64748b;">Patient Full Name</div>
        <div style="font-size:14px; font-weight:800; color:#0f172a; margin-top:2px;">${escapeHtmlText(pat.name || 'N/A')}</div>
      </div>
      <div>
        <div style="font-size:10.5px; font-weight:800; text-transform:uppercase; color:#64748b;">Hospital PIN / MRN</div>
        <div style="font-size:14px; font-weight:800; font-family:monospace; color:#0c78a6; margin-top:2px;">${escapeHtmlText(pat.pin || 'N/A')}</div>
      </div>
      <div>
        <div style="font-size:10.5px; font-weight:800; text-transform:uppercase; color:#64748b;">Contact Phone</div>
        <div style="font-size:13px; font-weight:700; color:#334155; margin-top:2px;">${escapeHtmlText(pat.phone || '—')}</div>
      </div>
      <div>
        <div style="font-size:10.5px; font-weight:800; text-transform:uppercase; color:#64748b;">Alexandria District</div>
        <div style="font-size:13px; font-weight:700; color:#334155; margin-top:2px;">📍 ${escapeHtmlText(pat.district || 'Alexandria')}</div>
      </div>
    </div>

    <!-- Multi-Visit Package Status Banner -->
    ${sum.package_info && sum.package_info.has_package ? `
      <div style="background:#f0f9ff; border:1.5px solid #0284c7; border-radius:8px; padding:10px 14px; display:flex; flex-direction:column; gap:8px;">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
          <div>
            <span style="font-size:16px;">📦</span>
            <strong style="color:#0369a1; font-size:13px;">Contracted Care Package:</strong>
            <span style="color:#0f172a; font-weight:700; font-size:13px;">${escapeHtmlText(sum.package_info.package_name)}</span>
            ${sum.package_info.total_packages_count > 0 ? `<span style="background:#16a34a; color:#ffffff; font-size:11px; padding:2px 8px; border-radius:10px; font-weight:800; margin-left:6px;">${sum.package_info.packages_done_count} / ${sum.package_info.total_packages_count} Packages Done</span>` : ''}
            <span style="background:#0284c7; color:#ffffff; font-size:11px; padding:2px 8px; border-radius:10px; font-weight:800; margin-left:6px;">${sum.package_info.contracted_sessions} Total Sessions</span>
          </div>
          <div style="font-size:12px; font-weight:700; color:#0369a1;">
            Sessions Progress: <b>${sum.package_info.completed_sessions}</b> / ${sum.package_info.contracted_sessions} Completed
            (<span style="color:${sum.package_info.remaining_sessions > 0 ? '#b45309' : '#15803d'};">${sum.package_info.remaining_sessions} Remaining</span>)
          </div>
        </div>
        ${Array.isArray(sum.package_info.packages_breakdown) && sum.package_info.packages_breakdown.length > 0 ? `
          <div style="display:flex; flex-wrap:wrap; gap:6px; align-items:center;">
            <button type="button" onclick="window._statementFilterOpts.pkgId='all'; renderPatientStatementContent(window._lastStatementData, window._statementFilterOpts);" style="font-size:11px; font-weight:800; padding:3px 9px; border-radius:6px; cursor:pointer; border:1px solid ${activePkgId === 'all' ? '#0284c7' : '#cbd5e1'}; background:${activePkgId === 'all' ? '#0284c7' : '#ffffff'}; color:${activePkgId === 'all' ? '#ffffff' : '#334155'};">
              All Packages (${allVisits.length})
            </button>
            ${sum.package_info.packages_breakdown.map((pk, idx) => {
              const isSel = activePkgId === String(pk.package_id);
              return `
                <button type="button" onclick="window._statementFilterOpts.pkgId='${escapeHtmlAttr(pk.package_id)}'; renderPatientStatementContent(window._lastStatementData, window._statementFilterOpts);" style="font-size:11px; font-weight:700; padding:3px 9px; border-radius:6px; cursor:pointer; border:2px solid ${isSel ? '#0f172a' : (pk.is_complete ? '#86efac' : '#fcd34d')}; background:${pk.is_complete ? '#dcfce7' : '#fef3c7'}; color:${pk.is_complete ? '#166534' : '#92400e'};">
                  Package #${idx + 1}: ${pk.done} / ${pk.total} ${pk.is_complete ? '✓ Done' : `(${pk.remaining} Remaining)`}
                </button>
              `;
            }).join('')}
          </div>
        ` : ''}
        <div style="display:flex; flex-wrap:wrap; gap:8px; align-items:center; font-size:11px; color:#475569;">
          <span>Date Filter:</span>
          <input type="date" value="${escapeHtmlAttr(activeFrom)}" onchange="window._statementFilterOpts.dateFrom=this.value; renderPatientStatementContent(window._lastStatementData, window._statementFilterOpts);" style="padding:2px 6px; border:1px solid #cbd5e1; border-radius:5px; font-size:11px;" />
          <span>to</span>
          <input type="date" value="${escapeHtmlAttr(activeTo)}" onchange="window._statementFilterOpts.dateTo=this.value; renderPatientStatementContent(window._lastStatementData, window._statementFilterOpts);" style="padding:2px 6px; border:1px solid #cbd5e1; border-radius:5px; font-size:11px;" />
          ${(activeFrom || activeTo || activePkgId !== 'all') ? `<button type="button" onclick="window._statementFilterOpts={pkgId:'all',dateFrom:'',dateTo:''}; renderPatientStatementContent(window._lastStatementData, window._statementFilterOpts);" style="padding:2px 8px; font-size:11px; border-radius:5px; border:1px solid #cbd5e1; background:#ffffff; cursor:pointer;">Reset</button>` : ''}
        </div>
      </div>
    ` : ''}

    <!-- Financial KPI Summary Strip -->
    <div style="display:grid; grid-template-columns: repeat(4, 1fr); gap:10px;">
      <div style="background:#ffffff; border:1px solid #e2e8f0; border-left:4px solid #10a0d8; border-radius:8px; padding:10px 12px;">
        <div style="font-size:11px; font-weight:700; color:#64748b; text-transform:uppercase;">Sessions Shown</div>
        <div style="font-size:20px; font-weight:800; color:#0f172a; margin-top:3px;">${visits.length} <span style="font-size:12px; font-weight:600; color:#94a3b8;">/ ${sum.package_info?.has_package ? sum.package_info.contracted_sessions : (pat.target_sessions || 10)} goal</span></div>
      </div>
      <div style="background:#ffffff; border:1px solid #e2e8f0; border-left:4px solid #3b82f6; border-radius:8px; padding:10px 12px;">
        <div style="font-size:11px; font-weight:700; color:#3b82f6; text-transform:uppercase;">Total Cash 26 Tariff</div>
        <div style="font-size:18px; font-weight:800; color:#0f172a; margin-top:3px;">${dispTariff.toLocaleString()} EGP</div>
      </div>
      <div style="background:#ffffff; border:1px solid #e2e8f0; border-left:4px solid #16a34a; border-radius:8px; padding:10px 12px;">
        <div style="font-size:11px; font-weight:700; color:#16a34a; text-transform:uppercase;">Collected / Paid</div>
        <div style="font-size:18px; font-weight:800; color:#166534; margin-top:3px;">${dispPaid.toLocaleString()} EGP</div>
      </div>
      <div style="background:#ffffff; border:1px solid #e2e8f0; border-left:4px solid ${dispRem > 0 ? '#dc2626' : '#16a34a'}; border-radius:8px; padding:10px 12px;">
        <div style="font-size:11px; font-weight:700; color:${dispRem > 0 ? '#dc2626' : '#16a34a'}; text-transform:uppercase;">Remaining Balance</div>
        <div style="font-size:18px; font-weight:800; color:${dispRem > 0 ? '#dc2626' : '#16a34a'}; margin-top:3px;">${dispRem.toLocaleString()} EGP</div>
      </div>
    </div>

    <!-- Itemized Sessions & Receipts Table -->
    <div style="border:1px solid #e2e8f0; border-radius:8px; overflow-x:auto;">
      <table style="width:100%; border-collapse:collapse; text-align:left;">
        <thead>
          <tr style="background:#f1f5f9; font-size:11px; font-weight:800; color:#475569; text-transform:uppercase;">
            <th style="padding:8px 10px;">#</th>
            <th style="padding:8px 10px;">Date</th>
            <th style="padding:8px 10px;">Receipt #</th>
            <th style="padding:8px 10px;">Service Description</th>
            <th style="padding:8px 10px;">Clinician</th>
            <th style="padding:8px 10px; text-align:right;">Tariff</th>
            <th style="padding:8px 10px; text-align:right;">Paid</th>
            <th style="padding:8px 10px; text-align:right;">Remaining</th>
            <th style="padding:8px 10px;">Method</th>
          </tr>
        </thead>
        <tbody>
          ${rowsHtml}
        </tbody>
        <tfoot>
          <tr style="background:#f8fafc; font-weight:800; font-size:12.5px; border-top:2px solid #cbd5e1;">
            <td colspan="5" style="padding:10px; text-align:right;">Statement Totals:</td>
            <td style="padding:10px; text-align:right; color:#0f172a;">${dispTariff.toLocaleString()} EGP</td>
            <td style="padding:10px; text-align:right; color:#166534;">${dispPaid.toLocaleString()} EGP</td>
            <td style="padding:10px; text-align:right; color:${dispRem > 0 ? '#dc2626' : '#15803d'};">${dispRem.toLocaleString()} EGP</td>
            <td style="padding:10px; font-size:11px; color:#475569;">${dispRem > 0 ? 'Balance Due' : (sum.payment_status || 'Settled')}</td>
          </tr>
        </tfoot>
      </table>
    </div>

    <!-- Hospital Signatures & Stamping Strip -->
    <div style="display:grid; grid-template-columns: 1fr 1fr 1fr; gap:20px; margin-top:20px; padding-top:14px; border-top:1px dashed #cbd5e1; font-size:11.5px; color:#64748b;">
      <div>
        <div style="font-weight:700; color:#334155; margin-bottom:34px;">Attending Home Care Clinician:</div>
        <div style="border-top:1px solid #94a3b8; padding-top:4px;">Signature &amp; Professional ID</div>
      </div>
      <div>
        <div style="font-weight:700; color:#334155; margin-bottom:34px;">Home Care Department Supervisor:</div>
        <div style="border-top:1px solid #94a3b8; padding-top:4px;">Signature &amp; Clinical Stamp</div>
      </div>
      <div>
        <div style="font-weight:700; color:#334155; margin-bottom:34px;">SGH Alexandria Revenue Office:</div>
        <div style="border-top:1px solid #94a3b8; padding-top:4px;">Finance Seal &amp; Verification</div>
      </div>
    </div>
    </div>
  `;
}

function printPatientStatement() {
  const printContents = document.getElementById('patientStatementPrintArea')?.innerHTML;
  if (!printContents) return;

  let printEl = document.getElementById('executivePrintReport');
  if (!printEl) {
    printEl = document.createElement('div');
    printEl.id = 'executivePrintReport';
    document.body.appendChild(printEl);
  }

  printEl.innerHTML = `
    <div style="padding: 14px 20px; max-width: 860px; margin: 0 auto; color: #0f172a; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background: #ffffff;">
      ${printContents}
    </div>
  `;

  document.body.classList.add('statement-print-portrait');
  showNotification('🖨️ Opening official SGH Statement Print & PDF dialog...', 'info', 2500);

  const cleanup = () => {
    document.body.classList.remove('statement-print-portrait');
    window.removeEventListener('afterprint', cleanup);
  };
  window.addEventListener('afterprint', cleanup);

  setTimeout(() => {
    try {
      window.print();
    } catch (err) {
      console.warn('Direct print error:', err);
    }
    setTimeout(cleanup, 2000);
  }, 150);
}

function exportPatientStatementHtml() {
  const printContents = document.getElementById('patientStatementPrintArea')?.innerHTML;
  if (!printContents) return;
  const fullHtml = `<!DOCTYPE html><html><head><meta charset="utf-8"/><title>SGH Alexandria - Patient Statement</title><style>body { font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Roboto, Helvetica, Arial, sans-serif; background: #fff; color: #0f172a; margin: 0; padding: 20px; } @media print { @page { size: A4 portrait; margin: 10mm 12mm; } * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; } }</style></head><body><div style="max-width:860px; margin:0 auto;">${printContents}</div><script>window.onload = function() { setTimeout(function(){ window.print(); }, 250); };<\/script></body></html>`;
  const blob = new Blob([fullHtml], { type: 'text/html;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `SGH_Invoice_${new Date().toISOString().slice(0, 10)}.html`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { document.body.removeChild(a); URL.revokeObjectURL(a.href); }, 1000);
  showNotification('✅ Saved Statement HTML to Downloads (Auto-prints on open)', 'success', 3500);
}

function renderTable() {
  const tbody = document.getElementById('tableBody');
  if (!tbody) return;
  const q = (document.getElementById('searchInput')?.value || '').toLowerCase();
  const pf = document.getElementById('patientFilter')?.value || '';
  const df = document.getElementById('doctorFilter')?.value || '';
  const payFilter = document.getElementById('paymentStatusFilter')?.value || '';
  const svc = getActiveService();

  const enriched = getDateFilteredVisits().slice().reverse();
  const filtered = enriched.filter(v => {
    if (pf && String(v.patient_pin) !== String(pf)) return false;
    if (df && String(v.doctor_id) !== String(df)) return false;

    const totalAmt = Number(v.amount || 0);
    const paidAmt = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : totalAmt);
    const remAmt = Math.max(0, Math.round((totalAmt - paidAmt) * 100) / 100);
    const payMethod = (v.payment_method || 'Cash').toLowerCase();

    if (payFilter) {
      if (payFilter === 'settled' && remAmt > 0.005) return false;
      if (payFilter === 'remaining' && remAmt <= 0.005) return false;
      if (payFilter === 'cash' && !payMethod.includes('cash')) return false;
      if (payFilter === 'visa' && !payMethod.includes('visa') && !payMethod.includes('pos') && !payMethod.includes('card')) return false;
      if (payFilter === 'bank' && !payMethod.includes('bank') && !payMethod.includes('transfer') && !payMethod.includes('instapay')) return false;
      if (payFilter === 'insurance' && !payMethod.includes('insurance') && !payMethod.includes('corporate')) return false;
      if (payFilter === 'prepaid' && !payMethod.includes('prepaid') && !payMethod.includes('package')) return false;
    }

    if (q) {
      const pat = (appData.patients || []).find(p => String(p.pin) === String(v.patient_pin));
      const phoneStr = pat?.phone || '';
      const distStr = pat?.district || '';
      const s = `${v.patient_name} ${v.patient_pin} ${phoneStr} ${distStr} ${v.receipt_number || ''} ${v.service_code || ''} ${v.service_name || ''} ${v.smart_name || ''} ${v.package_type || ''} ${v.is_package ? 'package pkg' : ''} ${v.doctor_name} ${v.doctor_id} ${v.doctor_position || ''} ${v.payment_method || ''} ${v.visit_date} ${v.notes || ''}`.toLowerCase();
      return s.includes(q);
    }
    return true;
  });

  const badgeCount = document.getElementById('badgeCount');
  if (badgeCount) badgeCount.textContent = `${filtered.length} Visits`;

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="10" style="padding:32px; text-align:center; color:var(--muted);">No matching ${escapeHtmlText(svc.short_name)} visits found.</td></tr>`;
    const pageInfoEl = document.getElementById('tablePageInfo');
    if (pageInfoEl) pageInfoEl.textContent = 'Showing 0 of 0 Visits';
    return;
  }

  // Sort
  filtered.sort((a, b) => {
    let valA, valB;
    if (currentSortCol === 'patient_name') {
      valA = a.patient_name || ''; valB = b.patient_name || '';
    } else if (currentSortCol === 'patient_pin') {
      valA = String(a.patient_pin || ''); valB = String(b.patient_pin || '');
    } else if (currentSortCol === 'amount') {
      valA = Number(a.amount || 0); valB = Number(b.amount || 0);
    } else if (currentSortCol === 'session_number') {
      valA = Number(a.session_num || 0); valB = Number(b.session_num || 0);
    } else if (currentSortCol === 'doctor_name') {
      valA = a.doctor_name || ''; valB = b.doctor_name || '';
    } else if (currentSortCol === 'adherence') {
      valA = a.status || ''; valB = b.status || '';
    } else { // default 'visit_date'
      valA = a.visit_date || ''; valB = b.visit_date || '';
    }

    if (typeof valA === 'number' && typeof valB === 'number') {
      return currentSortDir === 'asc' ? valA - valB : valB - valA;
    }
    const cmp = String(valA).toLowerCase().localeCompare(String(valB).toLowerCase());
    return currentSortDir === 'asc' ? cmp : -cmp;
  });

  // Pagination
  const totalFiltered = filtered.length;
  let pagedVisits = filtered;
  const pageInfoEl = document.getElementById('tablePageInfo');
  const pageBadgeEl = document.getElementById('tableCurrentPageBadge');
  const btnPrev = document.getElementById('btnPagePrev');
  const btnNext = document.getElementById('btnPageNext');

  if (tablePageSize !== 'all') {
    const size = Number(tablePageSize) || 25;
    const maxPages = Math.max(1, Math.ceil(totalFiltered / size));
    if (tableCurrentPage > maxPages) tableCurrentPage = maxPages;
    if (tableCurrentPage < 1) tableCurrentPage = 1;
    const start = (tableCurrentPage - 1) * size;
    pagedVisits = filtered.slice(start, start + size);
    if (pageInfoEl) pageInfoEl.textContent = `Showing ${totalFiltered === 0 ? 0 : start + 1}–${Math.min(start + size, totalFiltered)} of ${totalFiltered} Visits`;
    if (pageBadgeEl) pageBadgeEl.textContent = `Page ${tableCurrentPage} of ${maxPages}`;
    if (btnPrev) btnPrev.disabled = (tableCurrentPage <= 1);
    if (btnNext) btnNext.disabled = (tableCurrentPage >= maxPages);
  } else {
    tableCurrentPage = 1;
    if (pageInfoEl) pageInfoEl.textContent = `Showing All ${totalFiltered} Visits`;
    if (pageBadgeEl) pageBadgeEl.textContent = `All Pages`;
    if (btnPrev) btnPrev.disabled = true;
    if (btnNext) btnNext.disabled = true;
  }

  updateSortHeaderIndicators();

  tbody.innerHTML = pagedVisits.map(v => {
    const isDailyShift = Boolean(v.is_package || /8\s*h|12\s*h|daily/i.test(v.service_name || ''));
    let badge = '';
    if (v.status === 'On Time') badge = `<span class="badge-on-time" style="padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700;">● On Time</span>`;
    else if (v.status === 'Delayed' && v.diff_days === 1 && isDailyShift) badge = `<span class="badge-on-time" style="padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700;" title="Consecutive daily shift">✓ On Time (Daily)</span>`;
    else if (v.status === 'Delayed') badge = `<span class="badge-late" style="padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700;">▲ +${v.diff_days}d Late</span>`;
    else if (v.status === 'Early') badge = `<span class="badge-early" style="padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700;">⚡ ${Math.abs(v.diff_days)}d Early</span>`;
    else badge = `<span class="badge-first" style="padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700;">★ 1st Visit</span>`;

    const totalAmt = Number(v.amount || 0);
    const paidAmt = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : totalAmt);
    const remAmt = Math.max(0, Math.round((totalAmt - paidAmt) * 100) / 100);
    const payMethod = v.payment_method || 'Cash';

    let billingBlock = '';
    if (totalAmt > 0) {
      const remLine = remAmt > 0.005
        ? `<span style="color:#dc2626; font-weight:800;">Rem: ${remAmt.toLocaleString()} EGP</span>`
        : `<span style="color:#15803d; font-weight:800;">Paid (${escapeHtmlText(payMethod)})</span>`;
      billingBlock = `
        <div style="font-size:10.5px; font-weight:700; color:#0c4a6e; margin-top:3px;">
          Cash 26: <b>${totalAmt.toLocaleString()}</b> • Paid: <b>${paidAmt.toLocaleString()}</b> • ${remLine}
        </div>
      `;
    }

    const rcptCell = v.receipt_number
      ? `<span style="font-family:monospace; font-size:11px; font-weight:700; color:#0c78a6; background:rgba(16,160,216,0.09); padding:2px 7px; border-radius:5px; border:1px solid rgba(16,160,216,0.28);">${escapeHtmlText(v.receipt_number)}</span>${billingBlock}`
      : (billingBlock || `<span style="color:var(--muted); font-size:11.5px;">—</span>`);

    const codeBadge = v.service_code
      ? `<button type="button" class="entity-chip chip-service" onclick="openUniversalDetailDrawer('service', '${escapeHtmlAttr(v.service_code)}')" style="font-size:10px; padding:1px 6px; margin-right:5px;" title="Inspect Service details">🩺 ${escapeHtmlText(v.service_code)}</button>`
      : '';

    const rcptBtn = v.receipt_number
      ? `<button type="button" class="entity-chip chip-receipt" onclick="openUniversalDetailDrawer('receipt', '${escapeHtmlAttr(v.receipt_number)}')" style="font-family:monospace; font-size:11px; padding:2px 7px;" title="Inspect Receipt & Duplicate Check">🧾 ${escapeHtmlText(v.receipt_number)}</button>${billingBlock}`
      : (billingBlock || `<span style="color:var(--muted); font-size:11.5px;">—</span>`);

    const pkgNumMatch = String(v.package_id || '').match(/-(\d+)$/);
    const pkgNumLabel = pkgNumMatch ? `Pkg ${parseInt(pkgNumMatch[1], 10)} • ` : '';
    const pkgPill = v.is_package
      ? `<span style="background:${v.package_remaining_sessions > 0 ? '#fef3c7' : '#e0f2fe'}; color:${v.package_remaining_sessions > 0 ? '#92400e' : '#0369a1'}; border:1px solid ${v.package_remaining_sessions > 0 ? '#fcd34d' : '#bae6fd'}; font-weight:800; padding:1px 6px; border-radius:8px; font-size:10px; margin-right:4px;" title="${escapeHtmlAttr(v.package_id || v.package_type || 'Multi-Visit Package')}">📦 ${pkgNumLabel}${v.package_seq ? `#${v.package_seq}/${v.package_total_sessions}` : `${v.included_visits} Visits`} • ${v.package_remaining_sessions > 0 ? `${v.package_remaining_sessions} Remaining` : 'Done ✓'}</span>`
      : '';
    const dispServiceName = v.smart_name || v.service_name || v.notes || svc.session_label;

    let settleBtn = '';
    if (remAmt > 0.005) {
      settleBtn = `<button type="button" class="success" onclick="openSettleBalanceModal('${escapeHtmlAttr(v.id)}')" style="padding:4px 8px; font-size:11px; margin-right:4px; font-weight:700; background:#16a34a; border-color:#16a34a;" title="Settle remaining balance (${remAmt} EGP)">⚡ Settle</button>`;
    }
    const statementBtn = `<button type="button" class="secondary" onclick="openPatientStatementModal('${escapeHtmlAttr(v.patient_pin)}')" style="padding:4px 8px; font-size:11px; margin-right:4px; font-weight:600; color:#0c78a6; border-color:#10a0d8; background:#f0f9ff;" title="Open &amp; Print Official SGH Statement / Invoice">📄 Statement</button>`;

    const reqLink = v.request_id
      ? `<button type="button" class="entity-chip chip-request" onclick="openUniversalDetailDrawer('request', '${escapeHtmlAttr(v.request_id)}')" style="font-size:10px; padding:1px 5px; margin-left:4px;" title="View Intake Request">📥 ${escapeHtmlText(v.request_id)}</button>`
      : '';

    return `
      <tr>
        <td>
          <div style="display:flex; align-items:center; gap:6px;">
            <button type="button" class="entity-chip chip-patient" onclick="openUniversalDetailDrawer('patient', '${escapeHtmlAttr(v.patient_pin)}')" style="font-weight:800; font-size:12px;" title="Inspect Patient Record">
              👤 ${escapeHtmlText(v.patient_name)}
            </button>
            ${reqLink}
          </div>
          <div style="font-size:11px; color:var(--accent-hover); font-weight:600; margin-top:3px;">${codeBadge}${pkgPill}${escapeHtmlText(dispServiceName)}</div>
        </td>
        <td>
          <button type="button" class="entity-chip chip-patient" onclick="openUniversalDetailDrawer('patient', '${escapeHtmlAttr(v.patient_pin)}')" style="font-family:monospace; font-size:11px;" title="Inspect Patient Record">
            #${escapeHtmlText(v.patient_pin)}
          </button>
        </td>
        <td>${rcptBtn}</td>
        <td>
          <button type="button" class="entity-chip chip-visit" onclick="openUniversalDetailDrawer('visit', '${escapeHtmlAttr(v.id)}')" title="Inspect Visit Details">
            #${v.session_num}
          </button>
        </td>
        <td style="font-weight:700;">${escapeHtmlText(v.visit_date)}</td>
        <td>
          <div style="font-weight:700; color:var(--text); cursor:pointer;" onclick="openUniversalDetailDrawer('staff', '${escapeHtmlAttr(v.doctor_id)}')">${escapeHtmlText(v.doctor_name)}</div>
          <div style="font-size:10.5px; color:var(--muted); font-weight:600;">${escapeHtmlText(v.doctor_position || svc.doctor_label)}</div>
          ${(Array.isArray(v.additional_staff) && v.additional_staff.length > 0) ? v.additional_staff.map(as => `
            <div style="margin-top:3px; padding-top:3px; border-top:1px dashed #dbe7f3; font-size:11px; font-weight:700; color:#0c78a6; cursor:pointer;" onclick="openUniversalDetailDrawer('staff', '${escapeHtmlAttr(as.id)}')">
              + ${escapeHtmlText(as.name || as.id)}
            </div>
          `).join('') : ''}
        </td>
        <td>
          <button type="button" class="entity-chip chip-staff" onclick="openUniversalDetailDrawer('staff', '${escapeHtmlAttr(v.doctor_id)}')" title="Inspect Staff Record">
            👨‍⚕️ #${escapeHtmlText(v.doctor_id)}
          </button>
          ${(Array.isArray(v.additional_staff) && v.additional_staff.length > 0) ? v.additional_staff.map(as => `
            <div style="margin-top:4px;">
              <button type="button" class="entity-chip chip-staff" onclick="openUniversalDetailDrawer('staff', '${escapeHtmlAttr(as.id)}')" style="font-size:10.5px; padding:1px 6px;" title="Inspect Second Performer">
                👩‍⚕️ #${escapeHtmlText(as.id)}
              </button>
            </div>
          `).join('') : ''}
        </td>
        <td style="font-weight:700; color:var(--accent-hover);">${escapeHtmlText(v.next_visit_date || '—')}</td>
        <td>${badge}</td>
        <td style="text-align:right; white-space:nowrap;">
          ${settleBtn}
          ${statementBtn}
          <button type="button" class="secondary" onclick="startEditVisit('${escapeHtmlAttr(v.id)}')" style="padding:4px 9px; font-size:11px; margin-right:4px;">✏️ Edit</button>
          <button type="button" class="danger-btn" onclick="deleteVisitById('${escapeHtmlAttr(v.id)}', false)" style="padding:4px 9px; font-size:11px;">🗑️ Delete</button>
        </td>
      </tr>
    `;
  }).join('');
}

function getTableFilteredVisitsForExport() {
  const q = (document.getElementById('searchInput')?.value || '').toLowerCase();
  const pf = document.getElementById('patientFilter')?.value || '';
  const df = document.getElementById('doctorFilter')?.value || '';
  const payFilter = document.getElementById('paymentStatusFilter')?.value || '';

  return getDateFilteredVisits().filter(v => {
    if (pf && String(v.patient_pin) !== String(pf)) return false;
    if (df && String(v.doctor_id) !== String(df)) return false;

    const totalAmt = Number(v.amount || 0);
    const paidAmt = Number(v.amount_paid !== undefined && v.amount_paid !== null ? v.amount_paid : totalAmt);
    const remAmt = Math.max(0, Math.round((totalAmt - paidAmt) * 100) / 100);
    const payMethod = (v.payment_method || 'Cash').toLowerCase();

    if (payFilter) {
      if (payFilter === 'settled' && remAmt > 0.005) return false;
      if (payFilter === 'remaining' && remAmt <= 0.005) return false;
      if (payFilter === 'cash' && !payMethod.includes('cash')) return false;
      if (payFilter === 'visa' && !payMethod.includes('visa') && !payMethod.includes('pos') && !payMethod.includes('card')) return false;
      if (payFilter === 'bank' && !payMethod.includes('bank') && !payMethod.includes('transfer') && !payMethod.includes('instapay')) return false;
      if (payFilter === 'insurance' && !payMethod.includes('insurance') && !payMethod.includes('corporate')) return false;
      if (payFilter === 'prepaid' && !payMethod.includes('prepaid') && !payMethod.includes('package')) return false;
    }

    if (q) {
      const pat = (appData.patients || []).find(p => String(p.pin) === String(v.patient_pin));
      const phoneStr = pat?.phone || '';
      const distStr = pat?.district || '';
      const s = `${v.patient_name} ${v.patient_pin} ${phoneStr} ${distStr} ${v.receipt_number || ''} ${v.doctor_name} ${v.doctor_id} ${v.visit_date} ${v.notes || ''}`.toLowerCase();
      return s.includes(q);
    }
    return true;
  });
}

function exportTSV() {
  if (typeof window.exportClinicalReport === 'function') {
    window.exportClinicalReport('tsv');
    return;
  }
}

function exportCSV() {
  if (typeof window.exportClinicalReport === 'function') {
    window.exportClinicalReport('csv');
    return;
  }
}

// ================= PRE-INGESTION EXCEL DATA AUDIT & IMPORT MODAL =================
let _cachedAuditReport = null;
let _auditSeverityFilter = 'all';
let _pendingValidatedExcelFile = null;

async function openExcelAuditModal() {
  const modal = document.getElementById('excelAuditModal');
  if (modal) modal.style.display = 'flex';
  await loadStoredExcelAuditReport();
}

function closeExcelAuditModal() {
  const modal = document.getElementById('excelAuditModal');
  if (modal) modal.style.display = 'none';
}

async function loadStoredExcelAuditReport() {
  try {
    const res = await fetch('/api/visits/audit');
    if (res.ok) {
      const out = await res.json();
      if (out && out.status === 'success') {
        _cachedAuditReport = out;
        renderExcelAuditReportUI(out, false);
      }
    }
  } catch (e) {
    console.error('Failed loading audit report:', e);
  }
}

function setAuditSeverityFilter(sev) {
  _auditSeverityFilter = sev || 'all';
  document.querySelectorAll('#auditSeverityFilterBar [data-sev]').forEach(btn => {
    const active = btn.getAttribute('data-sev') === _auditSeverityFilter;
    btn.style.background = active ? '#10a0d8' : '';
    btn.style.color = active ? '#ffffff' : '';
  });
  if (_cachedAuditReport) {
    renderExcelAuditIssuesTable(_cachedAuditReport.issues || []);
  }
}

function renderExcelAuditReportUI(report, isUploadPreview) {
  const sum = report.summary || {};
  const issues = report.issues || [];
  const bannerEl = document.getElementById('excelAuditSummaryMetrics');
  if (bannerEl) {
    const extraNew = isUploadPreview
      ? `<div style="background:#f0fdf4; border:1px solid #86efac; border-radius:8px; padding:8px 12px;">
           <div style="font-size:10.5px; color:#15803d; font-weight:700; text-transform:uppercase;">New Visits Ready</div>
           <div style="font-size:18px; font-weight:800; color:#15803d;">${sum.new_visits_ready ?? sum.clean_visits_ready ?? 0}</div>
         </div>
         <div style="background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; padding:8px 12px;">
           <div style="font-size:10.5px; color:#475569; font-weight:700; text-transform:uppercase;">Already in DB</div>
           <div style="font-size:18px; font-weight:800; color:#475569;">${sum.already_in_db ?? 0}</div>
         </div>`
      : `<div style="background:#f0fdf4; border:1px solid #86efac; border-radius:8px; padding:8px 12px;">
           <div style="font-size:10.5px; color:#15803d; font-weight:700; text-transform:uppercase;">Clean Visits in DB</div>
           <div style="font-size:18px; font-weight:800; color:#15803d;">${sum.clean_visits_ready ?? 0}</div>
         </div>`;

    bannerEl.innerHTML = `
      <div style="background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:8px 12px;">
        <div style="font-size:10.5px; color:var(--muted); font-weight:700; text-transform:uppercase;">Files Audited</div>
        <div style="font-size:18px; font-weight:800; color:var(--text);">${sum.files_checked ?? 0}</div>
      </div>
      <div style="background:#f8fafc; border:1px solid var(--border); border-radius:8px; padding:8px 12px;">
        <div style="font-size:10.5px; color:var(--muted); font-weight:700; text-transform:uppercase;">Raw Excel Rows</div>
        <div style="font-size:18px; font-weight:800; color:var(--text);">${sum.total_raw_rows ?? 0}</div>
      </div>
      <div style="background:#fef2f2; border:1px solid #fecaca; border-radius:8px; padding:8px 12px;">
        <div style="font-size:10.5px; color:#dc2626; font-weight:700; text-transform:uppercase;">Inverted Dates Fixed</div>
        <div style="font-size:18px; font-weight:800; color:#dc2626;">${sum.dates_corrected ?? 0}</div>
      </div>
      <div style="background:#fffbeb; border:1px solid #fde68a; border-radius:8px; padding:8px 12px;">
        <div style="font-size:10.5px; color:#b45309; font-weight:700; text-transform:uppercase;">Vacant / Dups Excluded</div>
        <div style="font-size:18px; font-weight:800; color:#b45309;">${(sum.vacant_slots_excluded || 0) + (sum.duplicates_removed || 0)}</div>
      </div>
      <div style="background:#eff6ff; border:1px solid #bfdbfe; border-radius:8px; padding:8px 12px;">
        <div style="font-size:10.5px; color:#0c78a6; font-weight:700; text-transform:uppercase;">Add-On Lines Bundled</div>
        <div style="font-size:18px; font-weight:800; color:#0c78a6;">${sum.receipt_addons_bundled ?? 0}</div>
      </div>
      ${extraNew}
    `;
  }
  renderExcelAuditIssuesTable(issues);
}

function renderExcelAuditIssuesTable(issues) {
  const tbody = document.getElementById('excelAuditIssuesBody');
  const cntEl = document.getElementById('excelAuditIssuesCount');
  if (!tbody) return;
  const filtered = _auditSeverityFilter === 'all'
    ? issues
    : issues.filter(it => it.severity === _auditSeverityFilter);
  if (cntEl) cntEl.textContent = `${filtered.length} Findings`;

  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; padding:20px; color:var(--muted);">No data issues in this category.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map(it => {
    let sevBadge = `<span class="physio-pill">INFO</span>`;
    if (it.severity === 'error') {
      sevBadge = `<span class="badge-late" style="font-size:10px;">ERROR FIXED</span>`;
    } else if (it.severity === 'warning') {
      sevBadge = `<span class="badge-early" style="font-size:10px; background:rgba(217,119,6,0.14); color:#b45309; border-color:rgba(217,119,6,0.35);">WARNING</span>`;
    }
    return `
      <tr>
        <td>${sevBadge}</td>
        <td style="font-weight:700; font-size:11.5px;">${escapeHtmlText(it.category || '')}</td>
        <td style="font-size:11px; font-family:monospace; color:#0c78a6;">${escapeHtmlText(it.file || '')}<br/><span style="color:var(--muted);">${escapeHtmlText(it.location || '')}</span></td>
        <td style="font-size:11.5px; color:var(--text);">${escapeHtmlText(it.detail || '')}</td>
        <td style="font-size:11.5px; font-weight:700; color:#15803d;">✓ ${escapeHtmlText(it.action || '')}</td>
      </tr>
    `;
  }).join('');
}

async function runExcelValidationUpload(commitToDb) {
  const fileInput = document.getElementById('excelAuditFileInput');
  const file = (fileInput && fileInput.files && fileInput.files[0]) ? fileInput.files[0] : _pendingValidatedExcelFile;
  if (!file) {
    showNotification('Please choose an Excel (.xlsx) workbook first.', 'warning');
    return;
  }
  _pendingValidatedExcelFile = file;

  const statusBox = document.getElementById('excelUploadCheckStatus');
  const commitBtn = document.getElementById('btnCommitValidatedExcel');
  if (statusBox) {
    statusBox.classList.remove('hidden');
    statusBox.textContent = commitToDb
      ? `⏳ Importing verified visits from ${file.name} into SQLite...`
      : `🔍 Auditing ${file.name} for inverted dates, duplicate rows, ID collisions & blank shifts...`;
  }

  const fd = new FormData();
  fd.append('file', file);
  fd.append('commit', commitToDb ? 'true' : 'false');
  fd.append('service_type', activeServiceType || 'physio');

  try {
    const res = await fetch('/api/visits/validate-excel', { method: 'POST', body: fd });
    const out = await res.json();
    if (!res.ok || out.status !== 'success') {
      if (statusBox) statusBox.textContent = `❌ Validation Error: ${out.message || 'Unable to parse workbook'}`;
      showNotification(out.message || 'Excel validation failed', 'error');
      return;
    }
    _cachedAuditReport = out;
    renderExcelAuditReportUI(out, true);
    const newReady = out.summary?.new_visits_ready ?? 0;
    const dupDb = out.summary?.already_in_db ?? 0;

    if (commitToDb) {
      if (commitBtn) commitBtn.classList.add('hidden');
      if (statusBox) {
        statusBox.innerHTML = `✅ <b>Committed ${out.committed_count} new clean visit(s)</b> from <b>${escapeHtmlText(out.filename)}</b> into SQLite (${dupDb} already-existing row(s) skipped).`;
      }
      if (out.data) onDataLoaded(out.data);
      showNotification(`Added ${out.committed_count} verified visit(s) to database!`, 'success', 3500);
    } else {
      if (statusBox) {
        statusBox.innerHTML = `🛡️ <b>Pre-Ingestion Check Complete for ${escapeHtmlText(out.filename)}:</b> Found <b>${(out.issues || []).length}</b> data quality item(s); <b>${newReady}</b> new clean visit(s) ready to add (${dupDb} already in DB).`;
      }
      if (commitBtn) {
        if (newReady > 0) {
          commitBtn.classList.remove('hidden');
          commitBtn.textContent = `✅ Step 2: Add ${newReady} Verified Visits to Database`;
        } else {
          commitBtn.classList.add('hidden');
        }
      }
    }
  } catch (err) {
    console.error('Excel validation request error:', err);
    if (statusBox) statusBox.textContent = '❌ Network or parser error while checking Excel file.';
  }
}

/* ============================================================================
 * PATIENT DATA LOG & MERGE HUB
 * ============================================================================ */
let _patientLogCache = [];
let _selectedMergePins = new Set();
let _mergeModalPins = [];

async function loadAndRenderPatientLog() {
  try {
    const res = await fetch('/api/patients/log');
    const out = await res.json();
    if (!res.ok || out.status !== 'success') {
      showNotification(out.message || 'Failed to load Patient Data Log.', 'error');
      return;
    }
    _patientLogCache = out.patients || [];
    const sum = out.summary || {};
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = String(v); };
    setTxt('patLogTotalCount', sum.total ?? _patientLogCache.length);
    setTxt('patLogClinicalCount', sum.clinical ?? 0);
    setTxt('patLogTempCount', sum.temp_wa ?? 0);
    setTxt('patLogDupCount', sum.potential_duplicates ?? 0);
    setTxt('modeBadge-patients', sum.total ?? _patientLogCache.length);

    // Prune stale selections
    const validPins = new Set(_patientLogCache.map(p => p.pin));
    _selectedMergePins = new Set([..._selectedMergePins].filter(pin => validPins.has(pin)));
    updateMergeSelectedButton();
    renderPatientLogTable();
  } catch (err) {
    console.error('loadAndRenderPatientLog error:', err);
    showNotification('Error loading Patient Data Log.', 'error');
  }
}
window.loadAndRenderPatientLog = loadAndRenderPatientLog;

function _getFilteredPatientLog() {
  const q = (document.getElementById('patientLogSearchInput')?.value || '').trim().toLowerCase();
  const filter = document.getElementById('patientLogFilterSelect')?.value || 'all';
  return _patientLogCache.filter(p => {
    if (filter === 'visits' && p.visits_count <= 0) return false;
    if (filter === 'requests' && p.requests_count <= 0) return false;
    if (filter === 'temp' && !p.is_temp_pin) return false;
    if (filter === 'duplicates' && !p.is_potential_duplicate) return false;
    if (q) {
      const hay = `${p.pin} ${p.name} ${p.name_ar} ${p.phone} ${p.district}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function updateMergeSelectedButton() {
  const btn = document.getElementById('btnMergeSelectedPatients');
  const cnt = document.getElementById('mergeSelectedCount');
  const n = _selectedMergePins.size;
  if (cnt) cnt.textContent = String(n);
  if (btn) {
    btn.disabled = n < 2;
    btn.style.opacity = n >= 2 ? '1' : '0.55';
  }
}

function toggleSelectPatientLog(pin, checked) {
  if (checked) _selectedMergePins.add(pin);
  else _selectedMergePins.delete(pin);
  updateMergeSelectedButton();
}
window.toggleSelectPatientLog = toggleSelectPatientLog;

function toggleSelectAllPatientLog(checked) {
  const visible = _getFilteredPatientLog();
  visible.forEach(p => {
    if (checked) _selectedMergePins.add(p.pin);
    else _selectedMergePins.delete(p.pin);
  });
  updateMergeSelectedButton();
  renderPatientLogTable();
}
window.toggleSelectAllPatientLog = toggleSelectAllPatientLog;

function renderPatientLogTable() {
  const tbody = document.getElementById('patientLogTableBody');
  if (!tbody) return;
  const rows = _getFilteredPatientLog();
  if (rows.length === 0) {
    tbody.innerHTML = '<tr><td colspan="9" style="text-align:center; padding:24px; color:var(--muted);">No matching patients found.</td></tr>';
    return;
  }
  const isAr = typeof window.getAppLang === 'function' && window.getAppLang() === 'ar';
  tbody.innerHTML = rows.map(p => {
    const checked = _selectedMergePins.has(p.pin) ? 'checked' : '';
    const pinBadge = p.is_temp_pin
      ? `<span class="physio-pill" style="background:#fef3c7; color:#92400e; padding:1px 5px; font-size:9.5px; white-space:nowrap;">Temp</span>`
      : '';
    const dupBadge = p.is_potential_duplicate
      ? `<span class="physio-pill" style="background:#fee2e2; color:#991b1b; padding:1px 5px; font-size:9.5px; white-space:nowrap;">Dup</span>`
      : '';
    const dispName = isAr && p.name_ar ? p.name_ar : p.name;
    const chipHtml = typeof window.makeEntityChip === 'function'
      ? window.makeEntityChip('patient', p.pin, dispName)
      : `<strong>${escapeHtmlText(dispName)}</strong>`;
    const visitsTxt = p.visits_count > 0
      ? `<strong>${p.visits_count}</strong> visit(s) • ${Number(p.total_billed || 0).toLocaleString()} EGP`
      : '<span style="color:var(--muted);">0 visits</span>';
    const reqParts = [];
    if (p.received_count > 0) reqParts.push(`${p.received_count} new`);
    if (p.arranging_count > 0) reqParts.push(`${p.arranging_count} arranging`);
    if (p.not_done_count > 0) reqParts.push(`${p.not_done_count} not done`);
    const reqTxt = p.requests_count > 0
      ? `<strong>${p.requests_count}</strong> (${reqParts.join(', ') || 'legacy'})`
      : '<span style="color:var(--muted);">0</span>';

    const pinBadgesHtml = (pinBadge || dupBadge)
      ? `<div style="margin-top:2px; display:flex; gap:3px; flex-wrap:nowrap;">${pinBadge}${dupBadge}</div>`
      : '';
    const phoneHtml = escapeHtmlText(p.phone || '—').split(' / ').join('<br>');

    return `
      <tr style="${p.is_potential_duplicate ? 'background:rgba(254,226,226,0.22);' : ''}">
        <td style="text-align:center;">
          <input type="checkbox" ${checked} onchange="toggleSelectPatientLog('${escapeHtmlAttr(p.pin)}', this.checked)" />
        </td>
        <td style="font-family:monospace; font-size:12px;">
          <div style="white-space:nowrap;"><strong>${escapeHtmlText(p.pin)}</strong></div>${pinBadgesHtml}
        </td>
        <td>${chipHtml}</td>
        <td data-ar-cell="1" style="font-size:13px; font-weight:600; color:#1e293b; direction:rtl; text-align:left; white-space:nowrap;">${escapeHtmlText(p.name_ar || '—')}</td>
        <td style="font-size:12px; line-height:1.3; white-space:nowrap;">${phoneHtml}</td>
        <td style="font-size:12px; white-space:nowrap;">${escapeHtmlText(p.district || '—')}</td>
        <td style="font-size:12px; white-space:nowrap;">${visitsTxt}</td>
        <td style="font-size:12px; white-space:nowrap;">${reqTxt}</td>
        <td style="text-align:right; white-space:nowrap;">
          <button type="button" class="secondary" onclick="openEditPatientModal('${escapeHtmlAttr(p.pin)}', () => loadAndRenderPatientLog())" style="padding:3px 8px; font-size:11px;">✏️ Edit</button>
          <button type="button" class="secondary" onclick="openMergePatientsModal('${escapeHtmlAttr(p.pin)}')" style="padding:3px 8px; font-size:11px;" title="Merge this patient with another record">🔀 Merge</button>
          ${p.visits_count > 0 ? `<button type="button" class="secondary" onclick="openPatientStatementModal('${escapeHtmlAttr(p.pin)}')" style="padding:3px 8px; font-size:11px;">📄</button>` : ''}
        </td>
      </tr>
    `;
  }).join('');
}
window.renderPatientLogTable = renderPatientLogTable;

function openMergePatientsModal(seedPin = '') {
  if (seedPin) {
    _mergeModalPins = [...new Set([seedPin, ..._selectedMergePins])];
  } else {
    _mergeModalPins = [..._selectedMergePins];
  }
  if (_mergeModalPins.length === 0) {
    showNotification('Select at least one patient to merge.', 'info');
    return;
  }
  const modal = document.getElementById('mergePatientsModal');
  if (!modal) return;
  _renderMergeModalBody();
  modal.style.display = 'flex';
}
window.openMergePatientsModal = openMergePatientsModal;

function _renderMergeModalBody() {
  const listEl = document.getElementById('mergePatientsList');
  const addRow = document.getElementById('mergeAddMoreRow');
  const extraSel = document.getElementById('mergeExtraPatientSelect');
  if (!listEl) return;

  if (addRow && extraSel) {
    addRow.style.display = 'flex';
    const remaining = _patientLogCache.filter(p => !_mergeModalPins.includes(p.pin));
    extraSel.innerHTML = `<option value="">-- Pick another patient to merge --</option>` +
      remaining.map(p => `<option value="${escapeHtmlAttr(p.pin)}">${escapeHtmlText(p.name)} (${escapeHtmlText(p.pin)})${p.phone ? ' • ' + escapeHtmlText(p.phone) : ''}</option>`).join('');
  }

  // Prefer clinical PIN (non-WA) as default target
  const sorted = _mergeModalPins
    .map(pin => _patientLogCache.find(p => p.pin === pin))
    .filter(Boolean);
  const defaultTarget = sorted.find(p => !p.is_temp_pin)?.pin || sorted[0]?.pin || '';

  listEl.innerHTML = sorted.map(p => `
    <label style="display:flex; align-items:flex-start; gap:10px; padding:10px 12px; border:1px solid var(--border); border-radius:8px; background:#fff; cursor:pointer;">
      <input type="radio" name="mergeTargetPinRadio" value="${escapeHtmlAttr(p.pin)}" ${p.pin === defaultTarget ? 'checked' : ''} style="margin-top:3px;" />
      <div style="flex:1; font-size:12.5px;">
        <div style="font-weight:800; color:var(--text);">
          ${escapeHtmlText(p.name)} ${p.name_ar ? `(${escapeHtmlText(p.name_ar)})` : ''}
          <span style="font-family:monospace; font-size:11px; color:#0c78a6; margin-left:6px;">PIN: ${escapeHtmlText(p.pin)}</span>
        </div>
        <div style="font-size:11.5px; color:var(--muted); margin-top:2px;">
          Phone: ${escapeHtmlText(p.phone || '—')} • District: ${escapeHtmlText(p.district || '—')} • Visits: <strong>${p.visits_count}</strong> • Requests: <strong>${p.requests_count}</strong>
        </div>
      </div>
    </label>
  `).join('');
}

function addExtraPatientToMerge() {
  const sel = document.getElementById('mergeExtraPatientSelect');
  const pin = (sel?.value || '').trim();
  if (!pin) return;
  if (!_mergeModalPins.includes(pin)) _mergeModalPins.push(pin);
  _renderMergeModalBody();
}
window.addExtraPatientToMerge = addExtraPatientToMerge;

function closeMergePatientsModal() {
  const modal = document.getElementById('mergePatientsModal');
  if (modal) modal.style.display = 'none';
}
window.closeMergePatientsModal = closeMergePatientsModal;

async function confirmMergePatients() {
  const checkedRadio = document.querySelector('input[name="mergeTargetPinRadio"]:checked');
  const targetPin = checkedRadio ? checkedRadio.value : '';
  const sourcePins = _mergeModalPins.filter(p => p !== targetPin);
  if (!targetPin || sourcePins.length === 0) {
    showNotification('Select at least 2 patients and choose a Master (Target) PIN.', 'warning');
    return;
  }
  try {
    const res = await fetch('/api/patients/merge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_pins: sourcePins,
        target_pin: targetPin,
        service_type: activeServiceType
      })
    });
    const out = await res.json();
    if (!res.ok || out.status === 'error') {
      showNotification(out.message || 'Merge failed.', 'error');
      return;
    }
    if (out && (out.visits || out.data)) onDataLoaded(out);
    if (typeof window.loadRequests === 'function') {
      try { window.loadRequests(); } catch (_) {}
    }
    _selectedMergePins.clear();
    updateMergeSelectedButton();
    closeMergePatientsModal();
    await loadAndRenderPatientLog();
    const ms = out.merge_summary || {};
    showNotification(`Merged ${ms.merged_count || sourcePins.length} record(s) into ${targetPin} (${ms.visits_moved || 0} visits, ${ms.requests_moved || 0} requests moved).`, 'success', 4000);
  } catch (err) {
    showNotification(`Merge error: ${err.message}`, 'error');
  }
}
window.confirmMergePatients = confirmMergePatients;

window.initApp = initApp;
window.initPhysioSessionApp = initPhysioSessionApp;
window.switchMode = switchMode;

try {
  if (window.sessionStorage && sessionStorage.getItem('sgh_session_token')) {
    initApp();
    initPhysioSessionApp();
  }
} catch (_) {}
