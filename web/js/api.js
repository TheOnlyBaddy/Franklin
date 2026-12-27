// The only file that knows where data comes from.

/** Where the staff page goes when the server refuses. Other pages stay where they are, so none can loop. */
const REFUSED = { 401: '/signin', 403: '/signin?error=no-role', 503: '/signin?error=standby' };

// Remembers that staff signed in from this browser. It only changes a label on the public page:
// the server decides what anyone may see.
const STAFF_FLAG = 'estate-staff';

function rememberStaff(signedIn) {
  try {
    if (signedIn) localStorage.setItem(STAFF_FLAG, '1');
    else localStorage.removeItem(STAFF_FLAG);
  } catch { /* storage is blocked, so the button keeps its usual label */ }
}

export function wasStaff() {
  try {
    return localStorage.getItem(STAFF_FLAG) === '1';
  } catch {
    return false;
  }
}

/** A quiet request is a refresh in the background: when Franklin is only away for a moment, the page stays open. */
async function load(path, quiet = false) {
  const response = await fetch(new URL(`../${path}`, import.meta.url), { cache: 'no-cache' });
  if (response.status === 401 || response.status === 403) rememberStaff(false);
  const stay = quiet && response.status === 503;
  if (response.status in REFUSED && location.pathname === '/staff' && !stay) location.replace(REFUSED[response.status]);
  if (!response.ok) throw Object.assign(new Error(`${path} answered ${response.status}`), { status: response.status });
  return response.json();
}

export const getCommands = () => load('commands.json');
export const getPublic = () => load('api/public');

export async function getMe() {
  const me = await load('api/me');
  rememberStaff(true);
  return me;
}

export async function signOut() {
  const response = await fetch('/staff/logout', { method: 'POST' });
  if (!response.ok) throw new Error(`Sign out answered ${response.status}`);
  rememberStaff(false);
}

export const getOverview = (quiet) => load('api/overview', quiet);
export const getModeration = (quiet) => load('api/moderation', quiet);
export const getMembers = (quiet) => load('api/members', quiet);
export const getCommunity = (quiet) => load('api/community', quiet);
export const getFranklin = (quiet) => load('api/franklin', quiet);

/** Members whose name contains the text, or who have that ID. Empty text gives the default list. */
export const searchMembers = (text, quiet) => load(`api/members/search?q=${encodeURIComponent(text.trim())}`, quiet);
export const getCase = (id, quiet) => load(`api/members/${encodeURIComponent(id)}/case`, quiet);
