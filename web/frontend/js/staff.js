import {
  getCase, getCommands, getCommunity, getFranklin, getMe, getMembers, getModeration, getOverview, getPublic,
  searchMembers, signOut,
} from './api.js';
import { CODES } from './error_codes.js';
import { codeText, explain, problem, showProblem } from './problems.js';
import {
  age, applySeason, bar, clock, dayName, deadline, duration, el, endsDay, fill, largest, longDate, number, parseDay,
  phone, plural, shortDate, shortDuration, startViews, timeLeft, weekday,
} from './ui.js';

const $ = (id) => document.getElementById(id);
const MAX_STRIKES = 5;
const TICKET_HOURS = 48; // tickets are urgent, so they count in hours for two days

// Building blocks

/** One key figure. shortLabel is used on phones, where the note is left out. */
const figure = (label, value, note, shortLabel = label) => el('div', {},
  el('dt', {}, el('span', { class: 'wide-only' }, label), el('span', { class: 'phone-only' }, shortLabel)),
  el('dd', { class: 'value' }, typeof value === 'number' ? number(value) : value),
  el('dd', { class: 'note wide-only' }, note));
const figures = (...items) => el('dl', {}, items);

/** A list line: optional type, a name over a detail, and something on the right. */
function row({ type, name, detail, right, url }) {
  // Only ever link to Discord, whatever the data says.
  const link = url?.startsWith('https://discord.com/')
    && el('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, name);
  return el('li', {},
    type ? el('span', { class: 'type wide-only' }, type) : null,
    el('div', { class: 'what' },
      el('strong', {}, type ? el('span', { class: 'phone-only' }, `${type}: `) : null, link || name),
      el('div', { class: 'muted' }, detail)),
    el('span', { class: 'right' }, right));
}
const rows = (items) => (items.length ? el('ul', { class: 'rows' }, items.map(row)) : []);

/** Bars side by side with their name and number. */
function bars(items) {
  if (!items.length) return [];
  const most = largest(items.map(([, count]) => count));
  return el('ul', { class: 'bars' }, items.map(([name, count]) => el('li', {},
    el('span', {}, name), el('span', { class: 'lane' }, bar(count / most)), el('span', { class: 'right' }, number(count)))));
}

/** The 14-day chart. Pointing at, focusing or tapping a bar shows its day and number. */
function dayChart({ verified_by_day: days }, panel) {
  const text = panel.querySelector('.day-text');
  if (!days.length) {
    text.textContent = '';
    return [];
  }
  const chosen = panel.querySelector('.chart [aria-pressed="true"]')?.dataset.date; // stays chosen after a refresh
  const most = largest(days.map((day) => day.count));
  const buttons = days.map(({ date, count }) => {
    const day = parseDay(date);
    const button = el('button', { type: 'button', 'data-date': date, 'aria-label': `${weekday(day)}: ${number(count)} verified` },
      el('span', { class: 'count' }, number(count)), bar(count / most), el('span', { class: 'date' }, String(day.getDate())));
    for (const type of ['pointerenter', 'focus', 'click']) button.addEventListener(type, () => show(button));
    return button;
  });
  function show(button) {
    const label = button.getAttribute('aria-label');
    if (text.textContent !== label) text.textContent = label;
    for (const other of buttons) other.setAttribute('aria-pressed', other === button);
  }
  show(buttons.find((button) => button.dataset.date === chosen) ?? buttons.at(-1));
  return el('div', { class: 'chart' }, buttons);
}

const oldest = (iso) => (iso ? `Oldest ${age(iso, TICKET_HOURS)}` : 'None waiting');
const nextUnban = (iso) => (iso ? `Ends in ${timeLeft(iso)}` : 'None right now');
const ticketRow = ({ member, text, since, url }) => ({ name: member, detail: text, right: age(since, TICKET_HOURS), url });

// Sections. Each has one request and a function per panel.

function waitingRow({ type, member, text, since, url }) {
  if (new Date(since) > new Date()) { // a temporary ban waits for a date that is still to come
    return { type, name: member, detail: `${text} on ${longDate(since)}`, right: `${timeLeft(since)} left`, url };
  }
  return { type, name: member, detail: text, right: age(since, type === 'Ticket' ? TICKET_HOURS : undefined), url };
}

function liveRow({ name, detail, status, starts_at, ends_at }) {
  if (ends_at) return { name, detail, right: endsDay(ends_at) };
  return { name, detail, right: starts_at ? dayName(new Date(starts_at)) : status };
}

function pollPanel({ polls }, panel) {
  panel.querySelector('h2').textContent = polls.length === 1 ? `Poll: ${polls[0].question}` : 'Poll';
  return polls.flatMap(({ question, options }) => [
    ...(polls.length > 1 ? [el('h3', {}, question)] : []),
    bars(options.map(({ name, votes }) => [name, votes])),
  ].flat());
}

function topTable({ top }) {
  if (!top.length) return [];
  const heads = ['Member', 'Level', 'XP', 'Messages', 'Streak'];
  return el('table', {},
    el('thead', {}, el('tr', {}, heads.map((head) => el('th', { scope: 'col' }, head)))),
    el('tbody', {}, top.map(({ name, level, xp, messages, streak }) => el('tr', {},
      el('th', { scope: 'row' }, name),
      [number(level), number(xp), number(messages), streak ? plural(streak, 'day') : 'None'].map((cell) => el('td', {}, cell))))));
}

function hostRow({ name, role, state, seconds_this_month }) {
  const label = state[0].toUpperCase() + state.slice(1);
  return {
    name,
    detail: `${role === 'main' ? 'Main' : 'Backup'} host, ${shortDuration(seconds_this_month)} this month`,
    right: el('span', { class: `state ${state === 'active' ? 'active' : ''}` }, label),
  };
}

const listening = (count) => `${count ? number(count) : 'nobody'} listening`;
const statusText = (online, text) => el('span', { class: online ? 'status online' : 'status' }, text);

function recordsRow(playing) {
  if (!playing) return { name: 'Franklin Records', detail: 'No song is playing', right: 'Stopped' };
  const { channel, listeners, queue } = playing;
  return {
    name: 'Franklin Records',
    detail: `${channel}, ${listening(listeners)}, ${plural(queue.length, 'song')} waiting`,
    right: 'Playing',
  };
}

const sections = {
  overview: {
    get: getOverview,
    panels: {
      figures: ({ figures: f }) => figures(
        figure('Members', f.members, `${number(f.verified_14_days)} verified in 14 days`),
        figure('Open tickets', f.open_tickets, oldest(f.oldest_ticket_at), 'Tickets'),
        figure('Suggestions', f.suggestions, 'From the last 30 days'),
        figure('Temporary bans', f.temp_bans, nextUnban(f.next_unban_at), 'Temp bans'),
        figure('Giveaways', f.giveaways, `${plural(f.giveaway_entries, 'entry', 'entries')} in total`)),
      waiting: ({ waiting }) => rows(waiting.map(waitingRow)),
      recent: ({ recent_actions }) => rows(recent_actions.map(({ member, action, by, at }) => (
        { name: member, detail: `${action}, by ${by}`, right: dayName(new Date(at)) }))),
      verified: dayChart,
      live: ({ live }) => rows(live.map(liveRow)),
      franklin: ({ franklin: { online, host } }) => statusText(online, online && host ? `Online on ${host}` : online ? 'Online' : 'Offline'),
    },
    then: showCounts,
  },
  moderation: {
    get: getModeration,
    panels: {
      figures: ({ figures: f }) => figures(
        figure('Open tickets', f.open_tickets, oldest(f.oldest_ticket_at), 'Tickets'),
        figure('Warnings', f.warnings, 'All time'),
        figure('Actions', f.actions_30_days, 'Last 30 days'),
        figure('Temporary bans', f.temp_bans, nextUnban(f.next_unban_at), 'Temp bans'),
        figure('Filtered words', f.filtered_words, 'In the filter', 'Word filter')),
      tickets: ({ tickets }) => rows(tickets.map(ticketRow)),
      actions: ({ actions_by_type }) => bars(actions_by_type.map(({ type, count }) => [type, count])),
      bans: ({ temp_bans }) => rows(temp_bans.map(({ member, reason, by, until }) => (
        { name: member, detail: `${reason}, by ${by}`, right: `Until ${shortDate(new Date(until))}` }))),
    },
  },
  members: {
    get: getMembers,
    panels: {
      figures: ({ figures: f }) => figures(
        figure('Members', f.members, 'In the server'),
        figure('Earning XP', f.earning_xp, 'Have at least one message'),
        figure('Messages', f.messages, 'All time'),
        figure('Longest streak', plural(f.longest_streak, 'day'),
          f.longest_streak_member ? `${f.longest_streak_member}, still going` : 'No streaks yet', 'Best streak')),
      top: topTable,
      levels: ({ levels }) => bars(levels.map(({ rank, count }) => [rank, count])),
      birthdays: ({ birthdays }) => rows(birthdays.map(({ name, date }) => (
        { name, detail: 'Announced automatically', right: dayName(parseDay(date)) }))),
      verified: dayChart,
    },
  },
  community: {
    get: getCommunity,
    panels: {
      figures: ({ figures: f }) => figures(
        figure('Giveaways', f.giveaways, `${plural(f.entries, 'entry', 'entries')} in total`),
        figure('Open squads', f.squads, `${plural(f.places_left, 'place')} left`),
        figure('Suggestions', f.suggestions, 'From the last 30 days'),
        figure('Rated setups', f.rated_setups, 'At least one vote each')),
      giveaways: ({ giveaways }) => rows(giveaways.map(({ prize, entries, winners, ends_at }) => {
        const right = deadline(ends_at);
        const picked = winners ? plural(winners, 'winner picked', 'winners picked') : 'no winner';
        const result = right === 'Ended' ? picked : plural(winners, 'winner');
        return { name: prize, detail: `${plural(entries, 'entry', 'entries')}, ${result}`, right };
      })),
      polls: pollPanel,
      suggestions: ({ suggestions }) => rows(suggestions.map(({ text, member, since }) => (
        { name: text, detail: `from ${member}`, right: age(since) }))),
      squads: ({ squads }) => rows(squads.map(({ game, host, joined, size }) => (
        { name: game, detail: `Hosted by ${host}`, right: `${joined} of ${size}` }))),
      setups: ({ setups }) => rows(setups.map(({ member, type, votes, rating }) => (
        { name: member, detail: `${type}, ${plural(votes, 'vote')}`, right: `${rating} of 5` }))),
    },
  },
  franklin: {
    get: async (quiet) => {
      const [franklin, commands] = await Promise.all([getFranklin(quiet), getCommands()]);
      return { ...franklin, commands };
    },
    panels: {
      figures: ({ latency_ms, uptime_seconds, hosts, commands }) => {
        const active = activeHost(hosts);
        const staffOnly = commands.filter((command) => command.staff_only).length;
        return figures(
          figure('Discord delay', latency_ms === null ? 'Unknown' : `${latency_ms} ms`, 'Measured now', 'Delay'),
          figure('Up for', uptime_seconds === null ? 'Unknown' : shortDuration(uptime_seconds), 'Since the last restart'),
          figure('Active host', active?.name ?? 'None', active ? `Heartbeat ${age(active.last_heartbeat)} ago` : 'No host is active'),
          figure('Commands', commands.length, `${commands.length - staffOnly} member, ${staffOnly} staff`));
      },
      integration: ({ online }) => statusText(online, online ? 'Connected' : 'Offline'),
      hosts: ({ hosts }) => rows(hosts.map(hostRow)),
      stations: ({ stations, records }) => rows([
        ...stations.map(({ name, frequency, listeners, connected, playing }) => (
          { name, detail: `${frequency}, ${listening(listeners)}`, right: playing ? 'Playing' : connected ? 'Ready' : 'Offline' })),
        recordsRow(records),
      ]),
      log: ({ log }) => (log.length ? el('div', { class: 'log' }, log.map(({ at, text }) => (
        el('div', {}, el('span', { class: 'muted' }, clock(at)), ` ${text}`)))) : []),
    },
  },
};

const loadedAt = {}; // section -> when it was last asked for

/** A quiet load is a refresh. See fill. */
function load(name, quiet = false) {
  loadedAt[name] = Date.now();
  const { get, panels, then } = sections[name];
  const data = get(quiet);
  for (const [panel, render] of Object.entries(panels)) {
    fill(document.querySelector(`[data-view="${name}"] [data-panel="${panel}"]`), data, render, () => load(name), quiet);
  }
  data.then((all) => {
    showOffline(all.franklin?.online === false);
    then?.(all);
  }, (error) => { if (error.status === 503) showOffline(true); });
}

function showCounts({ figures: f }) {
  const counts = { moderation: f.open_tickets + f.temp_bans, community: f.suggestions };
  for (const [name, count] of Object.entries(counts)) {
    const link = document.querySelector(`[data-count="${name}"]`);
    link.textContent = count ? number(count) : '';
    const option = $('section-menu').querySelector(`[value="${name}"]`);
    option.textContent = link.parentElement.firstChild.data.trim() + (count ? ` (${number(count)})` : '');
  }
}

function activeHost(hosts) {
  return hosts.find((host) => host.state === 'active');
}

/** Shows above every section. The figures come from Franklin, so they stop changing when he does. */
function showOffline(offline) {
  const text = offline ? 'Franklin is offline. Numbers may be old.' : '';
  if ($('offline').textContent !== text) $('offline').textContent = text;
}

async function showMe() {
  try {
    const { name, rank } = await getMe();
    $('my-name').textContent = name;
    $('my-rank').textContent = rank;
  } catch (error) {
    $('my-name').textContent = 'Your name could not be loaded';
    $('my-rank').textContent = codeText(explain(error));
  }
}

for (const button of document.querySelectorAll('.sign-out')) {
  button.addEventListener('click', async () => {
    try {
      await signOut();
      location.assign('/signin');
    } catch (error) {
      button.textContent = 'Try again';
      showProblem(problem(CODES.SIGN_OUT_FAILED, { ref: explain(error).ref }));
    }
  });
}

// Case files

const finder = $('case-finder');
const search = $('case-search');
let openCase = null;

function memberButton({ id, name, strikes }) {
  const button = el('button', { type: 'button', 'aria-pressed': id === openCase, 'data-id': id },
    el('span', {}, name),
    el('span', { class: 'muted' }, String(strikes), el('span', { class: 'wide-only' }, strikes === 1 ? ' strike' : ' strikes')));
  button.addEventListener('click', async () => {
    await showCase(id);
    if (!phone.matches) return;
    // On a phone the list closes after a choice, so move on to the case file.
    search.value = '';
    findMembers();
    $('case-file').querySelector('h3')?.focus();
  });
  return button;
}

function findMembers(quiet = false) {
  finder.classList.toggle('typing', search.value.trim() !== '');
  const found = searchMembers(search.value, quiet);
  fill(finder, found, ({ results }) => results.map(memberButton), () => findMembers(), quiet);
  return found;
}

function showCase(id) {
  openCase = id;
  for (const button of finder.querySelectorAll('[data-id]')) button.setAttribute('aria-pressed', button.dataset.id === id);
  return fill($('case-file'), getCase(id), caseFile, () => showCase(id));
}

function refreshCases() {
  findMembers(true);
  if (openCase) fill($('case-file'), getCase(openCase, true), caseFile, null, true);
}

function caseFile({ id, name, joined_at, level, messages, strikes, entries }) {
  const allShown = openCase === id && $('case-file').querySelector('.entries.all'); // stays open after a refresh
  const list = el('ul', { class: allShown ? 'rows entries all' : 'rows entries' }, entries.map(({ type, text, by, at }) => el('li', {},
    el('span', { class: 'type wide-only' }, type),
    el('div', { class: 'what' }, text,
      el('div', { class: 'muted' }, el('span', { class: 'phone-only' }, `${type}, `), `by ${by}`)),
    el('span', { class: 'right' }, dayName(new Date(at))))));

  const nodes = [
    el('h3', { tabindex: '-1' }, name),
    el('div', { class: 'muted' }, `${joined_at ? `Joined ${longDate(joined_at)}` : 'Not in the server'}. Level ${number(level)}, ${plural(messages, 'message')}.`),
    el('div', { class: 'strikes' },
      el('span', { class: 'marks', 'aria-hidden': 'true' },
        Array.from({ length: MAX_STRIKES }, (_, i) => el('span', { class: i < strikes ? 'mark on' : 'mark' }))),
      el('strong', {}, strikes > MAX_STRIKES ? `${strikes} strikes` : `${strikes} of ${MAX_STRIKES} strikes`)),
    entries.length ? list : el('p', { class: 'note' }, 'No warnings, actions or notes.'),
  ];

  // Phones hide all but the two latest entries until this is pressed. See .entries in the style sheet.
  if (entries.length > 2 && !allShown) {
    const older = el('button', { type: 'button', class: 'outline older' }, `Show ${entries.length - 2} older`);
    older.addEventListener('click', () => {
      list.classList.add('all');
      older.remove();
    });
    nodes.push(older);
  }
  return nodes;
}

function startCases() {
  let timer;
  search.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => findMembers(), 200);
  });
  openFirstCase();
}

/** Opens the first member so the panel is not blank. */
function openFirstCase() {
  const found = findMembers();
  fill($('case-file'), found.then(({ results }) => results[0] && getCase(results[0].id)), (data) => {
    if (!data) return [];
    openCase = data.id;
    finder.querySelector(`[data-id="${CSS.escape(data.id)}"]`)?.setAttribute('aria-pressed', 'true');
    return caseFile(data);
  }, openFirstCase);
}

// Start

$('section-menu').addEventListener('change', (event) => { location.hash = event.target.value; });

function open(name) {
  if (loadedAt[name]) return refresh(name);
  load(name);
  if (name === 'moderation') startCases();
}

const REFRESH_AFTER = 60000;
let openSection = 'overview';

function refresh(name) {
  if (document.hidden || Date.now() - loadedAt[name] < REFRESH_AFTER) return;
  load(name, true);
  if (name === 'moderation') refreshCases();
}
setInterval(() => refresh(openSection), 1000);

applySeason(getPublic());
showMe();
open('overview'); // also gives the counts in the menu and the offline note

startViews((name) => {
  $('section-menu').value = name;
  $('heading').textContent = document.querySelector(`.sidebar a[href="#${name}"]`).firstChild.data.trim();
  document.title = `${$('heading').textContent}, Estate office`;
  openSection = name;
  open(name);
});
