// Preserve the explicitly opened native workspace across SPA navigation and reload.
// Ports share host cookies; this origin-scoped pin prevents another site tab
// from silently changing the banking workspace on the next request.
const STORAGE_KEY = 'vaultbank:workspace';
const VALID_ID = /^(?!\.{1,2}$)[A-Za-z0-9_.@~-]{1,255}$/;

export function rememberWorkspaceIdentity(identity) {
  if (!identity || !VALID_ID.test(identity)) {
    throw new Error('Invalid workspace identity');
  }
  try {
    sessionStorage.setItem(STORAGE_KEY, identity);
    localStorage.setItem(STORAGE_KEY, identity);
  } catch { /* The explicit identity still scopes this request. */ }
  return identity;
}

export function workspaceIdentity() {
  const explicit = new URLSearchParams(window.location.search).get('cookie');
  if (explicit !== null && !VALID_ID.test(explicit)) {
    throw new Error('Invalid workspace identity');
  }
  let persisted = null;
  try {
    persisted = sessionStorage.getItem(STORAGE_KEY) || localStorage.getItem(STORAGE_KEY);
  } catch { /* The native cookie still supports privacy-restricted browsers. */ }
  const cookie = document.cookie.split(';').map(part => part.trim())
    .find(part => part.startsWith('user_id='))?.slice('user_id='.length);
  let identity = explicit || persisted;
  if (!identity && cookie) {
    try { identity = decodeURIComponent(cookie); } catch { return null; }
  }
  if (!identity || !VALID_ID.test(identity)) return null;
  return rememberWorkspaceIdentity(identity);
}

export function workspaceRequestPath(path) {
  const identity = workspaceIdentity();
  if (!identity) return path;
  const separator = path.includes('?') ? '&' : '?';
  return `${path}${separator}cookie=${encodeURIComponent(identity)}`;
}
