// src/legacy/nav.ts — hash routing for the Digital Legacy section.
// Routes: #/legacy · #/legacy/new · #/legacy/account · #/legacy/invite/<token>
//         #/legacy/p/<id>[/<tab>] · #/legacy/p/<id>/call · #/legacy/p/<id>/chat

export type Route =
  | { name: 'home' }
  | { name: 'new' }
  | { name: 'account' }
  | { name: 'invite'; token: string }
  | { name: 'persona'; id: string; tab: string }
  | { name: 'call'; id: string }
  | { name: 'chat'; id: string };

export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#\/?/, '').split('/').filter(Boolean); // ['legacy', ...]
  if (parts[1] === 'new') return { name: 'new' };
  if (parts[1] === 'account') return { name: 'account' };
  if (parts[1] === 'invite' && parts[2]) return { name: 'invite', token: parts[2] };
  if (parts[1] === 'p' && parts[2]) {
    if (parts[3] === 'call') return { name: 'call', id: parts[2] };
    if (parts[3] === 'chat') return { name: 'chat', id: parts[2] };
    return { name: 'persona', id: parts[2], tab: parts[3] || 'memories' };
  }
  return { name: 'home' };
}

export function go(path: string) {
  window.location.hash = `#/legacy${path}`;
}

const PENDING_INVITE = 'legacy.pendingInvite';
/** Remember an invite opened while signed out, so it's accepted right after sign-in. */
export function rememberInvite(token: string | null) {
  try {
    if (token) sessionStorage.setItem(PENDING_INVITE, token); else sessionStorage.removeItem(PENDING_INVITE);
  } catch { /* private mode */ }
}
export function pendingInvite(): string | null {
  try { return sessionStorage.getItem(PENDING_INVITE); } catch { return null; }
}
