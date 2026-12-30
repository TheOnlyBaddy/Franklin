import { getCommands, getPublic, wasStaff } from './api.js';
import {
  applySeason, bar, duration, el, endsDay, fill, isSoon, largest, minutes, newsDay, number, phone, plural, startViews, time,
} from './ui.js';

const $ = (id) => document.getElementById(id);

// The Estate. A room that starts with * is a voice room.

const WINGS = {
  'front-door': {
    title: 'Welcome to the Estate',
    text: 'A Discord home for gamers, creators, streamers and people who love a good desk setup. Pick a wing to look inside.',
    rooms: [],
  },
  'social-club': {
    title: 'The Social Club',
    text: 'The main halls: chat, memes, photos and relaxed voice rooms.',
    rooms: ['the-lounge', 'rich-memes', 'gallery', '*Grand Lounge', '*After Hours'],
  },
  'game-floor': {
    title: 'The Game Floor',
    text: 'Find a squad, follow game news and pick up free games and deals.',
    rooms: ['find-a-squad', 'free-loot', 'deal-alerts', '*Competitive Suite'],
    link: ['See squads looking for players', '#squads'],
  },
  'game-franchises': {
    title: 'Game Franchises',
    text: 'Separate homes for GTA, Valorant and Minecraft, each with news, chat and voice.',
    rooms: ['gta-chat', 'valorant-chat', 'minecraft-chat', '*GTA Room'],
  },
  'setup-lounge': {
    title: 'The Setup Lounge',
    text: 'Show your desk or PC, get ratings and ask for build advice.',
    rooms: ['gaming-setups', 'office-setups', 'potato-setups', 'setup-advice'],
  },
  'broadcast-house': {
    title: 'Broadcast House',
    text: 'For creators: stream alerts, production chat and recording rooms.',
    rooms: ['broadcast-alerts', 'on-air-chat', '*Live Stage', '*Recording Booth'],
  },
  'grand-hall': {
    title: 'The Grand Hall',
    text: 'Tournaments, game nights, stage events and setup wars.',
    rooms: ['event-calendar', 'tournaments', 'game-nights', 'setup-wars'],
    link: ['See what is coming up', '#events'],
  },
  'prize-room': {
    title: 'The Prize Room',
    text: 'Giveaways that are running now, and past winners.',
    rooms: ['active-giveaways', 'past-winners'],
    link: ['See live giveaways', '#giveaways'],
  },
  'music-locker': {
    title: 'The Music Locker',
    text: 'Radio around the clock and rooms for listening together.',
    rooms: ['the-deck', '*Lounge Beats', '*The Drop Zone'],
    link: ['Tune the radio', '#radio'],
  },
  arcade: {
    title: 'The Arcade',
    text: 'Small bot games, casino, truth or dare, and birthdays.',
    rooms: ['casino', 'pokemon', 'truth-or-dare', 'birthdays'],
  },
  vault: {
    title: 'The Vault',
    text: 'A private wing for people who boost the server.',
    rooms: ['vault-chat', 'vault-perks', '*The Inner Sanctum'],
  },
  concierge: {
    title: 'Concierge',
    text: 'Verify, pick your roles, read the FAQ or ask staff for help.',
    rooms: ['verify', 'claim-your-status', 'faq', 'open-a-request'],
  },
};

function room(name) {
  if (!name.startsWith('*')) return el('li', {}, `#${name}`);
  return el('li', {}, $('voice-icon').content.cloneNode(true), name.slice(1));
}

function pickWing(name) {
  const { title, text, rooms, link } = WINGS[name];
  for (const wing of $('house').querySelectorAll('.wing')) wing.classList.toggle('lit', wing.dataset.wing === name);
  for (const button of $('wings').children) button.setAttribute('aria-pressed', button.dataset.wing === name);
  $('wing-title').textContent = title;
  $('wing-text').textContent = text;
  $('wing-rooms').replaceChildren(...rooms.map(room));
  $('door').hidden = name !== 'front-door';
  $('wing-link').hidden = !link;
  if (link) [$('wing-link').textContent, $('wing-link').href] = link;
}

function startWings() {
  $('wings').addEventListener('click', ({ target }) => target.dataset.wing && pickWing(target.dataset.wing));
  // A shortcut for the mouse and touch. The buttons are the real control.
  $('house').addEventListener('click', ({ target }) => {
    const wing = target.closest('.wing');
    if (wing) pickWing(wing.dataset.wing);
  });
  pickWing('front-door');
}

const INVITE = /^https:\/\/(discord\.gg|discord\.com\/invite)\/[\w-]+(\?.*)?$/;

function showEstate({ estate: { members, invite_url } }) {
  $('members').textContent = members === null ? '' : plural(members, 'member');
  if (!INVITE.test(invite_url)) return; // the join buttons stay hidden
  for (const link of document.querySelectorAll('.join')) {
    link.href = invite_url;
    link.hidden = false;
  }
}

// Happening now

// The most each panel shows, so the tab stays on one screen. The line below the panels says when there is more.
const MOST = { giveaways: 2, events: 3, polls: 1, squads: 3, news: 3, setups: 3 };

function showMore(data) {
  const full = Object.keys(MOST).filter((name) => data[name].length > MOST[name]);
  $('more').textContent = full.length ? `There are more ${full.join(', ')} there. ` : '';
}

function giveaway({ prize, entries, winners, ends_at }) {
  return el('div', { class: 'giveaway' },
    el('h3', {}, prize),
    el('div', {}, `${plural(entries, 'person', 'people')} entered, ${plural(winners, 'winner')}`),
    el('strong', {}, isSoon(ends_at) ? `${endsDay(ends_at)}, ${time(ends_at)}` : endsDay(ends_at)));
}

function event({ name, detail, starts_at }) {
  const date = new Date(starts_at);
  const allDay = date.getHours() === 0 && date.getMinutes() === 0;
  return el('div', { class: 'event' },
    el('div', { class: 'date' },
      el('div', { class: 'day' }, String(date.getDate())),
      el('div', { class: 'muted' }, date.toLocaleString('en-GB', { month: 'short' }))),
    el('div', {},
      el('strong', {}, name),
      el('div', { class: 'muted' }, [allDay ? '' : time(starts_at), detail].filter(Boolean).join(', '))));
}

function poll({ question, options }) {
  const most = largest(options.map((option) => option.votes));
  return el('div', { class: 'poll' },
    el('h3', {}, question),
    options.map(({ name, votes }) => el('div', { class: 'option' },
      el('span', {}, name),
      el('span', { class: 'figures-font' }, plural(votes, 'vote')),
      el('span', { class: 'track' }, bar(votes / most)))));
}

function squad({ game, detail, joined, size }) {
  const need = size - joined;
  return el('div', { class: 'squad' },
    el('div', { class: 'squad-top' },
      el('strong', {}, game),
      el('span', { class: 'spots', 'aria-hidden': 'true' },
        Array.from({ length: Math.min(size, 20) }, (_, i) => el('span', { class: i < joined ? 'spot taken' : 'spot' })))),
    el('div', { class: 'muted' }, detail, el('span', { class: 'hidden-label' }, `, ${need > 0 ? `needs ${number(need)} more` : 'full'}`)));
}

const line = (title, text, right) => el('div', { class: 'line' },
  el('div', {}, el('strong', {}, title), el('div', { class: 'muted' }, text)), right);
const news = ({ title, text, posted_at }) => line(title, text, el('span', { class: 'muted' }, newsDay(posted_at)));
const setup = ({ type, rating, votes }) => line(type, plural(votes, 'vote'), el('span', { class: 'rating' }, rating.toFixed(1)));

// Ranks

const CARD_LINES = 6;
const card = el('div', { id: 'rank-card', class: 'rank-card', role: 'tooltip', hidden: '' });
let ranks; // undefined until the public data has loaded

function rankLines(level) {
  if (!ranks) return [el('p', {}, 'Loading…')];
  const rank = ranks.find((one) => one.level === level);
  if (!rank?.known) return [el('p', {}, "Powers can't be loaded right now.")];
  const lines = [
    ...rank.powers.map((power) => el('li', {}, power)),
    ...rank.rooms.map(({ name, voice }) => room(voice ? `*${name}` : name)),
    ...rank.notes.map((note) => el('li', {}, note)),
  ];
  if (!lines.length) return [el('p', {}, 'No new powers. Keep climbing.')];
  const more = lines.length - CARD_LINES;
  return [
    el('h4', {}, 'Unlocks'),
    el('ul', {}, lines.slice(0, CARD_LINES)),
    more > 0 ? el('p', {}, `and ${number(more)} more`) : null,
  ];
}

function showRank(button) {
  hideRank();
  const [name, level] = [button.querySelector('strong').textContent, button.querySelector('.muted').textContent];
  card.replaceChildren(el('h3', {}, name), el('p', {}, level),
    ...rankLines(Number(level.replace('Level ', ''))).filter(Boolean));
  button.after(card);
  button.setAttribute('aria-describedby', card.id);
  card.hidden = false;
  placeCard();
}

function hideRank() {
  card.previousElementSibling?.removeAttribute('aria-describedby');
  card.hidden = true;
}

/** Above the rank. If there is no room, beside it on the lower ranks' side, or below it. Always inside the screen. */
function placeCard() {
  if (card.hidden) return;
  const edge = 8;
  const rank = card.previousElementSibling.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = card;
  let [left, top] = [rank.right - width, rank.top - height - edge];
  if (top < edge) [left, top] = rank.left - width > 2 * edge ? [rank.left - width - edge, rank.top] : [left, rank.bottom + edge];
  const inside = (at, most) => `${Math.max(edge, Math.min(at, most - edge))}px`;
  card.style.setProperty('left', inside(left, document.documentElement.clientWidth - width));
  card.style.setProperty('top', inside(top, innerHeight - height));
}

function startRanks() {
  [...$('ladder').children].forEach((rank, i) => rank.style.setProperty('--step', i));
  for (const button of $('ladder').querySelectorAll('button')) {
    button.addEventListener('pointerenter', ({ pointerType }) => pointerType === 'mouse' && showRank(button));
    button.addEventListener('pointerleave', ({ pointerType }) => pointerType === 'mouse' && hideRank());
    button.addEventListener('focus', () => button.matches(':focus-visible') && showRank(button));
    button.addEventListener('blur', hideRank);
    button.addEventListener('click', () => showRank(button));
  }
  card.addEventListener('mousedown', (event) => event.preventDefault()); // a tap on the card keeps the focus, so it stays open
  document.addEventListener('pointerdown', ({ target }) => { if (!target.closest('#ladder li')) hideRank(); });
  document.addEventListener('keydown', ({ key }) => { if (key === 'Escape') hideRank(); });
  addEventListener('hashchange', hideRank);
  addEventListener('resize', placeCard);
  addEventListener('scroll', placeCard, { capture: true, passive: true });
}

function setRanks(found) {
  ranks = found ?? [];
  if (!card.hidden) showRank(card.previousElementSibling);
}

// Franklin

function showStatus({ franklin: { online, uptime_seconds } }) {
  $('status').classList.toggle('online', online);
  const uptime = uptime_seconds === null ? '' : `, up for ${duration(uptime_seconds)}`;
  $('status').textContent = online ? `Online${uptime}` : 'Offline right now';
}

const songLength = (seconds) => (seconds ? minutes(seconds) : ''); // live streams have none

function records({ franklin: { online, records: playing } }, panel) {
  const on = Boolean(online && playing);
  panel.classList.toggle('idle', !on);
  if (!on) {
    return el('strong', { class: 'song' }, online ? 'Nothing is playing right now.' : 'Franklin is offline, so no music for now.');
  }
  const { title, duration_seconds, channel, listeners, queue } = playing;
  return el('div', { class: 'playing' },
    el('div', {},
      el('div', { class: 'muted' }, `Playing in ${channel}`),
      el('strong', { class: 'song' }, title),
      el('div', { class: 'figures-font' }, [songLength(duration_seconds), `${number(listeners)} listening`].filter(Boolean).join(', '))),
    queue.length ? el('div', {},
      el('div', { class: 'muted' }, 'Up next'),
      el('ol', {}, queue.slice(0, 2).map((song) => el('li', {},
        el('strong', {}, song.title), el('span', { class: 'muted figures-font' }, songLength(song.duration_seconds)))))) : null);
}

/** Shows one part of Franklin's tab. A computer has room for Radio and Records together. */
let shownSub = 'commands';
function pickSub(name) {
  shownSub = name;
  const together = !phone.matches && ['radio', 'records'].includes(name) ? ['radio', 'records'] : [name];
  for (const panel of document.querySelectorAll('[data-sub]')) panel.hidden = !together.includes(panel.dataset.sub);
  for (const button of $('subs').children) button.setAttribute('aria-pressed', together.includes(button.dataset.show));
}

function loadPublic() {
  const data = getPublic();
  const panel = (name) => document.querySelector(`[data-panel="${name}"]`);
  const make = { giveaways: giveaway, events: event, polls: poll, squads: squad, news, setups: setup };
  for (const [name, most] of Object.entries(MOST)) {
    fill(panel(name), data, (all) => all[name].slice(0, most).map((item) => make[name](item)), loadPublic);
  }
  fill($('records-panel'), data, records, loadPublic);
  data.then((all) => { showEstate(all); showMore(all); }, () => {});
  data.then(showStatus, () => { $('status').textContent = 'Status unknown'; });
  data.then((all) => setRanks(all.ranks), () => setRanks([]));
  applySeason(data);
}

// Commands

const EVERY_MEMBER = 'member';
const ALL = 'all';
const GROUP_ORDER = ['Levels', 'Music and voice', 'Games', 'Squads and quests', 'Setups and birthdays', 'Help and tools', 'Staff only'];
const PHONE_PAGE = 12;
const search = $('command-search');
const group = $('command-group');
let page = 0;

function inGroup(command, name) {
  if (name === ALL) return true;
  return name === EVERY_MEMBER ? !command.staff_only : command.group === name;
}

function fillGroups(commands) {
  const chosen = group.value || EVERY_MEMBER;
  const groups = new Set([...GROUP_ORDER, ...commands.map((command) => command.group)]);
  const options = [
    [EVERY_MEMBER, phone.matches ? 'Members' : 'For every member'],
    ...[...groups].map((name) => [name, name]),
    [ALL, 'All'],
  ];
  group.replaceChildren(...options.map(([value, label]) => {
    const count = commands.filter((command) => inGroup(command, value)).length;
    return el('option', { value }, phone.matches ? label : `${label} (${count})`);
  }));
  group.value = chosen;
  search.placeholder = phone.matches ? 'Search' : 'Try music, rank or birthday';
}

function matching(commands) {
  const words = search.value.trim().toLowerCase().replace(/^\//, '');
  if (!words) return commands.filter((command) => inGroup(command, group.value));
  return commands.filter((c) => `${c.name} ${c.description} ${c.group}`.toLowerCase().includes(words));
}

function commandList(commands) {
  if (!commands.length) return [];
  const found = matching(commands);
  const size = phone.matches ? PHONE_PAGE : found.length || 1;
  const pages = Math.max(1, Math.ceil(found.length / size));
  page = Math.min(page, pages - 1);
  const shown = found.slice(page * size, (page + 1) * size);

  const title = el('strong', {}, 'No match');
  const text = el('p', {}, 'Try a shorter word.');
  const buttons = shown.map((command) => {
    const button = el('button', { type: 'button' }, `/${command.name}`);
    button.addEventListener('click', () => pick(command));
    return button;
  });
  function pick(command) {
    title.textContent = `/${command.name}`;
    text.textContent = command.description + (command.staff_only ? ' Staff only.' : '');
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', shown[i] === command));
  }
  if (shown.length) pick(shown.find((command) => command.name === 'rank') ?? shown[0]);

  return [
    el('div', { class: 'description', 'aria-live': 'polite' }, title, text),
    el('div', { class: 'commands' }, buttons),
    ...(pages > 1 ? [pager(commands, pages)] : []),
  ];
}

function pager(commands, pages) {
  const turn = (label, step) => {
    const button = el('button', { type: 'button', class: 'outline' }, label);
    button.disabled = page + step < 0 || page + step >= pages;
    button.addEventListener('click', () => {
      page += step;
      showCommands(commands);
      // The buttons were rebuilt, so put the keyboard back where it was.
      const [back, next] = document.querySelectorAll('.pager button');
      const same = step < 0 ? back : next;
      (same.disabled ? (step < 0 ? next : back) : same).focus();
    });
    return button;
  };
  return el('div', { class: 'pager' },
    turn('Back', -1), el('span', { class: 'figures-font' }, `Page ${page + 1} of ${pages}`), turn('Next', 1));
}

function showCommands(commands) {
  $('command-panel').querySelector('.body').replaceChildren(...commandList(commands));
}

function loadCommands() {
  const data = getCommands();
  fill($('command-panel'), data, (commands) => {
    if (!commands.length) return [];
    fillGroups(commands);
    const restart = () => { page = 0; showCommands(commands); };
    search.oninput = restart;
    group.onchange = () => { search.value = ''; restart(); };
    phone.onchange = () => { fillGroups(commands); restart(); };
    return commandList(commands);
  }, loadCommands);
}

// Radio

const stations = [
  { name: 'West Coast Classics', frequency: '95.6', genre: 'Golden era 90s' },
  { name: 'Non-Stop-Pop FM', frequency: '100.7', genre: 'Pop and dance' },
  { name: 'Radio Los Santos', frequency: '106.1', genre: 'Modern hip-hop and rap' },
];

function startRadio() {
  const dial = $('dial');
  for (let i = 0; i <= 20; i++) {
    const tick = el('span', { class: i % 4 ? 'tick' : 'tick tall' });
    tick.style.setProperty('--at', i / 20);
    dial.prepend(tick);
  }
  const buttons = stations.map((station) => {
    const button = el('button', { type: 'button' },
      el('span', { class: 'frequency' }, station.frequency),
      el('strong', {}, station.name),
      el('span', { class: 'muted' }, station.genre));
    button.addEventListener('click', () => tune(station));
    return button;
  });
  $('stations').append(...buttons);

  function tune(station) {
    dial.querySelector('.needle').style.setProperty('--at', (station.frequency - 88) / 20);
    dial.setAttribute('aria-label', `FM dial from 88 to 108, tuned to ${station.frequency}`);
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', stations[i] === station));
  }
  tune(stations[1]);
}

// Start

startRanks();
if (wasStaff()) {
  for (const link of document.querySelectorAll('.staff-button')) {
    const label = link.querySelector('span');
    label.textContent = label.dataset.office;
    link.setAttribute('aria-label', 'Open Estate office');
  }
}
for (const button of $('subs').children) button.addEventListener('click', () => pickSub(button.dataset.show));
phone.addEventListener('change', () => pickSub(shownSub));
pickSub(shownSub);
startWings();
startRadio();
startViews((name, target) => { if (target?.dataset.sub) pickSub(target.dataset.sub); });
loadPublic();
loadCommands();
