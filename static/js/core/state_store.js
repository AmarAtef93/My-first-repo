/**
 * Single Shared Application State Store
 */
const _listeners = new Set();

const _state = {
  activeMode: 'requests',
  theme: 'light',
  lang: 'en',
  currentUser: null,
};

export function getState() {
  return { ..._state };
}

export function setState(patch) {
  Object.assign(_state, patch || {});
  _listeners.forEach((fn) => {
    try {
      fn(getState());
    } catch (_) {}
  });
}

export function subscribe(fn) {
  _listeners.add(fn);
  return () => _listeners.delete(fn);
}

window.SGHStore = { getState, setState, subscribe };
