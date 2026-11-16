function updateWelcomeGreeting() {
  const el = document.getElementById('welcomeTabGreeting');
  if (!el) return;
  const hr = new Date().getHours();
  let g = '☀️ Good Morning — Welcome to Saudi German Hospital';
  if (hr >= 12 && hr < 17) g = '🌤️ Good Afternoon — Welcome to Saudi German Hospital';
  else if (hr >= 17) g = '🌙 Good Evening — Welcome to Saudi German Hospital';
  el.textContent = g;
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', updateWelcomeGreeting);
} else {
  updateWelcomeGreeting();
}

let _portalBooted = false;
window.bootAuthenticatedPortal = async function bootAuthenticatedPortal() {
  if (!_portalBooted) {
    _portalBooted = true;
    if (typeof window.initApp === 'function') {
      try { await window.initApp(); } catch (_) {}
    }
    if (typeof window.initPhysioSessionApp === 'function') {
      try { window.initPhysioSessionApp(); } catch (_) {}
    }
  } else if (typeof window.refreshData === 'function') {
    try { await window.refreshData(window.activeServiceType || 'physio'); } catch (_) {}
  }
  if (window.RequestWorkflow && typeof window.RequestWorkflow.init === 'function') {
    try {
      await window.RequestWorkflow.init();
    } catch (_) {}
  }
  if (typeof window.switchMode === 'function') {
    window.switchMode(window.activeMode || 'requests');
  }
};

// Initialize Request Workflow only if already authenticated; otherwise portal_shell.js calls bootAuthenticatedPortal() after sign-in
if (window.SGHApi && typeof window.SGHApi.getSessionToken === 'function' && window.SGHApi.getSessionToken()) {
  window.bootAuthenticatedPortal();
}
// Prevent unwanted navigation / protocol launch for about: or empty links
document.addEventListener('click', function (ev) {
  const a = ev.target.closest('a');
  if (a) {
    const href = (a.getAttribute('href') || '').trim();
    if (!href || href === '#' || href.toLowerCase().startsWith('about:') || href.toLowerCase().startsWith('javascript:')) {
      ev.preventDefault();
    }
  }
}, true);
