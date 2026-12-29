// Helpers shared by the public page, the sign-in page and the staff dashboard.
import { codeText, explain } from './problems.js';

export const phone = matchMedia('(max-width: 640px)');

/** Makes an element. Strings are added as text, never as HTML, so names and reasons are safe to pass in. */
export function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children.flat().filter((child) => child != null));
  return node;
}

// Dates and numbers

const DAY = 86400000;
const format = (date, options) => date.toLocaleString('en-GB', options);
const midnight = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
const daysFromToday = (date) => Math.round((midnight(date) - midnight(new Date())) / DAY);

/** "2026-12-29" is a calendar day, so it must not shift with the time zone. */
export const parseDay = (text) => new Date(`${text}T00:00`);

export const number = (value) => value.toLocaleString('en-GB');
export const plural = (count, one, many = `${one}s`) => `${number(count)} ${count === 1 ? one : many}`;
export const weekday = (date) => `${format(date, { weekday: 'short' })} ${shortDate(date)}`;
export const clock = (iso) => format(new Date(iso), { hour: '2-digit', minute: '2-digit', second: '2-digit' });

/** "9 pm" or "9:30 pm" */
export const time = (iso) =>
  format(new Date(iso), { hour: 'numeric', minute: '2-digit', hourCycle: 'h12' }).replace(':00', '');

function dateText(date, month) {
  const year = Math.abs(daysFromToday(date)) > 300 ? 'numeric' : undefined;
  return format(date, { day: 'numeric', month, year });
}
export const shortDate = (date) => dateText(date, 'short');
export const longDate = (iso) => dateText(new Date(iso), 'long');

/** "Today", "Tomorrow" or "24 Dec" */
export function dayName(date) {
  return { 0: 'Today', 1: 'Tomorrow' }[daysFromToday(date)] ?? shortDate(date);
}

/** "Today", "Yesterday" or "24 Dec" */
export const newsDay = (iso) => (daysFromToday(new Date(iso)) === -1 ? 'Yesterday' : dayName(new Date(iso)));

const isOver = (iso) => new Date(iso) < new Date();

/** Still open, and closing today or tomorrow */
export const isSoon = (iso) => !isOver(iso) && daysFromToday(new Date(iso)) <= 1;

/** "Tomorrow, 9 pm", "2 Jan" or "Ended" */
export function deadline(iso) {
  if (isOver(iso)) return 'Ended';
  const day = dayName(new Date(iso));
  return isSoon(iso) ? `${day}, ${time(iso)}` : day;
}

/** "Ends tomorrow", "Ends 2 January" or "Ended" */
export function endsDay(iso) {
  if (isOver(iso)) return 'Ended';
  return `Ends ${isSoon(iso) ? dayName(new Date(iso)).toLowerCase() : longDate(iso)}`;
}

/** "3 days", "5 hours" or "12 minutes". Counts in hours up to maxHours. */
export function duration(seconds, maxHours = 24) {
  const hours = Math.floor(seconds / 3600);
  if (hours >= maxHours) return plural(Math.floor(hours / 24), 'day');
  if (hours >= 1) return plural(hours, 'hour');
  return plural(Math.max(1, Math.floor(seconds / 60)), 'minute');
}
export const age = (iso, maxHours) => duration((Date.now() - new Date(iso)) / 1000, maxHours);
export const timeLeft = (iso) => {
  const seconds = (new Date(iso) - Date.now()) / 1000;
  return seconds > DAY / 1000 ? plural(Math.round(seconds / 86400), 'day') : duration(Math.max(0, seconds));
};

/** "3d 7h" */
export const shortDuration = (seconds) =>
  `${Math.floor(seconds / 86400)}d ${Math.floor((seconds % 86400) / 3600)}h`;

/** A song's length, such as "3:42" */
export const minutes = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;

// Panels

const latest = new WeakMap();

/**
 * Fills a panel's .body from a promise, with loading, empty and error states.
 * render(data, panel) returns the nodes to show. The empty text is the panel's data-empty attribute.
 * A quiet fill is a refresh: it shows no loading state, and keeps what is on screen if it fails.
 */
export async function fill(panel, promise, render, retry, quiet = false) {
  const body = panel.querySelector('.body');
  if (quiet && body.hasAttribute('aria-busy')) return; // still loading for the first time
  latest.set(body, promise);
  if (!quiet) {
    body.setAttribute('aria-busy', 'true');
    body.replaceChildren(el('p', { class: 'note' }, 'Loading…'));
  }
  let nodes;
  try {
    const data = await promise;
    if (latest.get(body) !== promise) return; // a newer request has taken over this panel
    nodes = [render(data, panel)].flat();
    if (!nodes.length) nodes = [el('p', { class: 'note' }, panel.dataset.empty)];
  } catch (error) {
    const failed = explain(error);
    if (quiet || latest.get(body) !== promise) return;
    const again = el('button', { type: 'button', class: 'outline' }, 'Try again');
    again.addEventListener('click', retry);
    nodes = [el('p', { class: 'note' }, failed.message), el('p', { class: 'note code' }, codeText(failed)), again];
  }
  if (quiet) replaceQuietly(body, nodes);
  else body.replaceChildren(...nodes);
  body.removeAttribute('aria-busy');
}

/** Swaps in new content without moving the keyboard. The same text stays, so a screen reader does not repeat it. */
function replaceQuietly(body, nodes) {
  if (body.textContent === nodes.map((node) => node.textContent).join('')) return;
  const controls = () => [...body.querySelectorAll('a, button')];
  const at = controls().indexOf(document.activeElement);
  body.replaceChildren(...nodes);
  if (at >= 0) controls()[at]?.focus({ preventScroll: true });
}

const pickPart = new WeakMap(); // view -> the function that shows one of its parts

/**
 * On a phone only one part of a view shows. This adds the row of buttons that picks it.
 * Panels with the same data-part show together. data-names on the row sets another button order.
 */
function addPartButtons(view) {
  const row = view.querySelector('.parts');
  if (!row) return;
  const panels = [...view.querySelectorAll('[data-part]')];
  const names = row.dataset.names?.split(', ') ?? [...new Set(panels.map((panel) => panel.dataset.part))];
  const buttons = names.map((name) => el('button', { type: 'button' }, name));
  const pick = (chosen) => {
    for (const panel of panels) panel.classList.toggle('current', panel.dataset.part === chosen);
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', names[i] === chosen));
  };
  buttons.forEach((button, i) => button.addEventListener('click', () => pick(names[i])));
  pick(names[0]);
  pickPart.set(view, pick);
  row.append(...buttons);
}

/**
 * Shows the view named in the address, such as #now, and calls shown(name, target) each time it changes.
 * An address can also name something inside a view through its data-address. That element is the target.
 */
export function startViews(shown) {
  const views = [...document.querySelectorAll('[data-view]')];
  const show = () => {
    const wanted = location.hash.slice(1);
    const target = document.querySelector(`[data-address="${CSS.escape(wanted)}"]`);
    const current = views.find((view) => view.dataset.view === wanted) ?? target?.closest('[data-view]') ?? views[0];
    const name = current.dataset.view;
    const focusLost = views.some((view) => view !== current && view.contains(document.activeElement));
    for (const view of views) view.hidden = view !== current;
    if (target?.dataset.part) pickPart.get(current)(target.dataset.part);
    for (const link of document.querySelectorAll('.tabs a')) {
      if (link.hash === `#${name}`) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    shown(name, target);
    scrollTo(0, 0);
    // The link that was pressed is now hidden, so move the keyboard to the new heading.
    if (focusLost) (current.querySelector('h1') ?? document.querySelector('h1')).focus();
  };
  views.forEach(addPartButtons);
  addEventListener('hashchange', show);
  show();
}

/** Sets a bar's length, from 0 to 1. The style sheet turns it into a width or a height. */
export function bar(share) {
  const node = el('span', { class: 'bar' });
  node.style.setProperty('--share', share);
  return node;
}
export const largest = (counts) => Math.max(1, ...counts);

/** The season is one setting for the whole site. The style sheet maps it to colours and a scene. */
export async function applySeason(publicData) {
  try {
    document.documentElement.dataset.season = (await publicData).season;
  } catch (error) {
    explain(error); // the page keeps the default season
  }
}
