// Gives every error of a page a code and a reference, and tells the server when a script failed.
import { CODES, MESSAGES } from './error_codes.js';

const newReference = () =>
  [...crypto.getRandomValues(new Uint8Array(3))].map((byte) => byte.toString(16).padStart(2, '0')).join('').toUpperCase();

/** An error with a code. The server sends its own reference, so that the page and the log show the same one. */
export function problem(code, { ref = newReference(), message = MESSAGES[code], status } = {}) {
  return Object.assign(new Error(message), { code, ref, status });
}

/** The problem in the answer of the server, or a general one when something else answered. */
export async function problemFrom(response) {
  const { status } = response;
  const { code, ref, message } = await response.json().catch(() => ({}));
  return code && ref ? problem(code, { ref, message, status }) : problem(CODES.WEB_NETWORK_UNKNOWN, { status });
}

/** The code in the address of the sign-in page. Anyone can make such an address, so only known values count. */
export function problemInAddress() {
  const address = new URLSearchParams(location.search);
  const code = address.get('problem');
  const ref = address.get('ref') ?? '';
  return Object.hasOwn(MESSAGES, code) && /^[0-9A-F]{6}$/.test(ref) ? problem(code, { ref }) : null;
}

export const codeText = ({ code, ref }) => `Code ${code} · Reference ${ref}`;

const reported = new Map(); // place in the scripts -> its problem, so a refresh does not report it again

/** The problem for any error. One without a code is a mistake in a script, so the server writes it to the log. */
export function explain(error) {
  if (error?.code && error.ref) return error;
  console.error(error);
  const where = /[\w-]{1,40}\.js:\d{1,6}/.exec(error?.stack)?.[0] ?? '';
  if (!reported.has(where)) {
    const found = problem(CODES.WEB_UNKNOWN);
    reported.set(where, found);
    const body = JSON.stringify({ code: found.code, ref: found.ref, page: location.pathname, where });
    fetch('/api/browser-error', { method: 'POST', body, keepalive: true }).catch(() => {});
  }
  return reported.get(where);
}

/** A note at the bottom, for a problem that has no place of its own. The rest of the page stays usable. */
export function showProblem(error) {
  const { message, code, ref } = explain(error);
  document.querySelector('.problem')?.remove();
  const note = document.createElement('p');
  note.className = 'problem';
  note.setAttribute('role', 'alert');
  const close = document.createElement('button');
  close.type = 'button';
  close.textContent = 'Close';
  close.addEventListener('click', () => note.remove());
  document.body.append(note);
  note.append(`${message} ${codeText({ code, ref })}`, close);
}

const ours = (text) => String(text).includes(location.origin); // not a browser add-on
addEventListener('error', (event) => { if (event.error && ours(event.filename)) showProblem(event.error); });
addEventListener('unhandledrejection', ({ reason }) => { if (reason?.code || ours(reason?.stack)) showProblem(reason); });
