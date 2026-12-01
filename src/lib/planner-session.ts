// Session handed over by the embedded sign-in page. Kept in memory (and in this tab's
// session storage when the browser allows it) because the editor preview may block the
// planner's sign-in cookie inside its frame.
const KEY = 'work-study:session';
let current: string | null = null;

export function setPlannerSession(token: unknown) {
  current = typeof token === 'string' && /^[A-Za-z0-9_-]{20,64}$/.test(token) ? token : null;
  try {
    if (current) sessionStorage.setItem(KEY, current);
    else sessionStorage.removeItem(KEY);
  } catch { /* storage blocked: memory only */ }
}

export function getPlannerSession(): string | null {
  if (current) return current;
  try { current = sessionStorage.getItem(KEY); } catch { /* storage blocked */ }
  return current;
}

/** Frame name read by the planner page to authenticate its requests. */
export function plannerFrameName(token: string | null) {
  return token ? `ws-session:${token}` : 'work-study-planner';
}
